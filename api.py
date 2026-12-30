"""Version 4: the SignalBridge web API with login tokens, roles, limits and a monitoring log.

Run:   python api.py
Needs a token for everything except /health and the page itself (see manage_users.py).

  GET  /health                         is the service alive?             (no token needed)
  GET  /                               the web page (page.html)          (no token needed)
  GET  /me                             your own name and role            (any user)
  GET  /metrics                        counts of requests and statuses   (any user)
  GET  /incidents                      list the incidents                (any user)
  GET  /incidents/INC-201              one incident with evidence        (any user)
  GET  /incidents/INC-201/decisions    saved decisions                   (any user)
  POST /incidents/INC-201/decision     save a decision                   (approver only)
  POST /alerts                         take in one new alert             (sender only)

Send the token like this:   Authorization: Bearer <your token>

Status codes used: 200 OK, 201 Created, 400 Bad request, 401 Not logged in,
403 Not allowed, 404 Not found, 405 Method not allowed, 409 Conflict, 413 Too large,
422 Unprocessable, 429 Too many requests, 500 Our fault, 503 Try again soon.

What Version 4 adds
  - Roles: a "viewer" can read; only an "approver" can approve or reject.
  - Tokens are random and only a hash is stored (see store.py).
  - Wrong tokens are counted; too many wrong guesses lock that computer out for a minute.
  - A request limit per user per minute.
  - A timeout, so a slow or stuck connection cannot hold the service hostage.
  - A monitoring log (api_log.jsonl): one line per request with time, route, status,
    milliseconds and user. It never contains tokens, request bodies or raw URLs.
  - Unexpected errors give a short "internal error" message, never the inner details.

What Version 8 adds
  - A web page to read incidents and approve or reject. The page holds no data itself:
    it asks this API with the user's token, so every check above still applies.
"""
import json
import math
import os
import re
import sqlite3
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import signalbridge as sb
import store

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY = 1000                                   # bytes
REQUEST_TIMEOUT = 10                              # seconds a connection may stay silent
RATE_LIMIT = 60                                   # requests per user per minute
MAX_FAILURES = 10                                 # wrong tokens per computer per minute
DEFAULT_LOG = os.path.join(sb.HERE, "api_log.jsonl")
INCIDENT_ID = re.compile(r"^INC-\d{1,6}$")
KEY_FORMAT = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
DECISIONS = ("approve", "reject", "more_info")
SERVICE_FORMAT = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
SIGNAL_FORMAT = re.compile(r"[a-z0-9][a-z0-9 _-]{0,39}")
UNIT_FORMAT = re.compile(r"[A-Za-z0-9%/]{0,12}")
MAX_MESSAGE = 300
MAX_VALUE = 1e12

# Only these three files can ever be sent to a browser, whatever address is asked for.
PAGE_FILES = {"/": ("page.html", "text/html"), "/page.css": ("page.css", "text/css"),
              "/page.js": ("page.js", "text/javascript")}
# These tell the browser: run only our own script, talk only to this server, and never show
# the page inside another site (which could trick someone into clicking Approve).
PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                               "connect-src 'self'; img-src data:; base-uri 'none'; "
                               "form-action 'none'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def clean_alert(body):
    """Check an untrusted alert. Returns (alert, None) if it is fine, or (None, problem)."""
    if set(body) != set(store.ALERT_FIELDS):
        return None, "an alert needs exactly these fields: " + ", ".join(store.ALERT_FIELDS)
    for name in ("service", "signal", "unit", "message"):
        if not isinstance(body[name], str):
            return None, "%s must be text" % name
    alert = {"service": body["service"].strip().lower(), "signal": body["signal"].strip().lower(),
             "value": body["value"], "unit": body["unit"].strip(), "message": body["message"].strip()}
    if not SERVICE_FORMAT.fullmatch(alert["service"]):
        return None, "service must be 1 to 40 letters, numbers or -"
    if not SIGNAL_FORMAT.fullmatch(alert["signal"]):
        return None, "signal must be 1 to 40 letters, numbers, spaces, _ or -"
    if not UNIT_FORMAT.fullmatch(alert["unit"]):
        return None, "unit must be at most 12 letters, numbers, % or /"
    value = alert["value"]                         # True counts as a number in Python, so refuse it
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, "value must be a number"
    if not abs(value) <= MAX_VALUE or not math.isfinite(value):
        return None, "value is out of range"
    # One printable line only, so a message cannot fake extra lines in the summary.
    if not 1 <= len(alert["message"]) <= MAX_MESSAGE or not alert["message"].isprintable():
        return None, "message must be one line of 1 to %d characters" % MAX_MESSAGE
    return alert, None


