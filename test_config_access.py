"""Filesystem tool regressions using only disposable configuration files."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from contextfiles import ContextFiles
from workspace import Workspace


class ConfigAccessTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir='build')
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.config = self.home / '.config'
        self.locked = self.config / 'locked'
        self.locked.mkdir(parents=True)
        env = patch.dict('os.environ', HOME=str(self.home), XDG_CONFIG_HOME=str(self.config))
        env.start()
        self.addCleanup(env.stop)
        self.profile = self.home / 'profile'
        self.profile.mkdir()
        self.backups = self.profile / 'revisions'
        self.roots = [dict(path=str(self.config), write=True),
                      dict(path=str(self.locked), write=False)]
        self.ws = Workspace(self.roots, backup_dir=self.backups,
                            approve=lambda action, preview: True)

    def call(self, name, path, **args):
        return self.ws.execute(name, dict(path=str(path), **args))

    def test_explicit_grant_survives_reload_and_is_advertised(self):
        path = self.config / 'theme.ini'
        path.write_text('color=blue')
        ctx = ContextFiles(self.profile, home=self.home)
        with self.assertRaises(ValueError):
            ctx.access(0).read(path)
        ctx.save(dict(roots=self.roots, instructions=[]))
        loaded = ContextFiles(self.profile, home=self.home)
        self.ws = loaded.access(0)
        tools = {t['function']['name']: t['function']['description'] for t in self.ws.tools()}
        self.assertIn('edit_file', tools)
        self.assertIn('write_file', tools)
        for directory, permission in [(self.config, 'read/write'), (self.locked, 'read')]:
            self.assertIn(json.dumps(str(directory)) + ': ' + json.dumps(permission),
                          tools['list_directory'])
        entries = self.call('list_directory', self.config)['entries']
        self.assertIn(str(path), {entry['path'] for entry in entries})
        hits = self.call('search_files', self.config, query='blue')['entries']
        self.assertEqual([hit['path'] for hit in hits], [str(path)])
        self.assertEqual(self.call('read_file', path)['text'], 'color=blue')
        private = loaded.access(0, private=True)
        self.assertFalse({'write_file', 'edit_file'} & {t['function']['name'] for t in private.tools()})

    def test_nearest_read_only_grant_blocks_even_approved_writes(self):
        path = self.locked / 'theme.ini'
        path.write_text('color=blue')
        self.assertEqual(self.call('read_file', path)['text'], 'color=blue')
        with self.assertRaises(ValueError):
            self.call('write_file', self.locked / 'new.ini', text='color=red')
        with self.assertRaises(ValueError):
            self.call('edit_file', path, old='blue', new='red')
        self.assertEqual(path.read_text(), 'color=blue')

    def test_hidden_and_sensitive_paths_and_contents(self):
        for name in ('.hidden.ini', '.cache/theme.ini', 'credentials.json', 'gh/hosts.yml'):
            path = self.config / name
            path.parent.mkdir(exist_ok=True)
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.call('write_file', path, text='marker')
                path.write_text('marker')
                with self.assertRaises(ValueError):
                    self.call('read_file', path)
                with self.assertRaises(ValueError):
                    self.call('edit_file', path, old='marker', new='replacement')
        entries = self.call('list_directory', self.config)['entries']
        self.assertEqual([entry['path'] for entry in entries], [str(self.locked)])
        path = self.config / 'theme.ini'
        with self.assertRaises(ValueError):
            self.call('write_file', path, text='password=marker')
        path.write_text('password=marker')
        with self.assertRaises(ValueError):
            self.call('read_file', path)
        with self.assertRaises(ValueError):
            self.call('edit_file', path, old='marker', new='replacement')
        self.assertEqual(self.call('search_files', self.config, query='marker')['entries'], [])

    def test_approval_required_for_creation_and_edit_including_documents(self):
        for name in ('theme.lua', 'notes.md'):
            path = self.config / name
            with self.subTest(name=name):
                denied = Mock(return_value=False)
                for callback in (None, denied):
                    self.ws = Workspace(self.roots, backup_dir=self.backups, approve=callback)
                    with self.assertRaises(ValueError):
                        self.call('write_file', path, text='color="blue"')
                    self.assertFalse(path.exists())
                denied.assert_called_once()
                action, preview = denied.call_args.args
                self.assertEqual(action, 'Create file')
                self.assertEqual(json.loads(preview), dict(path=str(path), text='color="blue"'))
                path.write_text('color="blue"')
                denied.reset_mock()
                with self.assertRaises(ValueError):
                    self.call('edit_file', path, old='blue', new='red')
                denied.assert_called_once()
                action, preview = denied.call_args.args
                self.assertEqual(action, 'Edit file')
                self.assertEqual(json.loads(preview), dict(path=str(path), old='blue', new='red'))
                self.assertEqual(path.read_text(), 'color="blue"')
                self.assertFalse(self.backups.exists())

    def test_approved_config_formats_recovery_and_mode(self):
        for suffix in ('.conf', '.cfg', '.ini', '.toml', '.json', '.yaml', '.yml', '.lua', ''):
            with self.subTest(suffix=suffix):
                path = self.config / ('theme' + suffix)
                original = '{"color":"blue"}' if suffix == '.json' else 'color = "blue"'
                self.call('write_file', path, text=original)
                self.assertEqual(self.call('read_file', path)['text'], original)
                path.chmod(0o640)
                change = self.call('edit_file', path, old='blue', new='red')
                self.assertEqual(path.read_text(), original.replace('blue', 'red'))
                self.assertEqual(path.stat().st_mode & 0o777, 0o640)
                revision = self.backups / (change['revision'] + '.json')
                self.assertEqual(json.loads(revision.read_text()), dict(path=str(path), text=original))

    def test_replacement_during_approval_preserves_concurrent_update(self):
        path = self.config / 'theme.ini'
        path.write_text('color=blue')

        def approve(action, preview):
            replacement = self.config / 'replacement.ini'
            replacement.write_text('color=green')
            replacement.replace(path)
            return True

        self.ws = Workspace(self.roots, backup_dir=self.backups, approve=approve)
        with self.assertRaises(ValueError):
            self.call('edit_file', path, old='blue', new='red')
        self.assertEqual(path.read_text(), 'color=green')
        self.assertEqual(set(self.config.iterdir()), {path, self.locked})

    def test_no_traversal_or_links(self):
        outside = self.home / 'outside.ini'
        outside.write_text('color=blue')
        (self.config / 'escape').symlink_to(self.home)
        (self.config / 'link.ini').symlink_to(outside)
        (self.config / 'hard.ini').hardlink_to(outside)
        for name in ('../outside.ini', 'escape/outside.ini', 'link.ini', 'hard.ini'):
            path = self.config / name
            with self.subTest(name=name):
                with self.assertRaises((ValueError, OSError)):
                    self.call('read_file', path)
                with self.assertRaises((ValueError, OSError)):
                    self.call('edit_file', path, old='blue', new='red')
        for name in ('../new.ini', 'escape/new.ini'):
            with self.assertRaises((ValueError, OSError)):
                self.call('write_file', self.config / name, text='color=red')
        self.assertFalse((self.home / 'new.ini').exists())
        self.assertEqual(outside.read_text(), 'color=blue')

    def test_missing_restricted_child_and_explicit_sensitive_root(self):
        self.locked.rmdir()
        ctx = ContextFiles(self.profile, home=self.home)
        ctx.save(dict(roots=self.roots, instructions=[]))
        self.ws = ctx.access(0)
        self.ws.approve = lambda *_: True
        self.locked.mkdir()
        with self.assertRaises(ValueError):
            self.call('write_file', self.locked/'session.conf', text='value=1')
        for name in ('.ssh', '.aws', '.gnupg', '.git', 'credentials'):
            self.assertFalse(Workspace([dict(path=str(self.home/name),write=True)]).tools())

    def test_binary_shell_executable_and_create_conflict(self):
        for name,data,mode in [('binary.conf',b'abc\x00',0o600),('script',b'#!/bin/sh',0o600),
                               ('script.sh',b'echo hello',0o600),('app.lua',b'hello',0o755)]:
            path=self.config/name
            path.write_bytes(data)
            path.chmod(mode)
            with self.assertRaises(ValueError):
                self.call('read_file',path)
            with self.assertRaises(ValueError):
                self.call('edit_file',path,old='h',new='X')
            self.assertEqual(path.read_bytes(),data)
        with self.assertRaises(FileExistsError):
            self.call('write_file',path,text='replacement')
