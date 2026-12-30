"""Tests for the public demo page in the docs folder.

Run:  python -m unittest -v
"""
import os
import re
import unittest

import build_demo


def published(name):
    with open(os.path.join(build_demo.DOCS, name), encoding="utf-8") as f:
        return f.read()


class DemoTests(unittest.TestCase):
    def test_the_demo_matches_the_project_code(self):
        for name, text in build_demo.build().items():
            self.assertEqual(published(name), text, name + " is out of date. Run: python build_demo.py")

    def test_only_the_expected_files_are_public(self):
        self.assertEqual(sorted(os.listdir(build_demo.DOCS)),
                         [".nojekyll", "demo-data.js", "demo.js", "index.html", "page.css", "page.js"])

    def test_the_page_says_what_it_is(self):
        page = published("index.html")
        for words in ("runs only in your browser", "made up", "not running here", build_demo.REPO):
            self.assertIn(words, page)

    def test_the_browser_blocks_every_connection_from_the_demo(self):
        page = published("index.html")
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("connect-src", page)
        self.assertNotIn("unsafe", page)
        self.assertIsNone(re.search(r"\son\w+=", page))

    def test_the_demo_never_asks_for_a_token(self):
        page = published("index.html")
        self.assertIn('id="token" type="hidden"', page)
        for box in ('type="password"', 'type="text"', "textarea"):
            self.assertNotIn(box, page)

    def test_the_demo_script_has_no_way_to_send_or_save(self):
        script = published("demo.js")
        for risky in ("http", "XMLHttpRequest", "WebSocket", "sendBeacon", "localStorage", "sessionStorage",
                      "document.cookie", "innerHTML", "eval("):
            self.assertNotIn(risky, script)


if __name__ == "__main__":
    unittest.main()