class RateLimiter:
    """Counts events per key inside a sliding time window."""

    def __init__(self, limit, window=60.0, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self._hits = {}
        self._lock = threading.Lock()

    def _recent(self, key, now):
        return [t for t in self._hits.get(key, []) if now - t < self.window]

    def has_room(self, key):
        """(True, 0) if one more event is allowed, else (False, seconds_to_wait). Counts nothing."""
        now = self.clock()
        with self._lock:
            hits = self._recent(key, now)
            self._hits[key] = hits
            if len(hits) < self.limit:
                return True, 0
            return False, max(1, int(self.window - (now - hits[0])) + 1)

    def hit(self, key):
        now = self.clock()
        with self._lock:
            hits = self._recent(key, now)
            hits.append(now)
            self._hits[key] = hits

    def allow(self, key):
        """Count one event if there is room. Returns (allowed, seconds_to_wait)."""
        ok, wait = self.has_room(key)
        if ok:
            self.hit(key)
        return ok, wait


def incident_details(conn, incident):
    """Add the evidence (runbook, similar past incident, template summary) to an incident."""
    group = incident["alerts"]
    words = sb.words_from(group)
    runbook = sb.find_runbook(store.all_runbooks(conn), group)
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
    server_version = "SignalBridgeAPI/4"
    timeout = REQUEST_TIMEOUT          # a connection that stays silent this long is closed

    # ----- bookkeeping -----

    def parse_request(self):
        self._t0 = time.monotonic()
        self._user = None
        self._error_type = None
        return super().parse_request()

    def _path_parts(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        return [p for p in path.split("/") if p]

    def _page_address(self):
        return "/" + "/".join(self._path_parts())

    def _route_label(self):
        """A safe name for the address. We never log the raw address: an attacker could fill it with junk."""
        p = self._path_parts()
        if self._page_address() in PAGE_FILES:
            return self._page_address()
        if p == ["me"]:
            return "/me"
        if p == ["health"]:
            return "/health"
        if p == ["metrics"]:
            return "/metrics"
        if p == ["incidents"]:
            return "/incidents"
        if p == ["alerts"]:
            return "/alerts"
        if len(p) == 2 and p[0] == "incidents":
            return "/incidents/{id}"
        if len(p) == 3 and p[0] == "incidents" and p[2] in ("decisions", "decision"):
            return "/incidents/{id}/" + p[2]
        return "(other)"

    def _log(self, code):
        ms = round((time.monotonic() - self._t0) * 1000, 1)
        record = {"time": datetime.now().isoformat(timespec="seconds"), "method": self.command,
                  "route": self._route_label(), "status": code, "ms": ms,
                  "user": self._user["name"] if self._user else "-"}
        if self._error_type:
            record["error"] = self._error_type
        self.server.note_request(record)

    # ----- sending -----

    def _send(self, code, body, extra_headers=None):
        data = json.dumps(body, indent=2).encode("utf-8")
        self._send_bytes(code, data, "application/json", extra_headers)

    def _send_bytes(self, code, data, content_type, extra_headers=None):
        self._log(code)
        self.send_response(code)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _error(self, code, message, extra_headers=None):
        self._send(code, {"error": message}, extra_headers)

    # ----- who is asking? -----

    def _authenticate(self, conn):
        """Return the user, or send 429/401 and return None."""
        ip = self.client_address[0]
        room, wait = self.server.failure_limiter.has_room(ip)
        if not room:
            self._error(429, "too many wrong tokens from this computer; wait and try again",
                        {"Retry-After": str(wait)})
            return None
        header = self.headers.get("Authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        user = store.find_user(conn, token)
        if user is None:
            self.server.failure_limiter.hit(ip)
            self._error(401, "a valid token is required", {"WWW-Authenticate": "Bearer"})
            return None
        self._user = user
        allowed, wait = self.server.user_limiter.allow(user["name"])
        if not allowed:
            self._error(429, "too many requests; wait and try again", {"Retry-After": str(wait)})
            return None
        return user

    # ----- handlers for each method -----

    def do_GET(self):
        self._guarded(self._get)

    def do_POST(self):
        self._guarded(self._post)

    def _not_allowed(self):
        self._guarded(lambda: self._error(405, "method not allowed", {"Allow": "GET, POST"}))

    do_PUT = do_DELETE = do_PATCH = _not_allowed

    def _guarded(self, action):
        """Turn any unexpected failure into a short, safe message."""
        try:
            action()
        except sqlite3.OperationalError as e:
            self._error_type = type(e).__name__
            self._error(503, "the database is busy, please try again", {"Retry-After": "2"})
        except Exception as e:                         # noqa: BLE001 (we want to catch everything here)
            self._error_type = type(e).__name__
            self._error(500, "internal error")

    def _get(self):
        parts = self._path_parts()
        if parts == ["health"]:
            return self._send(200, {"status": "ok"})
        if self._page_address() in PAGE_FILES:
            return self._send_page(*PAGE_FILES[self._page_address()])
        conn = store.connect(self.server.db_path)
        try:
            user = self._authenticate(conn)
            if user is None:
                return
            if parts == ["me"]:
                return self._send(200, user)
            if parts == ["metrics"]:
                return self._send(200, self.server.metrics())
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

    def _send_page(self, name, content_type):
        with open(os.path.join(sb.HERE, name), "rb") as f:
            self._send_bytes(200, f.read(), content_type, PAGE_HEADERS)

    def _read_json(self):
        """Return the body as a dictionary, or send 400/413 and return None."""
        length_text = self.headers.get("Content-Length", "")
        if not length_text.isdigit():
            self._error(400, "Content-Length is required")
            return None
        length = int(length_text)
        if length > MAX_BODY:
            self.rfile.read(min(length, 65536))   # read and discard, so the reply arrives cleanly
            self._error(413, "request body is too large (limit %d bytes)" % MAX_BODY,
                        {"Connection": "close"})
            return None
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, RecursionError):
            self._error(400, "body must be valid JSON")
            return None
        if not isinstance(body, dict):
            self._error(400, "body must be a JSON object, like {\"name\": \"value\"}")
            return None
        return body

    def _post(self):
        parts = self._path_parts()
        conn = store.connect(self.server.db_path)
        try:
            user = self._authenticate(conn)
            if user is None:
                return
            is_alert = parts == ["alerts"]
            if is_alert and user["role"] != "sender":
                return self._error(403, "your role (%s) may not send alerts" % user["role"])
            if not is_alert and user["role"] != "approver":
                return self._error(403, "your role (%s) may not approve or reject" % user["role"])
            if not is_alert:
                if not (len(parts) == 3 and parts[0] == "incidents" and parts[2] == "decision"):
                    return self._error(404, "no such address")
                if not INCIDENT_ID.match(parts[1]):
                    return self._error(404, "no such incident")

            key = self.headers.get("Idempotency-Key", "")
            if not KEY_FORMAT.match(key):
                return self._error(400, "Idempotency-Key header is required: 8 to 64 letters, numbers, - or _")
            body = self._read_json()
            if body is None:
                return
            if is_alert:
                return self._post_alert(conn, body, key, user)
            return self._post_decision(conn, parts[1], body, key, user)
        finally:
            conn.close()

    def _post_alert(self, conn, body, key, user):
        alert, problem = clean_alert(body)
        if problem:
            return self._error(400, problem)
        outcome, data = store.add_alert(conn, alert, key, user["name"])
        if outcome == "key_reused":
            return self._error(422, "this Idempotency-Key was already used for a different alert")
        priority, reason = sb.get_priority(alert)
        reply = dict(data, priority=priority, reason=reason)
        if outcome == "replay":
            return self._send(200, {"alert": reply}, {"Idempotent-Replay": "true"})
        return self._send(201, {"alert": reply, "outcome": outcome})

    def _post_decision(self, conn, incident_id, body, key, user):
        if body.get("decision") not in DECISIONS:
            return self._error(400, "body must be JSON like {\"decision\": \"approve\"}; "
                                    "allowed: approve, reject, more_info")
        outcome, data = store.record_decision(conn, incident_id, body["decision"], key, user["name"])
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


class Server(ThreadingHTTPServer):
    """One thread per connection, so one slow visitor cannot block everyone else."""
    daemon_threads = True

    def note_request(self, record):
        with self._lock:
            self._total += 1
            self._by_status[str(record["status"])] = self._by_status.get(str(record["status"]), 0) + 1
            if self.log_path:
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record) + "\n")

    def metrics(self):
        with self._lock:
            return {"requests": self._total, "by_status": dict(self._by_status),
                    "uptime_seconds": int(time.monotonic() - self._started)}


