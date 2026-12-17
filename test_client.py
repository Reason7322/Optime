"""Loopback fixture only. No model or external server required."""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import client


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != "/v1/models":
            self.send_error(404)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data":[{"id":"local"},{"id":"local"}]}')

    def do_POST(self):
        self.server.body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.path = self.path
        variant = self.server.body["model"]
        if variant == "stall":
            self.server.waiting.set()
            self.server.release.wait(5)
            return
        self.send_response(400 if variant == "bad" else 200)
        self.end_headers()
        if variant == "bad":
            self.wfile.write(b'{"error":{"message":"context too large"}}')
            return
        if variant == "empty":
            self.wfile.write(b"data: [DONE]\n\n")
            return
        if variant == "error":
            self.wfile.write(b'data: {"error":"out of memory"}\n\n')
            return
        self.wfile.write(b": keepalive\r\n\r\n")
        for delta in [{"role": "assistant"}, {"reasoning_content": "a"}, {"reasoning": "b"},
                      {"thinking": "c"}, {"content": "Hi<th"}, {"content": "ink>d</thi"},
                      {"content": "nk> 🌙<"}]:
            line = json.dumps({"choices": [{"delta": delta}]}, ensure_ascii=False)
            self.wfile.write(f"data: {line}\r\n\r\n".encode())
        if variant == "cut":
            return
        if variant == "limit":
            self.wfile.write(b'data: {"choices":[{"finish_reason":"length"}]}\n\n')
            return
        self.wfile.write(b'data: {"choices":[],"usage":{}}\n\ndata: [DONE]\n\n')


class ClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        cls.server.waiting = threading.Event()
        cls.server.release = threading.Event()
        cls.endpoint = f"http://localhost:{cls.server.server_port}/v1/"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.release.set()
        cls.server.shutdown()
        cls.server.server_close()

    def test_validate(self):
        client.validate("http://[::1]:8080/v1")
        for host in ["localhost@evil", "127.1", "127.0.0.1:0", "127.0.0.1:99999",
                     "example.org", "192.168.1.1", "localhost#x", "localhost?x", "[::]"]:
            with self.assertRaises(ValueError):
                client.validate("http://" + host + "/v1")

    def test_discovery_stream(self):
        self.assertEqual(client.models(self.endpoint), ["local"])
        payload = {"model": "local", "messages": [{"role": "system", "content": "only this"}]}
        result = list(client.stream(self.endpoint, payload, threading.Event()))
        self.assertEqual("".join(x for x, y in result), "Hi 🌙<")
        self.assertEqual("".join(y for x, y in result), "abcd")
        self.assertEqual(self.server.body, dict(payload, stream=True))
        self.assertEqual(self.server.path, "/v1/chat/completions")

    def test_failure(self):
        for variant, message in [("bad", "400.*context too large"), ("cut", "incomplete"),
                                 ("error", "out of memory"), ("limit", "length"), ("empty", "no answer")]:
            with self.assertRaisesRegex(ValueError, message):
                list(client.stream(self.endpoint, {"model": variant}, threading.Event()))

    def test_stop_before_headers(self):
        stop = threading.Event()

        def cancel():
            self.server.waiting.wait(2)
            stop.set()

        threading.Thread(target=cancel, daemon=True).start()
        start = time.monotonic()
        self.assertEqual(list(client.stream(self.endpoint, {"model": "stall"}, stop)), [])
        self.assertLess(time.monotonic() - start, 2)
        self.assertTrue(self.server.waiting.is_set())
        self.server.release.set()


if __name__ == "__main__":
    unittest.main()
