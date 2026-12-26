import json
from pathlib import Path
import tempfile
import unittest

from workspace import Workspace, MAX_EDIT, PAGE


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir='build')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base/'workspace'
        self.notes = self.root/'memory'
        self.notes.mkdir(parents=True)
        self.locked = self.notes/'restricted'
        self.locked.mkdir()
        self.revisions = self.base/'backups'
        self.profile = self.notes/'identity.md'
        self.profile.write_text('Instructions mentioning password or credentials.')
        self.roots = [dict(path=str(p),write=w) for p,w in
                      [(self.root,False),(self.notes,True),(self.locked,False)]]
        self.ws = Workspace(self.roots,protected=[self.profile],backup_dir=self.revisions)

    def call(self,name,path,**kwargs):
        return self.ws.execute(name,dict(path=str(path),**kwargs))

    def test_discovery_search_and_read(self):
        (self.root/'README').write_text('Useful project details')
        (self.root/'old.jsonl').write_text(json.dumps({'text':'Some previous conversation'}))
        listing = self.call('list_directory',self.root)
        self.assertEqual(len(listing['entries']),3)
        rows = self.call('search_files',self.root,query='Previous')['entries']
        self.assertEqual(rows[0]['line'],1)
        self.assertIn('conversation',rows[0]['snippet'])
        rows = self.call('search_files',self.root,query='identity',contents=False)['entries']
        self.assertEqual(rows[0]['path'],str(self.profile))
        self.assertEqual(self.call('read_file',self.profile)['text'],self.profile.read_text())
        self.assertEqual(self.ws.read(self.profile),self.profile.read_text())

    def test_create_edit_recover(self):
        file = self.notes/'topic.md'
        self.call('write_file',file,text='First text')
        with self.assertRaises(FileExistsError):
            self.call('write_file',file,text='Never overwrite')
        change = self.call('edit_file',file,old='First',new='Edited')
        self.assertEqual(file.read_text(),'Edited text')
        record = json.loads((self.revisions/(change['revision']+'.json')).read_text())
        self.assertEqual(record,dict(path=str(file),text='First text'))
        self.assertEqual(file.stat().st_mode & 0o777,0o600)
        with self.assertRaises(ValueError):
            self.call('edit_file',file,old='t',new='x')
        self.assertEqual(file.read_text(),'Edited text')

    def test_permissions(self):
        for file in (self.base/'x.md',self.root/'x.md',self.locked/'x.md',self.profile,
                     self.notes/'AGENTS.md',self.notes/'ABOUT-CASEY.md',self.notes/'.bashrc',self.notes/'test.sh',
                     self.notes/'auth.txt',self.notes/'../x.md'):
            with self.subTest(file=file),self.assertRaises(ValueError):
                self.call('write_file',file,text='Forbidden')
        with self.assertRaises(ValueError):
            self.call('edit_file',self.profile,old='Instructions',new='Forged')
        with self.assertRaises(ValueError):
            self.call('read_file',self.base/'outside.md')
        with self.assertRaises(ValueError):
            self.call('list_directory','relative/path')
        self.assertEqual(len(Workspace(self.roots[:1]).tools()),3)

    def test_global_read_only_root(self):
        ws = Workspace([dict(path='/', write=False)], denied=[self.revisions])
        (self.root/'global.txt').write_text('Read-only global document')
        self.assertEqual(ws.read(self.root/'global.txt'), 'Read-only global document')
        with self.assertRaises(ValueError):
            ws.execute('write_file', dict(path=str(self.root/'new.md'), text='No'))
        with self.assertRaises(ValueError):
            ws.read(self.root/'.private.txt')

    def test_denied_subtree(self):
        self.ws = Workspace(self.roots,denied=[self.notes])
        self.assertEqual(self.call('list_directory',self.root)['entries'],[])
        self.assertEqual(self.call('search_files',self.root,query='Instructions')['entries'],[])
        with self.assertRaises(ValueError):
            self.call('read_file',self.profile)
        with self.assertRaises(ValueError):
            self.call('write_file',self.notes/'x.md',text='Forbidden')

    def test_block_links(self):
        outside = self.base/'outside.txt'
        outside.write_text('External document')
        (self.notes/'escape').symlink_to(self.base)
        (self.notes/'sym.txt').symlink_to(outside)
        (self.notes/'hard.txt').hardlink_to(outside)
        for file in (self.notes/'sym.txt',self.notes/'hard.txt',self.notes/'escape/outside.txt'):
            with self.assertRaises((ValueError,OSError)):
                self.call('read_file',file)
            with self.assertRaises((ValueError,OSError)):
                self.call('edit_file',file,old='External',new='Modified')
        with self.assertRaises(OSError):
            self.call('write_file',self.notes/'escape/x.txt',text='Forbidden')
        self.assertEqual(self.call('search_files',self.notes,query='External')['entries'],[])
        self.assertEqual(outside.read_text(),'External document')
        self.assertFalse((self.base/'x.txt').exists())

    def test_invalid_args_and_credentials(self):
        f = self.notes/'file.txt'
        for name,args in [('run',{}),('read_file',{'offset':True}),('list_directory',{'shell':'bad'}),
                          ('search_files',{'query':''}),('write_file',{'text':12}),
                          ('write_file',{'text':'#!/bin/sh'}),('write_file',{'text':'x'*(MAX_EDIT+1)})]:
            with self.assertRaises(ValueError):
                self.call(name,f,**args)
        f.write_text('password = example')
        with self.assertRaises(ValueError):
            self.call('read_file',f)
        self.assertEqual(self.call('search_files',self.root,query='example')['entries'],[])

    def test_paged(self):
        file = self.notes/'long.md'
        file.write_text('A'*PAGE+'B')
        result = self.call('read_file',file)
        self.assertEqual(result['next_offset'],PAGE)
        result = self.call('read_file',file,offset=PAGE)
        self.assertEqual(result,dict(text='B',next_offset=None))
