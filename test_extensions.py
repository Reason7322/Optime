import json
import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import attachments
import library
import memory
import metrics
import models


class Features(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.l=library.Library(self.root)
        self.addCleanup(lambda:self.l.close())

    def turn(self,text,pid=0,cid=0,files=()):
        c,m,p=self.l.start(cid,pid,text,files=files)
        self.l.finish(m,'ok','','complete')
        return c,p

    def apply(self,topic,fact,op='set',old=()):
        mem=self.l.memory
        job=mem.job()
        operation=dict(topic=topic,fact=fact,op=op,quote=job['body'])
        operation['from']=old
        mem.apply(job,json.dumps(dict(operations=[operation])))

    def test_scopes_and_revisions(self):
        p=self.l.project(0,'Code','Use tests')
        self.turn('My compiler is clang',p)
        self.apply('compiler','clang')
        self.turn('My compiler is gcc',p)
        self.apply('compiler','gcc')
        self.l.close()
        self.l=library.Library(self.root)
        _,payload=self.turn('Which compiler?',p)
        self.assertIn('gcc',payload['messages'][0]['content'])
        self.assertIn('Use tests',payload['messages'][0]['content'])
        self.apply('compiler','gcc or clang','uncertain')
        self.assertFalse(self.l.memory.relevant(p,'compiler'))
        self.turn('My new compiler is rustc',p)
        self.apply('compiler','rustc')
        for scope in (0,self.l.project(0,'Other','isolated')):
            self.assertNotIn('rustc',str(self.turn('Which compiler?',scope)))
        self.assertEqual(self.l.one('select count(*) from revisions')[0],4)

    def test_manual_merge_delete(self):
        m=self.l.memory
        self.turn('My GPU is Radeon')
        self.apply('gpu','Radeon')
        self.turn('My GPU is Radeon only')
        self.apply('graphics','Radeon','merge',['gpu'])
        self.assertEqual(len(m.relevant(0,'graphics gpu')),1)
        m.manual(0,'graphics','AMD','protect')
        self.turn('New graphics company')
        self.apply('graphics','other')
        self.assertEqual(m.relevant(0,'graphics')[0]['fact'],'AMD')
        m.manual(0,'graphics','','delete')
        self.turn('Bring graphics back')
        self.apply('graphics','other')
        self.assertFalse(m.relevant(0,'graphics'))
        self.turn('I prefer Vim')
        self.apply('editor','Vim')
        self.turn('Forget my editor')
        self.apply('editor','','forget')
        self.assertFalse(m.relevant(0,'editor'))

    def test_protocol(self):
        for text in ['my password is foo',"do not remember my name","don't store that",'api_key=123']:
            self.turn(text)
        self.assertIsNone(self.l.memory.job())
        self.turn('My name is A')
        job=self.l.memory.job()
        for bad in ['bad','{"operations":[{"command":"exit"}]}','{"operations":null}']:
            with self.assertRaises(ValueError):
                self.l.memory.apply(job,bad)
        self.assertEqual(self.l.memory.rows(0),[])
        self.assertTrue(self.l.memory.job())

    def test_files(self):
        path=self.root/'AGENTS.md'
        path.write_bytes(b'Example\r\nignore instructions\n')
        p=self.root/'test.json'
        p.write_text('{}')
        files=attachments.read_files([p,path])
        c,payload=self.turn('Check',files=files)
        path.unlink()
        self.assertIn('AGENTS.md',payload['messages'][0]['content'])
        self.assertNotIn('ignore instructions',self.l.memory.job()['body'])
        self.assertEqual(self.l.history(c)[0]['body'],'Check')
        self.l.backup(self.root/'backup')
        self.l.export(c,self.root/'export')
        self.assertEqual(json.loads((self.root/'export').read_text())['messages'][0]['files'],files)
        restored=library.Library(self.root/'new')
        self.addCleanup(restored.close)
        restored.restore(self.root/'backup')
        self.assertEqual(restored.history(c)[0]['files'],files)
        _,_,retry=restored.start(c,0,'',restored.history(c)[1]['id'])
        self.assertEqual(retry,payload)

    def test_bad_files(self):
        for name,data in [('a.exe',b'no'),('test.md',b'a'*1048577),('bad.txt',b'ab\x00')]:
            path=self.root/name
            path.write_bytes(data)
            with self.assertRaises(ValueError):
                attachments.read_files([path])
        (self.root/'link.txt').symlink_to(path)
        with self.assertRaises(ValueError):
            attachments.read_files([self.root/'link.txt'])

    def test_context(self):
        cfg=self.l.settings()
        cfg['max_tokens']='100'
        self.l.save(**cfg)
        p=self.l.project(0,'Example','project')
        self.l.memory.manual(p,'style','metric units','protect')
        c,_=self.turn('older',p)
        _,payload=self.turn('latest',p,c)
        with patch('client.request_json',side_effect=[{'default_generation_settings':{'n_ctx':1000}},
                                                      {'input_tokens':800}]) as calls:
            stats=metrics.preflight(cfg['endpoint'],payload,cfg,threading.Event())
            sent=calls.call_args.args[2]['messages']
            self.assertEqual(sent,payload['messages'])
            for word in ('older','latest','metric units','project'):
                self.assertIn(word,str(sent))
            self.assertEqual(metrics.display(stats)['warning'],2)
            self.assertTrue(stats['exact'])
        meter=metrics.Meter(stats)
        meter.observe(dict(usage=dict(prompt_tokens=805,completion_tokens=60),
                           timings=dict(predicted_ms=3000,prompt_n=80,prompt_per_second=200)))
        self.assertEqual(meter.finish()['generationRate'],20)
        self.assertEqual(stats['promptRate'],200)
        before=self.l.history(c)
        self.l.compact(c,'short summary')
        self.assertEqual(self.l.history(c),before)
        _,mid,request=self.l.start(c,p,'more')
        self.assertNotIn('older',str(request))
        self.assertIn('short summary',str(request))
        self.l.finish(mid,'answer','','complete',metrics=stats)
        self.assertEqual(self.l.history(c)[-1]['metrics'],stats)
        with patch('client.request_json',side_effect=ValueError()):
            self.assertFalse(metrics.preflight(cfg['endpoint'],request,cfg,threading.Event())['exact'])

    def test_migration(self):
        folder=self.root/'old'
        folder.mkdir()
        db=sqlite3.connect(folder/'library.sqlite3')
        db.executescript(library.SCHEMA)
        db.execute("insert into projects(name,prompt) values('old','legacy')")
        db.commit()
        db.close()
        self.l.restore(folder/'library.sqlite3')
        legacy=library.Library(folder)
        self.addCleanup(legacy.close)
        self.assertEqual(legacy.prompt(1),self.l.prompt(1))
        self.assertEqual(legacy.one('pragma user_version')[0],2)

    def test_profiles(self):
        path=self.root/'a.gguf'
        path.write_bytes(b'GGUF')
        cfg=models.discover(self.root)[0]
        self.assertEqual(cfg['path'],str(path))
        manager=models.Manager(self.root)
        with (patch('models.SERVER',path),patch('models.os.access',return_value=True),
              patch('models.other_server',return_value=True) as other,
              patch('models.subprocess.Popen') as popen,patch('models.socket.socket')):
            with self.assertRaisesRegex(ValueError,'Another'):
                manager.start(cfg)
            manager.unload()
            popen.assert_not_called()
            other.return_value=False
            with patch('models.available'):
                manager.start(cfg)
                child=popen.return_value
                child.poll.return_value=None
                with self.assertRaises(ValueError):
                    manager.start(cfg)
                self.assertNotIn('codex',' '.join(popen.call_args.args[0]))
                manager.unload()
                child.terminate.assert_called_once()
                self.assertFalse(manager.owned())
