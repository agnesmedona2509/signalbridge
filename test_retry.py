"""Tests for the retry rule in ai_client. A pretend AI service fails on purpose.

Run:  python -m unittest -v
"""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import ai_client


class Flaky(BaseHTTPRequestHandler):
    """Fails a set number of times with a chosen error, then answers OK."""
    failures_left = 0
    error_code = 503
    hits = 0

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)
        Flaky.hits += 1
        if Flaky.failures_left > 0:
            Flaky.failures_left -= 1
            self.send_response(Flaky.error_code)
            self.end_headers()
            return
        payload = {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class RetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Flaky)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.env = {"GEMINI_API_KEY": "SECRET-KEY-123", "GEMINI_MODEL": "test-model",
                   "GEMINI_BASE_URL": "http://127.0.0.1:%d/v1beta" % cls.server.server_port}

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        Flaky.hits = 0
        Flaky.failures_left = 0
        Flaky.error_code = 503
        self.waits = []

    def call(self):
        with mock.patch.dict(os.environ, self.env):
            with mock.patch.object(ai_client, "_sleep", self.waits.append):
                return ai_client.call_model("sys", "hi")

    def test_recovers_after_two_temporary_errors(self):
        Flaky.failures_left = 2
        self.assertEqual(self.call(), "OK")
        self.assertEqual(Flaky.hits, 3)
        self.assertEqual(self.waits, [5, 10])

    def test_gives_up_after_three_tries(self):
        Flaky.failures_left = 99
        with self.assertRaises(ai_client.AIError) as ctx:
            self.call()
        self.assertEqual(Flaky.hits, 3)
        self.assertIn("503", str(ctx.exception))
        self.assertIn("3 times", str(ctx.exception))

    def test_quota_error_429_is_not_retried(self):
        Flaky.failures_left = 99
        Flaky.error_code = 429
        with self.assertRaises(ai_client.AIError):
            self.call()
        self.assertEqual(Flaky.hits, 1)
        self.assertEqual(self.waits, [])

    def test_bad_request_400_is_not_retried(self):
        Flaky.failures_left = 99
        Flaky.error_code = 400
        with self.assertRaises(ai_client.AIError):
            self.call()
        self.assertEqual(Flaky.hits, 1)


if __name__ == "__main__":
    unittest.main()