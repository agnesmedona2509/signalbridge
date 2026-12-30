"""Tests for the web page (Version 8).

Run:  python -m unittest -v
"""
import json
import re
import unittest
import urllib.request
from html.parser import HTMLParser

import api
from test_api import ApiTestCase


class TagReader(HTMLParser):
    """Collects every tag on the page with its settings."""

    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class PageTests(ApiTestCase):
    def fetch(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.status, r.read().decode("utf-8"), r.headers

    def tags(self, name):
        reader = TagReader()
        reader.feed(self.fetch("/")[1])
        return [attrs for tag, attrs in reader.tags if tag == name]

    def test_the_three_page_files_open_without_a_token(self):
        for path, kind in (("/", "text/html"), ("/page.css", "text/css"), ("/page.js", "text/javascript")):
            status, text, headers = self.fetch(path)
            self.assertEqual(status, 200, path)
            self.assertIn(kind, headers["Content-Type"])
            self.assertTrue(text)

    def test_no_other_file_can_be_opened(self):
        for path in ("/api.py", "/signalbridge.db", "/page.html", "/../api.py", "/%2e%2e/api.py", "/page.js/../api.py"):
            self.assertEqual(self.call("GET", path, token=None)[0], 401, path)
            self.assertEqual(self.call("GET", path)[0], 404, path)

    def test_the_browser_is_told_to_run_only_our_own_script(self):
        policy = self.fetch("/")[2]["Content-Security-Policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertIn("script-src 'self'", policy)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertNotIn("unsafe", policy)

    def test_the_page_has_no_inline_script_and_no_outside_links(self):
        html = self.fetch("/")[1]
        self.assertEqual(self.tags("script"), [{"src": "/page.js", "defer": None}])
        self.assertNotIn("http", html)
        self.assertIsNone(re.search(r"\son\w+=", html))

    def test_the_script_never_turns_text_into_html_or_saves_the_token(self):
        script = self.fetch("/page.js")[1]
        for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
                      "localStorage", "sessionStorage", "document.cookie", "console."):
            self.assertNotIn(risky, script)

    def test_the_token_box_cannot_put_the_token_in_the_address(self):
        box = self.tags("input")[0]
        self.assertEqual(box["type"], "password")
        self.assertNotIn("name", box)

    def test_opening_the_page_many_times_does_not_lock_anyone_out(self):
        for _ in range(api.MAX_FAILURES + 1):
            self.fetch("/")
        self.assertEqual(self.call("GET", "/incidents")[0], 200)

    def test_page_visits_are_logged_by_address_only(self):
        self.fetch("/?token=oops")
        with open(self.log_path, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(json.loads(text)["route"], "/")
        self.assertNotIn("oops", text)


class MeTests(ApiTestCase):
    def test_me_needs_a_token(self):
        self.assertEqual(self.call("GET", "/me", token=None)[0], 401)

    def test_me_gives_the_name_and_role_only(self):
        self.assertEqual(self.call("GET", "/me")[1], {"name": "test-approver", "role": "approver"})
        self.assertEqual(self.call("GET", "/me", token="viewer")[1], {"name": "test-viewer", "role": "viewer"})


if __name__ == "__main__":
    unittest.main()
