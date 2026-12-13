"""Version 3: a small web API for SignalBridge (built into Python; no installs).

Run:   python api.py
Then open  http://127.0.0.1:8765/incidents  in your browser.

What an API is: a menu of addresses (URLs). A program asks an address for data
(GET) or sends something to save (POST), and gets JSON back plus a status code.

  GET  /health                         is the service alive?
  GET  /incidents                      list the incidents
  GET  /incidents/INC-201              one incident with alerts, runbook and a summary
  GET  /incidents/INC-201/decisions    the saved decisions for that incident
  POST /incidents/INC-201/decision     save a decision (approve, reject, more_info)

Status codes used: 200 OK, 201 Created, 400 Bad request, 404 Not found,
405 Method not allowed, 409 Conflict, 413 Too large, 422 Unprocessable.

Safe habits shown here
  - Listens only on 127.0.0.1 (this laptop), so nobody else can reach it.
  - Checks every input before using it. Small body limit.
  - SQL values always go through ? placeholders (see store.py).
  - POST needs an Idempotency-Key, so a double click saves only one decision.
  - No AI call is made here, so it never uses your free AI quota.
"""
import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

import signalbridge as sb
import store

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY = 1000                                   # bytes
INCIDENT_ID = re.compile(r"^INC-\d{1,6}$")
KEY_FORMAT = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
DECISIONS = ("approve", "reject", "more_info")


def incident_details(conn, incident):
    """Add the evidence (runbook, similar past incident, template summary) to an incident."""
    group = incident["alerts"]
    words = sb.words_from(group)
    runbook, _s = sb.best_match(store.all_runbooks(conn), words)
    similar, score = sb.best_match(store.all_past_incidents(conn), words)
    details = dict(incident)
    details["alerts"] = []
    for a in group:
        priority, reason = sb.get_priority(a)
        item = dict(a)
        item["priority"] = priority
        item["reason"] = reason
        details["alerts"].append(item)
    details["runbook"] = runbook
    details["similar_past_incident"] = similar if score > 1 else None
    details["summary"] = sb.build_summary(group, runbook)
    return details


class Handler(BaseHTTPRequestHandler):
    server_version = "SignalBridgeAPI/3"

    # ----- small helpers -----

    def _send(self, code, body, extra_headers=None):
        data = json.dumps(body, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _error(self, code, message, extra_headers=None):
        self._send(code, {"error": message}, extra_headers)

    def _path_parts(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        return [p for p in path.split("/") if p]

    # ----- GET -----

    def do_GET(self):
        parts = self._path_parts()
        conn = store.connect(self.server.db_path)
        try:
            if parts == ["health"]:
                return self._send(200, {"status": "ok"})
            if parts == ["incidents"]:
                return self._send(200, {"incidents": store.list_incidents(conn)})
            if len(parts) in (2, 3) and parts[0] == "incidents":
                if not INCIDENT_ID.match(parts[1]):
                    return self._error(404, "no such incident")
                incident = store.get_incident(conn, parts[1])
                if incident is None:
                    return self._error(404, "no such incident")
                if len(parts) == 2:
                    return self._send(200, incident_details(conn, incident))
                if parts[2] == "decisions":
                    return self._send(200, {"decisions": store.decisions_for(conn, parts[1])})
            return self._error(404, "no such address")
        finally:
            conn.close()

    # ----- POST -----

    def do_POST(self):
        parts = self._path_parts()
        if not (len(parts) == 3 and parts[0] == "incidents" and parts[2] == "decision"):
            return self._error(404, "no such address")
        if not INCIDENT_ID.match(parts[1]):
            return self._error(404, "no such incident")

        key = self.headers.get("Idempotency-Key", "")
        if not KEY_FORMAT.match(key):
            return self._error(400, "Idempotency-Key header is required: 8 to 64 letters, numbers, - or _")

        length_text = self.headers.get("Content-Length", "")
        if not length_text.isdigit():
            return self._error(400, "Content-Length is required")
        length = int(length_text)
        if length > MAX_BODY:
            self.rfile.read(min(length, 65536))   # read and discard, so the reply arrives cleanly
            return self._error(413, "request body is too large (limit %d bytes)" % MAX_BODY,
                               {"Connection": "close"})
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "body must be valid JSON")
        if not isinstance(body, dict) or body.get("decision") not in DECISIONS:
            return self._error(400, "body must be JSON like {\"decision\": \"approve\"}; "
                                    "allowed: approve, reject, more_info")

        conn = store.connect(self.server.db_path)
        try:
            outcome, data = store.record_decision(conn, parts[1], body["decision"], key)
        finally:
            conn.close()

        if outcome == "created":
            return self._send(201, {"decision": data})
        if outcome == "replay":
            return self._send(200, {"decision": data}, {"Idempotent-Replay": "true"})
        if outcome == "conflict":
            return self._error(409, "this incident is already %s" % data["incident_status"])
        if outcome == "key_reused":
            return self._error(422, "this Idempotency-Key was already used for a different request")
        return self._error(404, "no such incident")

    def log_message(self, fmt, *args):
        if not getattr(self.server, "quiet", False):
            super().log_message(fmt, *args)

    # ----- everything else -----

    def _not_allowed(self):
        self._error(405, "method not allowed", {"Allow": "GET, POST"})

    do_PUT = do_DELETE = do_PATCH = _not_allowed


def make_server(db_path=None, host=HOST, port=PORT, quiet=False):
    """Create the server (and the database, if needed). Call serve_forever() to start it."""
    store.open_db(db_path).close()
    server = HTTPServer((host, port), Handler)
    server.db_path = db_path
    server.quiet = quiet
    return server


def main():
    try:
        server = make_server()
    except OSError as e:
        print("Could not start the server on port %d: %s" % (PORT, e))
        print("Is another copy still running? Close it (Ctrl + C in its terminal) and try again.")
        return
    print("SignalBridge API is running (practice project, made-up data).")
    print("Open this in your browser:  http://%s:%d/incidents" % (HOST, PORT))
    print("To stop the server, press Ctrl + C in this window.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()