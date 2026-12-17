from contextlib import closing
import gzip
import json
import os
import sqlite3
import threading
import tempfile
import unittest
from pathlib import Path
from compression import zstd
from archive import ingest
from library import Library


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = self.open('test')

    def open(self, sub):
        lib = Library(self.root/sub)
        self.addCleanup(lib.close)
        return lib

    def test_project_description(self):
        pid = self.lib.project(0, 'Sky', 'Use SI', 'Observing plan')
        self.lib.project(pid, 'Stars', 'Metric')
        self.assertEqual(self.lib.prompt(pid), 'Metric')
        self.assertEqual(self.lib.projects()[0]['description'], 'Observing plan')
        self.lib.project(pid, 'Stars', 'Metric', 'Winter sky')
        path = self.root/'copy.db'
        self.lib.backup(path)
        restored = self.open('restored')
        restored.restore(path)
        self.assertEqual(restored.projects(), self.lib.projects())
        restored.change('delete', pid)
        self.assertFalse(restored.rows('select * from project_descriptions'))
        with closing(sqlite3.connect(path)) as old:
            old.execute('drop table project_descriptions')
        restored.restore(path)
        self.assertEqual(restored.projects()[0]['description'], '')

    def test_prompts(self):
        l = self.lib
        a = l.project(0,'Alpha','one')
        b = l.project(0,'Beta','two')
        l.save(prompt='default')
        c, m, payload = l.start(0,a,'Hi')
        self.assertEqual(payload['messages'][0]['content'],'one')
        l.finish(m,'Hello','why','complete')
        l.project(a,'A','changed')
        for pid, prompt in [(a,'changed'),(b,'two'),(0,'default')]:
            l.change('move',c,pid)
            _, m, p = l.start(c,a,'Again')
            self.assertEqual([x['content'] for x in p['messages'] if x['role']=='system'],[prompt])
            l.finish(m,'partial','','stopped')
            self.assertNotIn('partial',str(p))
        self.assertEqual(json.loads(l.history(c)[1]['request'])['prompt'],'one')
        l.change('move',c,b)
        l.change('delete',b)
        self.assertEqual(l.chats()[0]['id'],c)

    def test_reasoning_effort_payload(self):
        l = self.lib
        c, m, payload = l.start(0, 0, 'Hi')
        l.finish(m, 'OK', '', 'complete')
        self.assertNotIn('chat_template_kwargs', payload)
        l.save(reasoning='high')
        _, m, payload = l.start(c, 0, 'Again')
        self.assertEqual(payload['chat_template_kwargs'], {'reasoning_effort': 'high'})
        l.finish(m, 'OK', '', 'complete')
        l.save(reasoning='off')
        _, m, payload = l.start(c, 0, 'Again')
        self.assertEqual(payload['chat_template_kwargs'], {'enable_thinking': False})
        l.finish(m, 'OK', '', 'complete')
        l.save(reasoning='')
        _, m, payload = l.start(c, 0, 'Again')
        self.assertNotIn('chat_template_kwargs', payload)
        l.finish(m, 'OK', '', 'complete')

    def test_conversation_search_ranks_by_relevance(self):
        l = self.lib
        work = l.project(0, 'Engineering', '')
        # Overlapping vocabulary across an unrelated engineering chat and the
        # actual casual discussion, plus a follow-up correction chat.
        for title, body in [('HLTV rating project', 'CS2 HLTV rating pipeline and elo metrics for engineering.'),
                            ('CS2 roster chats', 'We discussed the CS2 roster and matchmaking plans casually.'),
                            ('Unrelated', 'Groceries and weekend hiking.')]:
            c, m, _ = l.start(0, 0, body)
            l.finish(m, 'ok', '', 'complete')
            l.change('rename', c, title)
        c, m, _ = l.start(0, work, 'CS2 roster discussion continued')
        l.finish(m, 'ok', '', 'complete')
        l.change('rename', c, 'CS2 roster chats')
        results = l.search_conversations('CS2 roster discussion')
        self.assertTrue(results)
        self.assertEqual(results[0]['title'], 'CS2 roster chats')
        self.assertEqual(results[0]['hits'], max(r['hits'] for r in results))
        self.assertGreaterEqual(results[0]['hits'], results[-1]['hits'])
        self.assertTrue(all(r['snippet'] for r in results))
        # Clarified terms refine retrieval without topic-specific logic.
        refined = l.search_conversations('matchmaking plans')
        self.assertEqual(refined[0]['title'], 'CS2 roster chats')
        self.assertEqual(l.search_conversations('zzz nothing'), [])
        self.assertEqual(l.search_conversations(''), [])

    def test_conversation_search_is_thread_safe(self):
        # Regression: retrieval runs inside the generate worker thread via
        # Session.respond; the connection-owning main thread must not be needed.
        l=self.lib
        c,m,_=l.start(0,0,'CS2 roster discussion')
        l.finish(m,'ok','','complete')
        result={}
        def run():
            try:
                result['rows']=l.search_conversations('CS2 roster')
            except BaseException as exc:
                result['error']=exc
        worker=threading.Thread(target=run)
        worker.start()
        worker.join(10)
        self.assertNotIn('error',result)
        self.assertEqual(result['rows'][0]['id'],c)
        # The connection-owning thread stays usable afterwards.
        self.assertEqual(l.search_conversations('CS2 roster')[0]['id'],c)

    def test_branch(self):
        l = self.lib
        c, m, _ = l.start(0,0,'first')
        l.finish(m,'OK','','complete')
        l.start(c,0,'second')
        original = l.history(c)
        for msg, body in [(m,''),(original[0]['id'],'edited')]:
            new, _, p = l.start(c,0,body,msg)
            self.assertNotEqual(c,new)
            self.assertEqual(p['messages'],[dict(role='user',content=body or 'first')])
            self.assertEqual(l.history(c),original)

    def test_search_backup(self):
        l = self.lib
        pid = l.project(0,'Work','secret')
        for i in range(22):
            c,m,_ = l.start(0,pid,str(i))
            l.finish(m,'needle' if not i else 'ok','','complete')
        self.assertEqual(len(l.chats(pid)),10)
        self.assertEqual(len(l.chats(pid,20)),20)
        self.assertEqual(len(l.chats(query='needle')),1)
        file = self.root/'copy'
        l.backup(file)
        with self.assertRaises(FileExistsError):
            l.export(c,file)
        with self.assertRaises(ValueError):
            l.restore(file)
        clean = self.open('restore')
        clean.restore(file)
        self.assertEqual(clean.history(c),l.history(c))
        self.assertEqual(clean.prompt(pid),'secret')
        clean.export(c,self.root/'out')
        self.assertEqual(json.loads((self.root/'out').read_text())['messages'],l.history(c))

    def test_kill(self):
        pid = os.fork()
        if not pid:
            lib = Library(self.root/'kill')
            p = lib.project(0,'Survive','magic')
            c,m,_ = lib.start(0,p,'sent')
            lib.finish(m,'fragment','','streaming')
            lib.run("delete from messages")
            os.kill(os.getpid(),9)
        self.assertEqual(os.waitpid(pid,0)[1],9)
        lib = self.open('kill')
        self.assertEqual(lib.prompt(1),'magic')
        self.assertEqual([(x['body'],x['status']) for x in lib.history(1)],
                         [('sent','complete'),('fragment','interrupted')])

    def test_failure(self):
        l = self.lib
        with self.assertRaises(BlockingIOError):
            Library(self.root/'test')
        l.run("""create trigger fail before insert on messages when new.role='assistant'
                 begin select raise(abort,'out of space'); end""")
        with self.assertRaisesRegex(sqlite3.Error,'out of space'):
            l.start(0,0,'must roll back')
        self.assertEqual(l.chats(),[])

    def test_import(self):
        data = (json.dumps(dict(type='session_meta',payload=dict(id='stable')))+'\n'+
                json.dumps(dict(type='event_msg',timestamp='2025-01-02T00:00:00Z',
                                payload=dict(type='user_message',message='Hello')))).encode()
        for suffix,raw in [('',data),('.gz',gzip.compress(data)),('.zst',zstd.compress(data))]:
            (self.root/('log.jsonl'+suffix)).write_bytes(raw)
        (self.root/'bad.jsonl').write_bytes(b'{')
        self.assertIn('1 imported · 2 already present · 1 failed',ingest(self.lib,self.root))
        index = self.root/'state.sqlite'
        db = sqlite3.connect(index)
        db.executescript("create table threads(rollout_path text);insert into threads values('/other/log.jsonl');")
        db.close()
        self.assertIn('1 already present',ingest(self.lib,index))
        self.assertEqual(self.lib.history(1)[0]['stamp'],'2025-01-02T00:00:00Z')
        with self.assertRaises(ValueError):
            self.lib.start(1,0,'no')
        self.assertEqual((self.root/'log.jsonl').read_bytes(),data)
