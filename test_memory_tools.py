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

    def test_long_technical_facts_save(self):
        for topic, fact in [
                ('commit', 'Commit d32daab5a07a9436edecc7091d3d66d1228336ba'),
                ('path', 'Sources in /opt/projects/notification_manager/integration/tests'),
                ('url', 'Docs at https://example.org/projects/notification_manager/integration/tests')]:
            with self.subTest(topic=topic):
                saved = self.run_tool('save_memory', dict(topic=topic, fact=fact, basis='inferred'))
                record = self.run_tool('read_memory', dict(id=saved['id']))
                self.assertEqual(record['record']['fact'], fact)

    def test_sensitive_facts_keep_error_code(self):
        for fact in ['password=hunter2', 'api_key=abc123', 'token: abc123',
                     'sk-abcdef123456', 'Bearer abc123', 'do not remember this']:
            with self.subTest(fact=fact):
                with self.assertRaises(memory.MemoryToolError) as ctx:
                    self.run_tool('save_memory', dict(topic='test', fact=fact, basis='inferred'))
                self.assertEqual(ctx.exception.code, 'sensitive_content')
        self.assertEqual(self.run_tool('list_memories', dict())['total'], 0)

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


class LargeFacts(unittest.TestCase):
    """8,000-character memories, precise validation and clean retry recovery."""

    BASE = 'Casey prefers detailed, evidence-backed reports. '

    def fact(self, length):
        return (self.BASE * (length // len(self.BASE) + 1))[:length]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = library.Library(self.root)
        self.addCleanup(lambda: self.lib.close())
        self.pid = self.lib.project(0, 'Test', '')
        self.tools = memory.MemoryTools(self.lib, self.pid)

    def test_eight_thousand_characters_accepted_and_persisted(self):
        fact = self.fact(8000)
        mid = self.tools.execute('save_memory',
                                 dict(topic='reporting', fact=fact, basis='inferred'))['id']
        read = self.tools.execute('read_memory', dict(id=mid))
        self.assertEqual(read['fact_full'], fact)
        self.assertEqual(len(read['fact_full']), 8000)
        # A fresh tool instance reads the same complete record from storage.
        other = memory.MemoryTools(self.lib, self.pid)
        self.assertEqual(other.execute('read_memory', dict(id=mid))['fact_full'], fact)

    def test_8001_rejected_with_exact_diagnostics_and_no_side_effects(self):
        with self.assertRaises(memory.MemoryToolError) as ctx:
            self.tools.execute('save_memory',
                               dict(topic='reporting', fact=self.fact(8001), basis='inferred'))
        self.assertEqual(ctx.exception.code, 'fact_too_long')
        self.assertIn('8001', str(ctx.exception))
        self.assertIn('8000', str(ctx.exception))
        self.assertEqual(self.lib.memory.rows(self.pid), [])

    def test_update_and_merge_accept_large_facts(self):
        mid = self.tools.execute('save_memory',
                                 dict(topic='reporting', fact='short', basis='inferred'))['id']
        updated = self.tools.execute('update_memory', dict(id=mid, fact=self.fact(8000), basis='inferred'))
        self.assertTrue(updated['updated'])
        self.assertEqual(self.tools.execute('read_memory', dict(id=mid))['fact_full'], self.fact(8000))
        with self.assertRaises(memory.MemoryToolError) as ctx:
            self.tools.execute('update_memory', dict(id=mid, fact=self.fact(8001), basis='inferred'))
        self.assertEqual(ctx.exception.code, 'fact_too_long')
        a = self.tools.execute('save_memory', dict(topic='one', fact='same', basis='inferred'))['id']
        b = self.tools.execute('save_memory', dict(topic='two', fact='same', basis='inferred'))['id']
        merged = self.tools.execute('merge_memories', dict(keep=a, merge=[b], fact=self.fact(8000),
                                                           basis='inferred'))
        self.assertEqual(len(merged['fact']), 8000)
        self.assertEqual(self.tools.execute('read_memory', dict(id=a))['fact_full'], self.fact(8000))
        c = self.tools.execute('save_memory', dict(topic='three', fact='same', basis='inferred'))['id']
        d = self.tools.execute('save_memory', dict(topic='four', fact='same', basis='inferred'))['id']
        with self.assertRaises(memory.MemoryToolError):
            self.tools.execute('merge_memories', dict(keep=c, merge=[d], fact=self.fact(8001),
                                                      basis='inferred'))

    def test_manual_edit_accepts_8000_and_rejects_8001(self):
        self.lib.memory.manual(self.pid, 'manual', self.fact(8000), 'release')
        self.assertEqual(self.lib.memory.rows(self.pid)[0]['fact'], self.fact(8000))
        with self.assertRaisesRegex(ValueError, '8001 characters; the maximum is 8000'):
            self.lib.memory.manual(self.pid, 'manual', self.fact(8001), 'release')

    def test_many_memories_have_no_aggregate_ceiling(self):
        for i in range(40):
            self.tools.execute('save_memory',
                               dict(topic=f'topic {i}', fact=f'Durable fact {i} about the project.',
                                    basis='inferred'))
        self.assertEqual(len(self.lib.memory.rows(self.pid)), 40)
        self.assertEqual(self.tools.execute('list_memories', dict())['total'], 40)


class SecretFilterAndEvidenceWindow(unittest.TestCase):
    """Benign auth prose stays eligible; genuine secret patterns stay rejected.

    Verdict recorded here for the reported defects: quote outcomes are a pure
    function of (fact, quote, conversation state) — 20 fresh identical states
    yield identical outcomes. The hidden state is the evidence window: the
    visible branch user turns after the last summary, minus SECRET/PRIVATE
    turns. Within the window, reach is complete regardless of conversation
    length; after compaction the window restarts, so quotes from turns before
    the summary are rejected by design (a summary is not user evidence).
    """

    JOURNEY = ('I started on Alpha Linux, moved to Beta Linux, then tried Gamma Linux, '
               'dug a practice machine, and finally landed on Fedora after testing.')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = library.Library(self.root)
        self.addCleanup(lambda: self.lib.close())
        self.pid = self.lib.project(0, 'Test', '')

    def turn(self, body, cid=0):
        cid, mid, _ = self.lib.start(cid, self.pid, body)
        self.lib.finish(mid, 'ok', '', 'complete')
        return cid, mid

    def save(self, cid, mid, topic, fact, quote):
        tools = memory.MemoryTools(self.lib, self.pid)
        session = toolflow.Session(None, threading.Event(), memories=tools.execute)
        session.user_text = self.lib.user_evidence(cid, mid)
        messages = []
        session.respond(messages, [call('save_memory', dict(
            topic=topic, fact=fact, basis='user_stated', quote=quote))], '')
        return json.loads(messages[-1]['content'])

    def test_benign_auth_prose_accepted_and_secrets_rejected(self):
        prose = ('My sudo password was broken after the update, so I booted from a '
                 'USB stick and reset it.')
        cid, mid = self.turn(prose)
        result = self.save(cid, mid, 'sudo story', prose, prose)
        self.assertIn('untrusted_reference', result)
        self.assertTrue(result['untrusted_reference']['created'])
        # The turn is evidence-eligible now, not filtered out as a secret.
        self.assertIn(prose, self.lib.user_evidence(cid, mid))
        for secret in ['password=hunter2', 'password: hunter2', 'api_key=abc123',
                       'token: abc123', 'sk-abcdef123456', 'Bearer abc123']:
            with self.assertRaises(memory.MemoryToolError) as ctx:
                memory._fact(secret)
            self.assertEqual(ctx.exception.code, 'sensitive_content')
            self.assertTrue(memory.SECRET.search(secret))
        for benign in ['My sudo password was broken.', 'The password prompt kept failing.',
                       'I reset my sudo password with a recovery key.',
                       'passwordless login is configured here.']:
            self.assertFalse(memory.SECRET.search(benign), benign)

    def test_identical_pair_replays_with_one_outcome(self):
        # The previously failing fact+quote pair replays with identical outcomes
        # across 20 fresh identical conversation states.
        outcomes = set()
        for _ in range(20):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            lib = library.Library(Path(tmp.name))
            pid = lib.project(0, 'Replay', '')
            cid, mid, _ = lib.start(0, pid, self.JOURNEY)
            lib.finish(mid, 'ok', '', 'complete')
            tools = memory.MemoryTools(lib, pid)
            session = toolflow.Session(None, threading.Event(), memories=tools.execute)
            session.user_text = lib.user_evidence(cid, mid)
            messages = []
            session.respond(messages, [call('save_memory', dict(
                topic='linux journey',
                fact=('Distro journey: Alpha Linux, Beta Linux, Gamma Linux, '
                      'a practice machine, then Fedora via coin flip.'),
                basis='user_stated', quote=self.JOURNEY))], '')
            outcomes.add(json.dumps(json.loads(messages[-1]['content']), sort_keys=True))
            lib.close()
        self.assertEqual(len(outcomes), 1)
        self.assertIn('"created": true', next(iter(outcomes)))

    def test_evidence_window_reach_and_compaction_verdict(self):
        # Synthetic long conversation: an early quote is accepted within the
        # window no matter how many turns follow. After compaction the window
        # restarts at the summary and the pre-summary quote is rejected by
        # design — state dependence, not non-determinism, not a reach defect.
        early = 'I started my Linux journey on Alpha Linux before trying anything else.'
        cid = mid = 0
        for i in range(21):
            cid, mid = self.turn(early if i == 0 else f'Turn {i} of a long computing conversation.', cid)
        self.assertEqual(len(self.lib.user_evidence(cid, mid)), 21)
        result = self.save(cid, mid, 'journey', early, early)
        self.assertTrue(result['untrusted_reference']['created'])
        self.lib.compact(cid, 'Summary of the early journey discussion.')
        cid, mid = self.turn('What distro am I on now?', cid)
        self.assertEqual(len(self.lib.user_evidence(cid, mid)), 1)
        result = self.save(cid, mid, 'journey after summary', early, early)
        self.assertEqual(result['error']['code'], 'quote_not_found')
        self.assertEqual(self.lib.memory.rows(self.pid)[0]['fact'], early)

    def test_live_linux_journey_fact_succeeds_first_try(self):
        # Acceptance replay: a sample fact, quoted verbatim from
        # a fresh user message, succeeds on the first attempt.
        cid, mid = self.turn(self.JOURNEY)
        fact = ('Linux journey: Alpha Linux, then Beta Linux, then Gamma Linux, '
                'a practice machine, and finally Fedora after testing.')
        result = self.save(cid, mid, 'linux journey', fact, self.JOURNEY)
        self.assertIn('untrusted_reference', result)
        self.assertTrue(result['untrusted_reference']['created'])
        row = self.lib.memory.rows(self.pid)[0]
        self.assertEqual(row['fact'], fact)
        self.assertEqual(row['status'], 'active')


class QuoteEvidence(unittest.TestCase):
    """Quotation evidence tolerates harmless whitespace, not unsupported claims.

    Reproduces the live failure where collapsing a double space inside an
    otherwise authentic user_stated quotation rejected the memory write.
    Disposable libraries only; stored text is never normalized.
    """
    SOURCE = 'I really  like this feature. It saves me time.'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = library.Library(Path(tmp.name))
        self.addCleanup(lambda: self.lib.close())
        self.pid = self.lib.project(0, 'Test', '')
        self.tools = memory.MemoryTools(self.lib, self.pid)

    def save(self, quote, source=None):
        return self.tools.execute('save_memory', dict(
            topic='feature preference', fact='I really like this feature',
            basis='user_stated', quote=quote),
            self.SOURCE if source is None else source)

    def error(self, code, fn, *args):
        with self.assertRaises(memory.MemoryToolError) as caught:
            fn(*args)
        self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def test_exact_quote_succeeds(self):
        source = 'I really like this feature.'
        self.assertTrue(self.save('I really like this feature.', source)['id'])

    def test_collapsed_double_space_succeeds(self):
        # The reported live failure: the source has 'really  like' (two spaces)
        # and the model's quotation collapsed it to one.
        self.assertTrue(self.save('I really like this feature.',
                                  'I really  like this feature.')['id'])

    def test_tabs_and_spaces_interchange(self):
        self.assertTrue(self.save('I really like this feature.',
                                  'I really\tlike this feature.')['id'])

    def test_single_line_break_matches_space(self):
        self.assertTrue(self.save('I really like this feature.',
                                  'I really\nlike this feature.')['id'])

    def test_mixed_whitespace_matches(self):
        self.assertTrue(self.save('I really like this feature.',
                                  'I  really\t\n like this  feature.')['id'])

    def test_leading_and_trailing_whitespace_matches(self):
        self.assertTrue(self.save('  I really like this feature.\t',
                                  'I really  like this feature.')['id'])

    def test_matching_paragraph_boundaries_succeed(self):
        source = 'I really like\n\nthis feature. It saves me time.'
        self.assertTrue(self.save('I really like\n\nthis feature.', source)['id'])
        # A boundary padded with spaces/tabs is still a paragraph boundary.
        self.assertTrue(self.save('I really like\n \t\nthis feature.', source)['id'])

    def test_quotation_cannot_cross_unmatched_paragraph_boundary(self):
        # Source paragraph boundary absent from the quotation: rejected.
        self.error('quote_not_found', self.save, 'I really like this feature.',
                   'I really like\n\nthis feature.')
        # Quotation boundary absent from the source: rejected as well.
        self.error('quote_not_found', self.save, 'I really like\n\nthis feature.',
                   'I really like this feature.')

    def test_empty_and_whitespace_only_quotes_fail(self):
        for quote in ('', '   ', '\t\n '):
            message = self.error('empty_quote', self.save, quote)
            self.assertIn('no meaningful text', message)

    def test_missing_quote_fails(self):
        args = dict(topic='feature preference', fact='x', basis='user_stated')
        message = self.error('missing_quote', self.tools.execute, 'save_memory', args,
                             self.SOURCE)
        self.assertIn('none was provided', message)

    def test_material_changes_still_fail(self):
        source = 'I really like this feature. It costs 3 dollars.'
        for quote in ('I truly like this feature.',                     # wording
                      "I really don't like this feature.",              # negation
                      'I really like this feature. It costs 4 dollars.',  # number
                      'I really like this feature!'):                   # punctuation
            self.error('quote_not_found', self.save, quote, source)

    def test_success_preserves_original_quote_and_provenance(self):
        result = self.save('I really like this feature.', 'I really  like this feature.')
        record = self.tools.execute('read_memory', dict(id=result['id']))
        detail = record['recent'][0]['detail']
        self.assertEqual(detail['basis'], 'user_stated')
        # Stored verbatim as submitted; normalization is validation-only.
        self.assertEqual(detail['quote'], 'I really like this feature.')
        self.assertEqual(record['record']['fact'], 'I really like this feature')

    def test_failed_writes_leave_records_and_history_untouched(self):
        mid = self.save('I really like this feature.', 'I really  like this feature.')['id']
        before = self.lib.memory.rows(self.pid)
        revisions = self.lib.one('select count(*) from revisions')[0]
        self.error('quote_not_found', self.save, 'I truly dislike this feature.',
                   'I really  like this feature.')
        self.error('quote_not_found', self.tools.execute, 'update_memory',
                   dict(id=mid, fact='tampered', basis='user_stated', quote='invented words'),
                   'I really  like this feature.')
        self.assertEqual(self.lib.memory.rows(self.pid), before)
        self.assertEqual(self.lib.one('select count(*) from revisions')[0], revisions)
        self.assertEqual(self.lib.one('select fact from memories where id=?', mid)[0],
                         'I really like this feature')

    def test_update_memory_is_consistent_with_save(self):
        mid = self.save('I really like this feature.', 'I really  like this feature.')['id']
        updated = self.tools.execute('update_memory', dict(
            id=mid, fact='I really like this feature and tabs', basis='user_stated',
            quote='I really like this feature and tabs'),
            'I really  like this feature and tabs.')
        self.assertTrue(updated['updated'])
        record = self.tools.execute('read_memory', dict(id=mid))
        self.assertEqual(record['recent'][0]['detail']['quote'],
                         'I really like this feature and tabs')

    def test_invalid_memory_ids_fail(self):
        self.error('invalid_memory_id', self.tools.execute, 'read_memory', dict(id=999))
        self.error('invalid_memory_id', self.tools.execute, 'read_memory', dict(id='7'))
        self.error('invalid_memory_id', self.tools.execute, 'update_memory',
                   dict(id=999, fact='x', basis='inferred'))
        self.error('invalid_memory_id', self.tools.execute, 'rename_memory',
                   dict(id=999, topic='t'))
        self.error('invalid_memory_id', self.tools.execute, 'propose_memory_deletion',
                   dict(id=999, reason='r'))

    def test_scope_and_protection_restrictions_still_enforced(self):
        self.lib.memory.manual(self.pid, 'locked', 'Reason set this', 'protect')
        row = next(r for r in self.lib.memory.rows(self.pid) if r['topic'] == 'locked')
        self.error('protected_memory', self.tools.execute, 'save_memory',
                   dict(topic='locked', fact='changed', basis='inferred'))
        self.error('protected_memory', self.tools.execute, 'update_memory',
                   dict(id=row['id'], fact='changed', basis='inferred'))
        self.error('protected_memory', self.tools.execute, 'rename_memory',
                   dict(id=row['id'], topic='renamed'))
        other = memory.MemoryTools(self.lib, 0)
        gid = other.execute('save_memory', dict(topic='global fact', fact='g',
                                                basis='inferred'))['id']
        self.error('invalid_memory_id', self.tools.execute, 'read_memory', dict(id=gid))
        with self.assertRaises(memory.MemoryToolError) as caught:
            memory.MemoryTools(self.lib, 'not-a-scope')
        self.assertEqual(caught.exception.code, 'invalid_scope')


class QuoteNormalization(unittest.TestCase):
    def test_paragraph_aware_whitespace_collapse(self):
        norm = memory._normalized_text
        self.assertEqual(norm('I  really\tlike\nthis feature.  '), 'I really like this feature.')
        self.assertEqual(norm('a\n\nb'), 'a\n\nb')
        self.assertEqual(norm('a\n \t\nb'), 'a\n\nb')  # padded boundary is still a boundary
        self.assertEqual(norm('a\n\n\nb'), 'a\n\nb')
        self.assertEqual(norm('  a  \n\n  b  '), 'a\n\nb')

    def test_quote_matches_rejects_non_strings_and_empties(self):
        self.assertFalse(memory._quote_matches('  ', 'anything'))
        self.assertFalse(memory._quote_matches('quote', None))
        self.assertFalse(memory._quote_matches('quote', 42))
        self.assertTrue(memory._quote_matches('like this', 'I really  like this feature.'))


class StructuredEvidenceErrors(unittest.TestCase):
    """Tool-result errors carry stable codes and actionable guidance."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = library.Library(Path(tmp.name))
        self.addCleanup(lambda: self.lib.close())
        self.pid = self.lib.project(0, 'Test', '')
        self.tools = memory.MemoryTools(self.lib, self.pid)
        self.session = toolflow.Session(None, threading.Event(), memories=self.tools.execute)

    def respond(self, calls, user='I really  like this feature.'):
        messages = [dict(role='system', content='s'), dict(role='user', content=user)]
        self.session.user_text=user
        self.session.respond(messages, calls, '')
        return json.loads(messages[-1]['content'])

    def test_quote_mismatch_returns_structured_actionable_error(self):
        result = self.respond([call('save_memory', dict(
            topic='feature', fact='I really like this feature', basis='user_stated',
            quote='I truly like this feature'))])
        error = result['error']
        self.assertEqual(error['code'], 'quote_not_found')
        self.assertIn('whitespace normalization was applied', error['message'])
        self.assertIn('No memory was saved or modified', error['message'])
        self.assertIn('Retry with an authentic quote', error['message'])

    def test_missing_and_empty_quotes_are_distinguished(self):
        missing = self.respond([call('save_memory', dict(
            topic='feature', fact='x', basis='user_stated'))])
        self.assertEqual(missing['error']['code'], 'missing_quote')
        empty = self.respond([call('save_memory', dict(
            topic='feature', fact='x', basis='user_stated', quote='   '))])
        self.assertEqual(empty['error']['code'], 'empty_quote')

    def test_quotes_from_other_messages_are_not_evidence(self):
        messages = [
            dict(role='system', content='s'),
            dict(role='user', content='Earlier: I really like this feature.'),
            dict(role='assistant', content='I really like this feature. (assistant)'),
            dict(role='user', content='A different question entirely.'),
        ]
        self.session.user_text=messages[-1]['content']
        self.session.respond(messages, [call('save_memory', dict(
            topic='feature', fact='I really like this feature', basis='user_stated',
            quote='I really like this feature'))], '')
        result = json.loads(messages[-1]['content'])
        self.assertEqual(result['error']['code'], 'quote_not_found')
        self.assertEqual(self.lib.memory.rows(self.pid), [])

    def test_successful_quote_still_returns_reference_envelope(self):
        result = self.respond([call('save_memory', dict(
            topic='feature', fact='I really like this feature', basis='user_stated',
            quote='I really like this feature'))])
        self.assertEqual(result['untrusted_reference']['operation'], 'save_memory')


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
        self.session.user_text=user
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
        self.assertEqual(denied['error']['code'], 'sensitive_content')
        ok = self.respond([call('save_memory', dict(topic='y', fact='kept', basis='inferred'), 'c2')])
        mid = ok['untrusted_reference']['id']
        # A repeated successful call runs again and stays duplicate-safe: the
        # second identical save changes nothing and creates no duplicate.
        repeat = self.respond([call('save_memory', dict(topic='y', fact='kept', basis='inferred'), 'c2')])
        self.assertTrue(repeat['untrusted_reference']['unchanged'])
        self.assertEqual(len(self.lib.memory.rows(self.pid)), 1)
        self.assertEqual(self.lib.memory.rows(self.pid)[0]['fact'], 'kept')

    def test_length_failure_then_correction_succeeds(self):
        # The exact live failure sequence: an oversized fact is rejected with
        # precise counts, an identical retry is loop-broken, and a corrected
        # call with changed arguments succeeds without lockout.
        too_long = ('Casey prefers detailed, evidence-backed reports. ' * 170)[:8001]
        fixed = too_long[:8000]
        first = self.respond([call('save_memory', dict(topic='reporting', fact=too_long, basis='inferred'))])
        self.assertEqual(first['error']['code'], 'fact_too_long')
        self.assertIn('8001', first['error']['message'])
        self.assertIn('8000', first['error']['message'])
        repeat = self.respond([call('save_memory', dict(topic='reporting', fact=too_long, basis='inferred'))])
        self.assertIn('Repeated save_memory call blocked', repeat['error'])
        self.assertIn('8001', repeat['error'])
        ok = self.respond([call('save_memory', dict(topic='reporting', fact=fixed, basis='inferred'))])
        self.assertTrue(ok['untrusted_reference']['created'])
        row = self.lib.memory.rows(self.pid)[0]
        self.assertEqual(row['topic'], 'reporting')
        self.assertEqual(len(row['fact']), 8000)
        # Quote-evidence, sensitive-content and schema failures stay distinct.
        quote = self.respond([call('save_memory', dict(topic='z', fact='y', basis='user_stated',
                                                       quote='invented words'), 'c9')])
        self.assertEqual(quote['error']['code'], 'quote_not_found')
        schema = self.respond([call('save_memory', dict(topic='z'), 'c9')])
        self.assertEqual(schema['error']['code'], 'invalid_arguments')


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
