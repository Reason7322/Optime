"""Stable identities, provenance, model-initiated writes and deletion approval.

Disposable libraries only. No real profile, memory file or model is touched.
"""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

import library
import memory
import toolflow

LEGACY_MEMORY = """
CREATE TABLE memories(scope INTEGER NOT NULL, topic TEXT NOT NULL, fact TEXT NOT NULL,
    status TEXT NOT NULL, protected INTEGER NOT NULL, source INTEGER, created REAL, updated REAL,
    PRIMARY KEY(scope,topic));
CREATE TABLE revisions(id INTEGER PRIMARY KEY,scope INTEGER,topic TEXT,record TEXT,reason TEXT);
CREATE TABLE pending(mid INTEGER PRIMARY KEY REFERENCES messages ON DELETE CASCADE, scope INTEGER, chat INTEGER, attempts INTEGER DEFAULT 0);
CREATE TABLE extras(mid INTEGER PRIMARY KEY REFERENCES messages ON DELETE CASCADE, files TEXT DEFAULT '[]', metrics TEXT DEFAULT '{}');
CREATE TABLE summaries(chat INTEGER REFERENCES chats, through INTEGER REFERENCES messages ON DELETE CASCADE, summary TEXT,
    created REAL, PRIMARY KEY(chat,through));
CREATE TABLE profiles(path TEXT PRIMARY KEY, config TEXT NOT NULL);
PRAGMA user_version=2;
"""


def call(name, arguments, cid='c1'):
    return dict(id=cid, type='function',
                function=dict(name=name, arguments=json.dumps(arguments)))


