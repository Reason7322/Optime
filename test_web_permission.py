"""Per-chat web authorization: session scope, isolation, revocation and guard rails."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

os.environ['QT_QPA_PLATFORM']='offscreen'
from PySide6.QtGui import QGuiApplication
from library import Library
from bridge import Bridge
import webtools


class WebPermission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.lib=Library(self.root)
        self.addCleanup(lambda:self.lib.close())
        self.api=Bridge(self.lib,self.root/'themes')
        self.pid=self.lib.project(0,'Chat','')
        self.reviews=[]
        self.api.reviewRequested.connect(
            lambda token,action,detail,web:self.reviews.append((token,action,detail,web)))

    def chat(self,title):
        cid,_,_=self.lib.start(0,self.pid,title)
        self.api.act('open',dict(id=cid))
        return cid

    def request(self,web=True,answer='allow'):
        """Run approve_once off-thread, answer any prompt, return (result, token)."""
        box={}
        def run():
            box['result']=self.api.approve_once('Send public search','detail',web=web)
        self.reviews.clear()
        thread=threading.Thread(target=run,daemon=True)
        thread.start()
        deadline=time.monotonic()+5
        while time.monotonic()<deadline and not self.reviews and 'result' not in box:
            self.app.processEvents()
            time.sleep(.01)
        token=self.reviews[-1][0] if self.reviews else None
        if token and answer=='allow': self.api.decide(token,True)
        elif token and answer=='allow_all': self.api.decideAll(token)
        elif token: self.api.decide(token,False)
        thread.join(5)
        self.assertFalse(thread.is_alive())
        return box.get('result'),token

    def test_first_web_request_prompts_and_allow_once_is_single(self):
        self.chat('First')
        result,token=self.request()
        self.assertTrue(token)
        self.assertTrue(result)
        self.assertTrue(self.reviews[-1][3])
        result,token=self.request()
        self.assertTrue(token)

    def test_allow_all_covers_subsequent_web_operations(self):
        self.chat('All')
        result,token=self.request(answer='allow_all')
        self.assertTrue(result)
        self.assertTrue(self.api.webAllowed())
        for _ in range(3):
            result,token=self.request()
            self.assertIsNone(token)
            self.assertTrue(result)

    def test_permission_is_per_conversation_and_survives_switching(self):
        first=self.chat('First')
        second=self.chat('Second')
        self.assertNotEqual(first,second)
        result,token=self.request(answer='deny')
        self.assertTrue(token)
        self.assertFalse(result)
        self.api.act('open',dict(id=first))
        result,token=self.request(answer='allow_all')
        self.assertTrue(result)
        self.api.act('open',dict(id=second))
        self.assertFalse(self.api.webAllowed())
        self.api.act('open',dict(id=first))
        self.assertTrue(self.api.webAllowed())
        result,token=self.request()
        self.assertIsNone(token)
        self.assertTrue(result)

    def test_restart_resets_permission(self):
        cid=self.chat('Restart')
        self.request(answer='allow_all')
        other=Bridge(self.lib,self.root/'themes')
        other.act('open',dict(id=cid))
        self.assertFalse(other.webAllowed())
        box={}
        seen=[]
        other.reviewRequested.connect(lambda token,action,detail,web: seen.append(token))
        thread=threading.Thread(target=lambda: box.update(
            result=other.approve_once('Send public search','detail',web=True)),daemon=True)
        thread.start()
        deadline=time.monotonic()+5
        while time.monotonic()<deadline and not seen:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(seen)
        other.decide(seen[0],True)
        thread.join(5)
        self.assertTrue(box['result'])

    def test_revoke_restores_prompts(self):
        self.chat('Revoke')
        self.request(answer='allow_all')
        self.assertTrue(self.api.revokeWeb())
        self.assertFalse(self.api.webAllowed())
        result,token=self.request()
        self.assertTrue(token)
        self.assertFalse(self.api.revokeWeb())

    def test_non_web_tools_keep_the_two_action_dialog(self):
        self.chat('Allowed')
        self.request(answer='allow_all')
        result,token=self.request(web=False)
        self.assertTrue(token)
        self.assertFalse(self.reviews[-1][3])
        self.assertTrue(result)
        other=self.chat('Other')
        result,token=self.request(web=False)
        self.api.decideAll(token)
        self.api.decide(token,True)
        self.assertNotIn(other,self.api.web_allowed)
        result,token=self.request(web=False)
        self.assertTrue(token)

    def test_unnamed_chat_cannot_grant_persistently(self):
        result,token=self.request(answer='allow_all')
        self.assertTrue(result)
        self.assertEqual(self.api.web_allowed,set())
        self.assertFalse(self.api.webAllowed())

    def test_auto_approval_does_not_bypass_web_validation(self):
        web=webtools.Web('http://127.0.0.1:8888/search',lambda action,detail:True)
        with self.assertRaises(ValueError):
            web.execute('web_search',{'query':'/home/fixture/secret'})
        with self.assertRaises(ValueError):
            web.execute('web_fetch',{'url':'file:///etc/passwd'})


if __name__=='__main__':
    unittest.main()
