"""Request-path tool integration with a disposable loopback fixture. No model required."""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import client
import toolflow
from library import Library
from workspace import Workspace


class Fixture(BaseHTTPRequestHandler):
    """Round one with tools answers a structured call; later rounds answer normally."""

    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(payload)
        answered = any(m.get("role") == "tool" for m in payload["messages"])
        tool_round = (payload.get("tools") or getattr(self.server, "force_tool", False)) and not answered
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if tool_round:
            call = dict(index=0, id="call_fixture", type="function",
                        function=dict(name="read_file",
                                      arguments=json.dumps(dict(path=str(self.server.fixture)))))
            chunks = [dict(choices=[dict(delta=dict(tool_calls=[call]))]),
                      dict(choices=[dict(delta={}, finish_reason="tool_calls")])]
        else:
            chunks = [dict(choices=[dict(delta=dict(content="Done. "))]),
                      dict(choices=[dict(delta=dict(content="Fixture read."), finish_reason="stop")]),
                      dict(choices=[], usage=dict(prompt_tokens=10, completion_tokens=2))]
        for chunk in chunks:
            try:
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            except OSError:
                return
        try:
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            pass


class ToolFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        cls.server.requests = []
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.endpoint = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.fixture = self.base / "note.md"
        self.fixture.write_text("Fixture content for tools.")
        self.ws = Workspace([dict(path=str(self.base), write=True)])
        self.server.fixture = self.fixture
        self.server.requests.clear()

    def test_calls_assembly(self):
        calls = toolflow.Calls()
        calls.feed(dict(tool_calls=[dict(index=0, id="c1", type="function",
                                         function=dict(name="read", arguments='{"pa'))]), None)
        calls.feed(dict(tool_calls=[dict(index=0, function=dict(name="_file", arguments='th": "/a"}'))]), None)
        calls.feed({}, "tool_calls")
        self.assertEqual(calls.complete(),
                         [dict(id="c1", type="function",
                               function=dict(name="read_file", arguments='{"path": "/a"}'))])

    def test_calls_reject_unconfirmed(self):
        calls = toolflow.Calls()
        calls.feed(dict(tool_calls=[dict(index=0, id="c1",
                                         function=dict(name="read_file", arguments="{}"))]), None)
        with self.assertRaises(ValueError):
            calls.complete()
        other = toolflow.Calls()
        other.feed(dict(tool_calls=[dict(index=0, id="c1", function=dict(name="read_file", arguments="{}"))]), None)
        other.feed(dict(tool_calls=[dict(index=1, id="c1", function=dict(name="read_file", arguments="{}"))]), None)
        with self.assertRaises(ValueError):
            other.complete()

    def test_request_path_tool_round(self):
        session = toolflow.Session(self.ws, threading.Event())
        messages = [dict(role="system", content="s"), dict(role="user", content="Read the fixture.")]
        payload = dict(model="local", messages=messages, tools=self.ws.tools())
        calls = toolflow.Calls()
        answer = ""
        for text, _ in client.stream(self.endpoint, payload, threading.Event(), calls=calls):
            answer += text
        self.assertEqual(answer, "")
        complete = calls.complete()
        self.assertEqual([c["function"]["name"] for c in complete], ["read_file"])
        session.respond(messages, complete, answer)
        calls = toolflow.Calls()
        answer = ""
        for text, _ in client.stream(self.endpoint, payload, threading.Event(), calls=calls):
            answer += text
        self.assertEqual(answer, "Done. Fixture read.")
        self.assertEqual(calls.complete(), [])
        second = self.server.requests[-1]
        self.assertEqual([m["role"] for m in second["messages"]], ["system", "user", "assistant", "tool"])
        self.assertIn("read_file", str(second.get("tools")))
        result = json.loads(second["messages"][-1]["content"])
        self.assertIn("Fixture content for tools.", result["untrusted_reference"]["text"])

    def test_reference_then_real_tool_over_http(self):
        lib=Library(self.base/'disposable')
        self.addCleanup(lib.close)
        pid=lib.project(0,'Test','Policy')
        lib.add_sources(pid,[self.fixture])
        query='What does note.md say?'
        _,_,payload=lib.start(0,pid,query,extra=dict(tools=self.ws.tools()))
        calls=toolflow.Calls()
        list(client.stream(self.endpoint,payload,threading.Event(),calls=calls))
        first=self.server.requests[0]['messages']
        self.assertEqual([m['role'] for m in first],['system','user','user'])
        self.assertEqual(first[-1]['content'],query)
        self.assertEqual(json.loads(first[-2]['content'])['items'][0]['text'],self.fixture.read_text())
        self.assertNotIn('tool_call_id',first[-2])
        session=toolflow.Session(self.ws,threading.Event())
        session.respond(payload['messages'],calls.complete(),'')
        list(client.stream(self.endpoint,payload,threading.Event()))
        second=self.server.requests[1]['messages']
        self.assertEqual(second[:-2],first)
        self.assertEqual(second[-2]['role'],'assistant')
        self.assertEqual(second[-2]['tool_calls'][0]['id'],'call_fixture')
        self.assertEqual(second[-1]['role'],'tool')
        self.assertEqual(second[-1]['tool_call_id'],'call_fixture')

    def test_tool_finish_without_sink_is_error(self):
        self.server.force_tool = True
        try:
            with self.assertRaisesRegex(ValueError, "tool_calls"):
                list(client.stream(self.endpoint, dict(model="local", messages=[]), threading.Event()))
        finally:
            self.server.force_tool = False

    def test_session_executes_blocks_repeats_and_reports_denials(self):
        session = toolflow.Session(self.ws, threading.Event())
        messages = []
        calls = [dict(id="c1", type="function",
                      function=dict(name="read_file", arguments=json.dumps(dict(path=str(self.fixture)))))]
        session.respond(messages, calls, "")
        self.assertEqual(messages[-1]["role"], "tool")
        self.assertIn("Fixture content for tools.", messages[-1]["content"])
        # A repeated call is refused in-band so the turn can still recover.
        session.respond(messages, calls, "")
        self.assertEqual(messages[-1]["role"], "tool")
        self.assertIn("Repeated read_file call blocked", messages[-1]["content"])
        denied = [dict(id="c2", type="function",
                       function=dict(name="write_file",
                                     arguments=json.dumps(dict(path="/etc/forbidden.md", text="x"))))]
        session.respond(messages, denied, "")
        self.assertIn("Denied or failed", messages[-1]["content"])
        self.assertTrue(session.activity[0].startswith("read_file"))
        self.assertIn("repeat blocked", session.activity[1])
        self.assertIn("Denied or failed", session.activity[2])

    def test_budget_is_bounded_and_exhaustion_is_reported(self):
        session = toolflow.Session(self.ws, threading.Event())
        self.assertFalse(session.exhausted())
        self.assertTrue(session.exhausted(toolflow.MAX_CALLS + 1))
        session.rounds = toolflow.MAX_ROUNDS
        self.assertTrue(session.exhausted())
        session.rounds = 0
        session.seen = {("read_file", str(i)) for i in range(toolflow.MAX_CALLS - 1)}
        self.assertFalse(session.exhausted(1))
        self.assertTrue(session.exhausted(2))

    def test_final_note_requires_honest_answer(self):
        self.assertIn("final answer", toolflow.FINAL_NOTE)
        self.assertIn("Never invent", toolflow.FINAL_NOTE)

    def test_search_conversations_tool_is_wired_and_bounded(self):
        hits = [dict(id=1, title="CS2 roster", hits=3)]
        session = toolflow.Session(None, threading.Event(), conversations=lambda q, n: hits)
        messages = []
        calls = [dict(id="c1", type="function",
                      function=dict(name="search_conversations",
                                    arguments=json.dumps(dict(query="cs2 roster"))))]
        session.respond(messages, calls, "")
        self.assertEqual(json.loads(messages[-1]["content"])["untrusted_reference"], hits)
        # Without the library callback the tool is denied, never faked.
        strict = toolflow.Session(None, threading.Event())
        strict.respond(messages, calls, "")
        self.assertIn("Denied or failed", messages[-1]["content"])


class RequestExtra(unittest.TestCase):
    def test_start_carries_context_and_tools(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        lib = Library(temp.name)
        self.addCleanup(lib.close)
        tools = [dict(type="function", function=dict(name="read_file"))]
        extra = dict(startup="Startup · identity.md\nWho Casey is.", policy="Policy text.",
                     refs=[dict(source="personal.md", text="Likes metric.")], tools=tools)
        _, mid, payload = lib.start(0, 0, "Hello", extra=extra)
        system = payload["messages"][0]["content"]
        self.assertIn("Startup · identity.md", system)
        self.assertIn("Policy text.", system)
        self.assertNotIn("Likes metric.", system)
        self.assertIn("Likes metric.", payload["messages"][-2]["content"])
        self.assertEqual(payload["tools"], tools)
        snapshot = json.loads(lib.one("select request from messages where id=?", mid)[0])
        self.assertIn("Startup · identity.md", snapshot["prompt"])
        _, _, plain = lib.start(0, 0, "Second")
        self.assertNotIn("tools", plain)


if __name__ == "__main__":
    unittest.main()