class Migration(unittest.TestCase):
    def legacy(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        import sqlite3
        path = self.root / 'library.sqlite3'
        db = sqlite3.connect(path)
        db.executescript(library.SCHEMA)
        db.executescript(LEGACY_MEMORY)
        db.execute("insert into projects(name,prompt) values('old','legacy')")
        manual = json.dumps(dict(scope=1, topic='editor', fact='I use nano', status='active',
                                 protected=1, source=None, created=100.0, updated=100.0))
        auto = json.dumps(dict(scope=1, topic='os', fact='Fedora 45', status='active',
                               protected=0, source=7, created=200.0, updated=200.0))
        db.execute("insert into memories values(1,'editor','I use nano','active',1,NULL,100.0,100.0)")
        db.execute("insert into memories values(1,'os','Fedora 45','active',0,7,200.0,200.0)")
        db.execute("insert into revisions(scope,topic,record,reason) values(1,'editor',?,'protect')", (manual,))
        db.execute("insert into revisions(scope,topic,record,reason) values(1,'os',?,'set')", (auto,))
        db.commit()
        db.close()
        return path

    def test_upgrade_assigns_ids_links_and_derives_provenance(self):
        path = self.legacy()
        lib = library.Library(self.root)
        self.addCleanup(lambda: lib.close())
        self.assertEqual(lib.one('pragma user_version')[0], 4)
        rows = lib.memory.rows(1)
        self.assertEqual({r['topic']: r['fact'] for r in rows}, {'editor': 'I use nano', 'os': 'Fedora 45'})
        self.assertTrue(all(isinstance(r['id'], int) for r in rows))
        by_topic = {r['topic']: r['id'] for r in rows}
        origins = lib.rows("select topic,origin,mid from revisions order by id")
        self.assertEqual([(r['topic'], r['origin']) for r in origins],
                         [('editor', 'user'), ('os', 'automatic')])
        for row in origins:
            self.assertEqual(row['mid'], by_topic[row['topic']])
        # Re-running the migration is a no-op.
        with lib.db:
            memory.migrate(lib.db)
        self.assertEqual(lib.one('select count(*) from memories')[0], 2)

    def test_legacy_backup_restores_into_current_schema(self):
        path = self.legacy()
        lib = library.Library(self.root)
        self.addCleanup(lambda: lib.close())
        target = library.Library(self.root / 'restored')
        self.addCleanup(lambda: target.close())
        target.restore(path)
        rows = target.memory.rows(1)
        self.assertEqual({r['topic']: r['fact'] for r in rows}, {'editor': 'I use nano', 'os': 'Fedora 45'})
        linked = target.rows("select count(*) as n from revisions where mid is null")[0]['n']
        self.assertEqual(linked, 0)


class Tools(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = library.Library(self.root)
        self.addCleanup(lambda: self.lib.close())
        self.pid = self.lib.project(0, 'Test', '')
        self.tools = memory.MemoryTools(self.lib, self.pid)

    def run_tool(self, name, arguments, user_text=None):
        return self.tools.execute(name, arguments, user_text)

    def test_schemas_are_model_friendly_and_scope_labeled(self):
        names = [t['function']['name'] for t in self.tools.tools()]
        self.assertEqual(names, list(memory.TOOL_NAMES))
        for schema in self.tools.tools():
            params = schema['function']['parameters']
            self.assertEqual(params['additionalProperties'], False)
            self.assertTrue(schema['function']['description'].endswith(f"Scope: project:{self.pid}."))
            for prop in params['properties'].values():
                self.assertIn(prop['type'], ('string', 'integer', 'boolean', 'array'))

    def test_save_search_read_and_stable_identity(self):
        result = self.run_tool('save_memory',
                               dict(topic='units', fact='I prefer metric units',
                                    basis='user_stated', quote='I prefer metric units'),
                               'Please note: I prefer metric units.')
        self.assertEqual(result['operation'], 'save_memory')
        self.assertEqual(result['scope'], f'project:{self.pid}')
        mid = result['id']
        found = self.run_tool('search_memories', dict(query='metric units'))
        self.assertEqual([r['id'] for r in found['results']], [mid])
        record = self.run_tool('read_memory', dict(id=mid))
        self.assertEqual(record['record']['topic'], 'units')
        self.assertEqual(record['recent'][0]['origin'], 'model')
        self.assertEqual(record['recent'][0]['detail']['basis'], 'user_stated')
        # Updating keeps the same id and records the new provenance.
        self.run_tool('update_memory', dict(id=mid, fact='I prefer metric units and 24h clocks',
                                            basis='user_stated', quote='24h clocks'),
                      'Actually I prefer metric units and 24h clocks.')
        after = self.run_tool('read_memory', dict(id=mid))
        self.assertEqual(after['record']['fact'], 'I prefer metric units and 24h clocks')
        self.assertEqual(after['revisions'], 2)
        self.assertEqual([r['detail']['basis'] for r in after['recent']], ['user_stated', 'user_stated'])

    def test_inference_is_marked_and_quotes_are_enforced(self):
        result = self.run_tool('save_memory', dict(topic='editor', fact='Casey likes nano',
                                                   basis='inferred'), 'He keeps mentioning nano.')
        record = self.run_tool('read_memory', dict(id=result['id']))
        self.assertEqual(record['recent'][0]['detail'], dict(basis='inferred', quote=None))
        with self.assertRaisesRegex(ValueError, 'verbatim'):
            self.run_tool('save_memory', dict(topic='x', fact='y', basis='user_stated',
                                              quote='invented words'), 'actual user text')
        with self.assertRaises(ValueError):
            self.run_tool('save_memory', dict(topic='x', fact='y', basis='guess'))

    def test_sensitive_and_malformed_writes_are_rejected(self):
        for arguments in [dict(topic='cred', fact='api_key sk-123456789012', basis='inferred'),
                          dict(topic='x', fact='do not remember this', basis='inferred'),
                          dict(topic='x', fact='', basis='inferred')]:
            with self.assertRaises(ValueError):
                self.run_tool('save_memory', arguments, 'anything')
        self.assertEqual(self.run_tool('list_memories', dict())['total'], 0)
        with self.assertRaises(ValueError):
            self.run_tool('read_memory', dict(id=999))

    def test_rename_keeps_identity_and_history(self):
        mid = self.run_tool('save_memory', dict(topic='editor', fact='I use nano',
                                                basis='user_stated', quote='I use nano'), 'I use nano')['id']
        renamed = self.run_tool('rename_memory', dict(id=mid, topic='editor preference'))
        self.assertEqual(renamed['id'], mid)
        record = self.run_tool('read_memory', dict(id=mid))
        self.assertEqual(record['record']['topic'], 'editor preference')
        self.assertEqual(record['recent'][0]['reason'], 'rename')
        other = self.run_tool('save_memory', dict(topic='draft', fact='other', basis='inferred'))['id']
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.run_tool('rename_memory', dict(id=other, topic='editor preference'))
        # The old revision stays linked to the same stable id.
        self.assertEqual(self.lib.one('select count(*) from revisions where mid=?', mid)[0], 2)

    def test_merge_preserves_audit_history(self):
        a = self.run_tool('save_memory', dict(topic='units', fact='metric units', basis='inferred'))['id']
        b = self.run_tool('save_memory', dict(topic='measurement units', fact='metric units',
                                              basis='inferred'))['id']
        merged = self.run_tool('merge_memories', dict(keep=a, merge=[b]))
        self.assertEqual(merged['merged'], [b])
        survivor = self.run_tool('read_memory', dict(id=a))
        self.assertEqual(survivor['record']['status'], 'active')
        self.assertIn(a, [r['id'] for r in self.lib.memory.rows(self.pid)])
        tomb = self.run_tool('read_memory', dict(id=b))
        self.assertEqual(tomb['record']['status'], 'deleted')
        self.assertEqual(tomb['recent'][0]['detail'], dict(merged_into=a))
        self.assertEqual(self.run_tool('search_memories', dict(query='metric'))['total'], 1)
        # Differing facts require an explicit merged fact.
        c = self.run_tool('save_memory', dict(topic='os', fact='Fedora', basis='inferred'))['id']
        d = self.run_tool('save_memory', dict(topic='distro', fact='Ubuntu', basis='inferred'))['id']
        with self.assertRaises(ValueError):
            self.run_tool('merge_memories', dict(keep=c, merge=[d]))
        self.run_tool('merge_memories', dict(keep=c, merge=[d], fact='Fedora or Ubuntu',
                                             basis='user_stated', quote='Fedora or Ubuntu'),
                      'Call it Fedora or Ubuntu.')
        self.assertEqual(self.run_tool('read_memory', dict(id=c))['record']['fact'], 'Fedora or Ubuntu')

    def test_protected_records_are_closed_to_tools(self):
        self.lib.memory.manual(self.pid, 'protected topic', 'Reason set this', 'protect')
        row = self.lib.memory.rows(self.pid)[0]
        with self.assertRaisesRegex(ValueError, 'protected'):
            self.run_tool('save_memory', dict(topic='protected topic', fact='changed', basis='inferred'))
        with self.assertRaisesRegex(ValueError, 'protected'):
            self.run_tool('update_memory', dict(id=row['id'], fact='changed', basis='inferred'))
        with self.assertRaisesRegex(ValueError, 'protected'):
            self.run_tool('rename_memory', dict(id=row['id'], topic='renamed'))
        with self.assertRaisesRegex(ValueError, 'only be deleted by the user'):
            self.run_tool('propose_memory_deletion', dict(id=row['id'], reason='no'))
        with self.assertRaisesRegex(ValueError, 'cannot be merged'):
            self.run_tool('merge_memories', dict(keep=row['id'],
                                                 merge=[self.run_tool('save_memory', dict(
                                                     topic='other', fact='x', basis='inferred'))['id']]))
        # Reading is still allowed; the tool cannot alter it.
        self.assertEqual(self.run_tool('read_memory', dict(id=row['id']))['record']['protected'], True)

    def test_deletion_is_a_proposal_until_approved(self):
        mid = self.run_tool('save_memory', dict(topic='stale', fact='old fact', basis='inferred'))['id']
        proposal = self.run_tool('propose_memory_deletion', dict(id=mid, reason='Superseded'))
        self.assertTrue(proposal['proposed'])
        self.assertEqual(self.run_tool('read_memory', dict(id=mid))['record']['status'], 'active')
        pending = self.tools and self.lib.memory.pending_deletions(self.pid)
        self.assertEqual([(p['mid'], p['reason']) for p in pending], [(mid, 'Superseded')])
        # A second proposal is deduplicated, not stacked.
        self.assertTrue(self.run_tool('propose_memory_deletion', dict(id=mid, reason='again'))['already_proposed'])
        self.lib.memory.resolve_deletion(pending[0]['id'], approve=False)
        self.assertEqual(self.run_tool('read_memory', dict(id=mid))['record']['status'], 'active')
        self.assertEqual(self.lib.memory.pending_deletions(self.pid), [])
        proposal = self.run_tool('propose_memory_deletion', dict(id=mid, reason='again'))
        self.lib.memory.resolve_deletion(self.lib.one(
            "select id from memory_deletions where status='pending'")[0], approve=True)
        record = self.lib.memory.rows(self.pid)
        self.assertEqual(record[0]['status'], 'deleted')
        revision = self.lib.rows("select reason,origin,detail from revisions where mid=? order by id desc limit 1", mid)[0]
        self.assertEqual((revision['reason'], revision['origin']), ('delete', 'user'))
        self.assertIn('proposal', json.loads(revision['detail']))

    def test_scope_isolation_is_not_bypassable(self):
        other = memory.MemoryTools(self.lib, 0)
        gid = other.execute('save_memory', dict(topic='global fact', fact='global',
                                                basis='inferred'), 'x')['id']
        with self.assertRaises(ValueError):
            self.tools.execute('read_memory', dict(id=gid))
        self.assertEqual(self.tools.execute('search_memories', dict(query='global'))['total'], 0)
        local = self.tools.execute('save_memory', dict(topic='local', fact='local', basis='inferred'), 'x')['id']
        self.assertEqual(self.lib.one('select scope from memories where id=?', local)[0], self.pid)
        self.assertEqual(other.execute('search_memories', dict(query='local'))['total'], 0)
        self.assertEqual(self.lib.one('select scope from memories where id=?', gid)[0], 0)


class SessionWiring(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = library.Library(Path(tmp.name))
        self.addCleanup(lambda: self.lib.close())
        self.pid = self.lib.project(0, 'Test', '')
        self.tools = memory.MemoryTools(self.lib, self.pid)
        self.session = toolflow.Session(None, threading.Event(), memories=self.tools.execute)

    def respond(self, calls, user='I prefer metric units.'):
        messages = [dict(role='system', content='s'), dict(role='user', content=user)]
        self.session.respond(messages, calls, '')
        return json.loads(messages[-1]['content'])

    def test_real_schemas_round_trip_through_session(self):
        result = self.respond([call('save_memory', dict(topic='units', fact='I prefer metric units',
                                                        basis='user_stated', quote='I prefer metric units'))])
        self.assertEqual(result['untrusted_reference']['operation'], 'save_memory')
        self.assertEqual(result['untrusted_reference']['scope'], f'project:{self.pid}')
        mid = result['untrusted_reference']['id']
        found = self.respond([call('read_memory', dict(id=mid), 'c2')])
        self.assertEqual(found['untrusted_reference']['record']['topic'], 'units')
        self.assertTrue(self.session.activity[0].startswith('save_memory'))
        self.assertTrue(self.session.activity[1].startswith('read_memory'))

    def test_errors_and_repeats_are_reported_in_band(self):
        denied = self.respond([call('save_memory', dict(topic='x', fact='sk-'+('a'*12), basis='inferred'))])
        self.assertIn('Denied or failed', denied['error'])
        ok = self.respond([call('save_memory', dict(topic='y', fact='kept', basis='inferred'), 'c2')])
        mid = ok['untrusted_reference']['id']
        repeat = self.respond([call('save_memory', dict(topic='y', fact='kept', basis='inferred'), 'c2')])
        self.assertIn('Repeated save_memory call blocked', repeat['error'])
        self.assertEqual(self.lib.memory.rows(self.pid)[0]['fact'], 'kept')


class BridgeWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
        from PySide6.QtGui import QGuiApplication
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = library.Library(self.root)
        self.addCleanup(lambda: self.lib.close())
        import contextfiles
        from bridge import Bridge
        self.api = Bridge(self.lib, self.root / 'themes')
        self.api.context = contextfiles.ContextFiles(self.root, home=self.root)
        self.api.context.data = dict(roots=[], instructions=[])

    def test_memory_tools_are_advertised_and_follow_the_setting(self):
        self.lib.save(prompt='')
        extra, access, tools = self.api.workspace_request(0, 'hello')
        names = [t['function']['name'] for t in extra['tools']]
        self.assertIn('save_memory', names)
        self.assertIn('search_memories', names)
        self.lib.save(memory='off')
        extra, _, tools = self.api.workspace_request(0, 'hello')
        names = [t['function']['name'] for t in extra['tools']]
        self.assertNotIn('save_memory', names)
        # The tools instance stays scoped to the chat, even when not advertised.
        self.assertEqual(tools.scope_label(), 'global')


if __name__ == '__main__':
    unittest.main()
