"""Disposable fixture home only. Never touches real memories or workspace grants."""
import json
import tempfile
import unittest
from pathlib import Path

from contextfiles import POLICY, ContextFiles, select_sections


class FakeStore:
    def rows(self, scope):
        return []


class ContextFileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.profile = self.home / "profile"
        self.profile.mkdir()
        self.qwen = self.home / "Projects/QwenProjects"
        (self.qwen / "memory").mkdir(parents=True)
        (self.home / "Projects/Chats").mkdir(parents=True)
        (self.qwen / "identity.md").write_text("# About\n## Identity\nFixture identity.\n")

    def test_select_sections(self):
        text = "# Other\nignored\n## Who Casey is\nCasey lives in Canada.\n## Next\nignored too\n"
        self.assertEqual(select_sections(text), "## Who Casey is\nCasey lives in Canada.")
        with self.assertRaises(ValueError):
            select_sections("# Nothing relevant\nbody\n")

    def test_defaults_and_validation(self):
        ctx = ContextFiles(self.profile, home=self.home)
        self.assertEqual(ctx.error, "")
        self.assertEqual(ctx.data,dict(roots=[],instructions=[]))
        self.assertIsNone(ctx.access(0))
        self.assertEqual(ctx.startup(),"")
        self.assertEqual(ctx.prepare(0,"hello","",FakeStore(),True)["refs"],[])
        archive = dict(roots=[dict(path=str(self.home / "Projects/Chats"), write=True)], instructions=[])
        with self.assertRaises(ValueError):
            ctx.validate(archive)
        duplicate = dict(roots=[], instructions=[dict(path=str(self.qwen / "A.md"), identity=True),
                                                 dict(path=str(self.qwen / "A.md"), identity=False)])
        with self.assertRaises(ValueError):
            ctx.validate(duplicate)
        with self.assertRaises(ValueError):
            ctx.validate(dict(roots=[], instructions=[dict(path=str(self.qwen / "notes.txt.bak"), identity=True)]))
        with self.assertRaises(ValueError):
            ctx.validate(dict(roots=[dict(path=str(self.home), write=False)], instructions=[]))
        ctx.validate(dict(roots=[dict(path='/', write=False)], instructions=[]))
        with self.assertRaises(ValueError):
            ctx.validate(dict(roots=[dict(path='/', write=True)], instructions=[]))

    def test_save_load_startup_and_repair(self):
        identity = self.qwen / "identity.md"
        identity.write_text("# Header\nignored\n## Identity\nI am Casey.\n## Other\nignored\n")
        data = dict(roots=[dict(path=str(self.qwen), write=False)],
                    instructions=[dict(path=str(identity), identity=True)])
        ctx = ContextFiles(self.profile, home=self.home)
        ctx.save(data)
        loaded = ContextFiles(self.profile, home=self.home)
        self.assertEqual(loaded.error, "")
        text = loaded.startup()
        # Injected files count as supplied context: the framing must forbid
        # redundant tool re-reads and unprompted startup reports.
        self.assertTrue(text.startswith("The application supplied"))
        self.assertIn("do not re-read them with tools", text)
        self.assertIn("Startup · identity.md", text)
        self.assertIn("I am Casey.", text)
        self.assertNotIn("ignored", text)
        (self.profile / "workspace.json").write_text("{broken")
        broken = ContextFiles(self.profile, home=self.home)
        self.assertIn("Settings → Advanced → Permissions", broken.error)
        self.assertEqual(broken.data, dict(roots=[], instructions=[]))
        with self.assertRaises(ValueError):
            broken.startup()

    def test_policy_forbids_redundant_startup_reads(self):
        self.assertIn("never re-open them", POLICY)
        self.assertIn("unless asked", POLICY)

    def legacy(self):
        ctx=ContextFiles(self.profile,home=self.home)
        ctx.save(dict(roots=[dict(path=str(self.qwen),write=False),
                             dict(path=str(self.qwen/'memory'),write=True)],instructions=[]))
        return ContextFiles(self.profile,home=self.home)

    def test_access_scopes_and_recall(self):
        notes = self.qwen / "memory"
        (notes / "personal.md").write_text("# Personal\nCasey prefers metric units for recipes.\nUnrelated line.\n")
        ctx = self.legacy()
        access = ctx.access(0)
        self.assertIsNotNone(access)
        self.assertIn("Casey prefers metric units for recipes.", access.read(str(notes / "personal.md")))
        project = ctx.access(7)
        with self.assertRaises(ValueError):
            project.read(str(notes / "personal.md"))
        found = ctx.recall(access, "metric units", [])
        self.assertEqual(found[0]["text"], "Casey prefers metric units for recipes.")
        self.assertEqual(found[0]["source"], "personal.md")
        blocked = ctx.recall(access, "metric units",
                             [dict(topic="units", fact="Casey prefers metric units")])
        self.assertEqual(blocked, [])

    def test_prepare_private_and_disabled(self):
        (self.qwen / "memory" / "personal.md").write_text("# P\nCasey likes tea.\n")
        ctx = self.legacy()
        prepared = ctx.prepare(0, "Tell me about tea", "", store=FakeStore(), enabled=True)
        self.assertEqual(prepared["refs"][0]["text"], "Casey likes tea.")
        self.assertIsNotNone(prepared["access"])
        private = ctx.prepare(0, "do not remember this", "", store=FakeStore(), enabled=True)
        self.assertTrue(private["private"])
        self.assertEqual(private["refs"], [])
        self.assertFalse(private["access"].roots[self.qwen / "memory"])
        off = ctx.prepare(0, "hello", "", store=FakeStore(), enabled=False)
        self.assertTrue(off["private"])
        ctx.save(dict(roots=[dict(path=str(self.qwen), write=False)],
                      instructions=[dict(path=str(self.qwen / "gone.md"), identity=False)]))
        with self.assertRaises(ValueError):
            ctx.prepare(0, "hello", "", store=FakeStore(), enabled=True)

    def test_global_memory_reads_and_safeguards(self):
        # Regression: an ordinary global chat must read legacy memory files
        # through the real tool path (prepare → access → execute), while every
        # existing safeguard stays in force. Fixture home only.
        notes = self.qwen / "memory"
        (notes / "counterstrike2.md").write_text("# CS2\nFixture roster discussion.\n")
        ctx = self.legacy()
        access = ctx.prepare(0, "resume the counterstrike roster chat", "", store=FakeStore(), enabled=True)["access"]
        result = access.execute("read_file", dict(path=str(notes / "counterstrike2.md"), offset=0))
        self.assertIn("Fixture roster discussion.", result["text"])
        # Legacy memory maintenance writes stay allowed in global chats…
        access.execute("write_file", dict(path=str(notes / "note.md"), text="Fixture"))
        # …but read-only roots reject writes.
        with self.assertRaises(ValueError):
            access.execute("write_file", dict(path=str(self.qwen / "x.md"), text="No"))
        # Project chats keep denying the memory subtree.
        project = ctx.prepare(1, "resume the roster chat", "", store=FakeStore(), enabled=True)["access"]
        with self.assertRaises(ValueError):
            project.execute("read_file", dict(path=str(notes / "counterstrike2.md"), offset=0))
        # Traversal and the profile area stay unreachable.
        with self.assertRaises(ValueError):
            access.execute("read_file", dict(path=str(self.qwen / ".." / "escape.md"), offset=0))
        with self.assertRaises(ValueError):
            access.execute("read_file", dict(path=str(self.profile / "library.sqlite3"), offset=0))


if __name__ == "__main__":
    unittest.main()
