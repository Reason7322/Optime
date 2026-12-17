"""Disposable maintenance protocol, queue, title and recall regressions."""
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
from PySide6.QtGui import QGuiApplication
from bridge import Bridge
import client
import memory
from library import Library


def response(**changes):
    item=dict(op='set',topic='editor preference',fact='Vim',quote='I prefer Vim')
    return json.dumps(dict(operations=[item | changes]))


class Maintenance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.lib=Library(self.root)
        self.addCleanup(self.lib.close)
        self.mem=self.lib.memory
        self.runtime=Bridge(self.lib,self.root/'themes').runtime
        self.addCleanup(self.runtime.pause)

    def chat(self,text='I prefer Vim',pid=0):
        c,m,_=self.lib.start(0,pid,text)
        self.lib.finish(m,'Assistant-only data','Hidden reasoning','complete')
        return c

    def test_schema_and_finish(self):
        args=('http://localhost:9000/v1','test',[],threading.Event())
        opts=dict(schema=memory.RESPONSE,name='memory_operations',max_tokens=1200)
        result=dict(choices=[dict(finish_reason='stop',message=dict(content=response(),reasoning_content='private'))])
        with patch('client.request_json',return_value=result) as api:
            self.assertEqual(client.complete(*args,**opts),response())
            payload=api.call_args.args[2]
            self.assertTrue(payload['response_format']['json_schema']['strict'])
            self.assertFalse(payload['chat_template_kwargs']['enable_thinking'])
        with patch('client.request_json',side_effect=[ValueError('HTTP 400 Bad Request: unsupported json_schema'),result]) as api:
            self.assertEqual(client.complete(*args,**opts),response())
            self.assertEqual(api.call_args.args[2]['response_format'],dict(type='json_object'))
        result['choices'][0]['finish_reason']='length'
        with patch('client.request_json',return_value=result), self.assertRaisesRegex(client.InvalidCompletion,'Truncated'):
            client.complete(*args,**opts)

    def test_fields_and_wrappers(self):
        self.chat()
        job=self.mem.job()
        self.assertIn('"from":[]',job['messages'][0]['content'])
        for bad,reason in [
            ('{"operations":[{"op":"set"}]}','missing fact, quote, topic'),
            ('{"operations":[null]}','expected object'),
            ('{"operations":[],"operations":[]}', 'Duplicate'),
            ('Some prose '+response(),'Malformed'),
            ('<think>unfinished '+response(),'Malformed'),
            (response()+' {}','Malformed'),
            (response(scope=2),'unexpected'),
            (response(op='merge'),'missing from'),
            (response(op='execute'),'unknown op'),
            (response(fact='Emacs'),'copied'),
            (response(quote='I prefer Emacs'),'exact user'),
            (response(fact='api_key=x'),'sensitive'),
            (response(op='forget',fact=''),'explicit')]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError,reason):
                self.mem.apply(job,bad)
        self.assertEqual(self.mem.revision(0),0)
        self.mem.apply(job,'<think>ignore</think>\n```json\n'+response()+'\n```')
        self.assertEqual(self.mem.relevant(0,'editor')[0]['fact'],'Vim')
        self.assertIsNone(self.mem.job())

    def test_priority_stale_and_legacy(self):
        self.chat('Historical failure')
        with self.lib.db:
            self.lib.run('update pending set attempts=3')
        self.chat()
        self.runtime.enabled=True
        self.runtime.accept(self.mem.job(),client.InvalidCompletion('Truncated response'),'')
        self.assertTrue(self.runtime.enabled)
        self.chat('I prefer Emacs')
        fresh=self.mem.job()
        self.assertEqual(fresh['attempts'],0)
        self.mem.apply(fresh,response(fact='Emacs',quote='I prefer Emacs'))
        self.assertIn('Truncated response',self.mem.job()['messages'][0]['content'])
        for attempt in (1,2):
            job=self.mem.job()
            self.assertEqual(job['attempts'],attempt)
            self.runtime.accept(job,response(),'')
        self.assertIsNone(self.mem.job())
        info=self.runtime.info()
        self.assertEqual((info['legacy'],info['failed']),(1,2))
        self.assertIn('Newer revision',info['issue'])
        self.assertEqual(self.mem.rows(0)[0]['fact'],'Emacs')
        self.chat('I prefer nano')
        self.assertEqual(self.mem.job()['body'],'I prefer nano')

    def test_no_unrelated_removal_or_merge(self):
        self.mem.manual(0,'compiler','gcc','release')
        self.chat('Forget my editor. I prefer Vim')
        for proposal in [response(op='forget',topic='compiler',fact='',quote='Forget my editor'),
                         response(op='merge',**{'from':['compiler']})]:
            with self.assertRaises(ValueError):
                self.mem.apply(self.mem.job(),proposal)
        self.assertEqual(self.mem.rows(0)[0]['fact'],'gcc')

    def test_disconnect_and_cancel(self):
        self.chat()
        self.runtime.enabled=True
        self.runtime.accept(self.mem.job(),None,'No connection')
        self.assertFalse(self.runtime.enabled)
        self.runtime.pause()
        self.runtime.accept(self.mem.job(),response(),'')
        self.assertEqual(self.mem.job()['attempts'],0)
        self.assertFalse(self.mem.rows(0))

    def test_protected_and_atomic(self):
        self.mem.manual(0,'editor preference','nano','protect')
        self.chat()
        self.mem.apply(self.mem.job(),response())
        self.assertEqual(self.mem.rows(0)[0]['fact'],'nano')
        self.chat()
        job=self.mem.job()
        proposal=json.loads(response(topic='tool'))
        proposal['operations'].append(dict(op='set',quote='Vim'))
        with self.assertRaisesRegex(ValueError,'Operation 2'):
            self.mem.apply(job,json.dumps(proposal))
        self.assertEqual(self.mem.revision(0),1)

    def test_titles_independent_and_manual_wins(self):
        self.lib.save(memory='off')
        self.chat('[private] Keep this conversation private')
        self.chat('password: secret')
        pid=self.lib.project(0,'Private','Do not remember this')
        self.chat('Private project',pid)
        self.assertIsNone(self.lib.title_job())
        c=self.chat()
        self.assertIsNone(self.mem.job())
        job=self.lib.title_job()
        self.assertNotIn('Assistant-only',str(job['messages']))
        self.assertNotIn('Hidden reasoning',str(job['messages']))
        self.lib.change('rename',c,'Manual')
        self.runtime.accept(job,'{"title":"Generated"}','')
        self.assertEqual(self.lib.chats()[0]['title'],'Manual')
        c=self.chat('Help me design a theme')
        job=self.lib.title_job()
        self.runtime.accept(job,'{"title":"Theme design","scope":4}','')
        self.assertEqual(self.lib.title_job()['attempts'],1)
        self.runtime.accept(self.lib.title_job(),'{"title":"Theme design"}','')
        self.assertEqual(self.lib.chats()[0]['title'],'Theme design')
        self.assertIsNone(self.lib.title_job())
        self.lib.delete_chat(c)
        self.assertFalse(self.lib.rows('pragma foreign_key_check'))

    def test_optional_backup_tables(self):
        self.chat()
        self.mem.reject(self.mem.job(),'missing quote')
        path=self.root/'copy.db'
        self.lib.backup(path)
        restored=Library(self.root/'restore')
        self.addCleanup(restored.close)
        restored.restore(path)
        self.assertEqual(restored.memory.job()['reason'],'missing quote')
        self.assertIsNotNone(restored.title_job())
        with closing(sqlite3.connect(path)) as old:
            old.executescript('drop table title_jobs; drop table memory_issues;')
        legacy=Library(self.root/'legacy')
        self.addCleanup(legacy.close)
        legacy.restore(path)
        self.assertEqual(legacy.memory.job()['attempts'],1)
        self.assertIsNone(legacy.title_job())
