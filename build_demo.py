"""Builds the public demo page in the docs folder.

Run:  python build_demo.py

The demo has no server. This program asks the real SignalBridge code for the made-up
incidents once and saves the answers in docs/demo-data.js. In the demo, docs/demo.js gives
those answers to the page, in the visitor's own browser. page.css and page.js are exact copies.
"""
import json
import os
import re

import api
import signalbridge as sb
import store

DOCS = os.path.join(sb.HERE, "docs")
REPO = "https://github.com/agnesmedona2509/signalbridge"
ABOUT = ("This demo runs only in your browser. The incidents are made up, and the priorities, evidence "
         "and summaries were worked out earlier by the project's own code. Your clicks are not sent or "
         "saved anywhere: reload the page to start again. The real API, database, login and server "
         "checks are not running here. You can read them, and their tests, in ")
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src data:; "
          "base-uri 'none'; form-action 'none'")


def tag(name, text=None, /, **settings):
    """One HTML tag. A setting called http_equiv is written as http-equiv."""
    start = "<" + name + "".join(' %s="%s"' % (k.replace("_", "-"), v) for k, v in settings.items()) + ">"
    return start if text is None else start + text + "</" + name + ">"


def swap(text, old, new):
    """Replace old with new, and stop if page.html no longer contains it exactly once."""
    if text.count(old) != 1:
        raise ValueError("page.html has changed: expected exactly one " + old)
    return text.replace(old, new)


def build_page(html):
    html = swap(html, tag("title", "SignalBridge"), "\n".join([
        tag("title", "SignalBridge demo"),
        tag("meta", name="description", content="A browser-only demo of SignalBridge, a practice project. "
                                                "All data is made up."),
        tag("meta", http_equiv="Content-Security-Policy", content=POLICY)]))
    html = swap(html, '"/page.css"', '"page.css"')
    # Load the made-up data and the stand-in for the server before the real page script.
    middle = html.index('"/page.js"')
    start = html.rindex("<", 0, middle)
    end = html.index(">", html.index("</", middle)) + 1
    line = html[start:end]
    scripts = [line.replace("/page.js", name) for name in ("demo-data.js", "demo.js", "page.js")]
    html = html[:start] + "\n".join(scripts) + html[end:]
    html = swap(html, "</header>", tag("section", "\n" + tag("h2", "About this demo") + "\n"
                + tag("p", ABOUT + tag("a", "the code on GitHub", href=REPO) + ".") + "\n") + "\n</header>")
    # The demo asks for a role, not a token, so nobody types a real secret into it.
    html = re.sub(r"<!--.*?-->\s*", "", html, flags=re.S)
    form = "\n".join([
        tag("h2", "Choose a role to try"),
        tag("p", "No account or token is needed."),
        tag("input", id="token", type="hidden"),
        tag("div", tag("button", "Try as an approver", type="submit", value="approver")
            + tag("button", "Try as a viewer (read only)", type="submit", value="viewer"), **{"class": "actions"})])
    html, count = re.subn(r'(id="sign-in">).*?(</form>)',
                          lambda m: m.group(1) + "\n" + form + "\n" + m.group(2), html, flags=re.S)
    if count != 1:
        raise ValueError("page.html has changed: the sign-in form was not found")
    return "\n".join(row.strip() for row in html.splitlines() if row.strip()) + "\n"


def build_data():
    conn = store.open_db(":memory:")          # a fresh database, so no saved decision can leak out
    try:
        incidents = [api.incident_details(conn, store.get_incident(conn, i["id"]))
                     for i in store.list_incidents(conn)]
    finally:
        conn.close()
    return ("// Made by build_demo.py from the made-up JSON files. Do not edit by hand.\n"
            "const DEMO_INCIDENTS = " + json.dumps(incidents, indent=1) + ";\n")


def read(name):
    with open(os.path.join(sb.HERE, name), encoding="utf-8") as f:
        return f.read()


def build():
    """Every built file and its text."""
    return {"index.html": build_page(read("page.html")), "demo-data.js": build_data(),
            "page.css": read("page.css"), "page.js": read("page.js"),
            ".nojekyll": ""}                   # tells GitHub Pages to publish the files as they are


def main():
    os.makedirs(DOCS, exist_ok=True)
    for name, text in build().items():
        with open(os.path.join(DOCS, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print("Demo page built in the docs folder.")


if __name__ == "__main__":
    main()