def make_server(db_path=None, host=HOST, port=PORT, quiet=False, log_path=None,
                timeout=REQUEST_TIMEOUT, rate_limit=RATE_LIMIT, max_failures=MAX_FAILURES):
    """Create the server (and the database, if needed). Call serve_forever() to start it."""
    store.open_db(db_path).close()
    handler = type("TimedHandler", (Handler,), {"timeout": timeout})
    server = Server((host, port), handler)
    server.db_path = db_path
    server.quiet = quiet
    server.log_path = log_path
    server.user_limiter = RateLimiter(rate_limit)
    server.failure_limiter = RateLimiter(max_failures)
    server._lock = threading.Lock()
    server._total = 0
    server._by_status = {}
    server._started = time.monotonic()
    return server


def first_start_users(db_path=None):
    """On the very first start, create one approver and one viewer and show their tokens ONCE."""
    conn = store.open_db(db_path)
    try:
        if store.list_users(conn):
            return None
        return {"demo-approver": store.create_user(conn, "demo-approver", "approver"),
                "demo-viewer": store.create_user(conn, "demo-viewer", "viewer")}
    finally:
        conn.close()


def main():
    try:
        tokens = first_start_users()
        server = make_server(log_path=DEFAULT_LOG)
    except OSError as e:
        print("Could not start the server on port %d: %s" % (PORT, e))
        print("Is another copy still running? Close it (Ctrl + C in its terminal) and try again.")
        return
    print("SignalBridge API v4 is running (practice project, made-up data).")
    if tokens:
        print("\nFIRST START: two demo users were created. Their tokens are shown ONCE.")
        print("Copy them somewhere private now. Never paste them into a file you upload.")
        for name, token in tokens.items():
            print("  %-14s %s" % (name, token))
        print("(Lost a token? Run: python manage_users.py add <name> <viewer|approver|sender>)")
    print("\nWeb page:  http://%s:%d/       (sign in with a token)" % (HOST, PORT))
    print("Every other address except /health needs:  Authorization: Bearer <token>")
    print("Monitoring log: api_log.jsonl.  To stop the server, press Ctrl + C.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()