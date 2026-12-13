"""Tests for Version 4: users and roles, tokens, limits, timeouts, the monitoring log.

Run:  python -m unittest -v
"""
import json
import os
import socket
import sqlite3
import tempfile
import threading
import unittest
import urllib.parse
from unittest import mock

import api
import store
from test_api import ApiTestCase


class UserStoreTests(unittest.TestCase):
    def test_an_older_database_is_upgraded_and_keeps_its_data(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        old = store.connect(path)                      # build a Version 3 database by hand
        store.create_schema(old)
        store.seed_if_empty(old)
        old.execute("INSERT INTO decisions (incident_id, decision, idempotency_key, decided_at) "
                    "VALUES ('INC-201', 'approve', 'key-00000001', 'earlier')")
        self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 0)
        old.close()

        conn = store.open_db(path)                     # opening it upgrades it
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], store.SCHEMA_VERSION)
        columns = [r[1] for r in conn.execute("PRAGMA table_info(decisions)")]
        self.assertIn("decided_by", columns)
        old_row = store.decisions_for(conn, "INC-201")[0]
        self.assertEqual(old_row["decision"], "approve")
        self.assertIsNone(old_row["decided_by"])
        conn.close()

    def test_upgrading_twice_is_safe(self):
        conn = store.open_db(":memory:")
        store.migrate(conn)
        store.migrate(conn)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], store.SCHEMA_VERSION)

    def test_the_token_is_never_stored_only_its_hash(self):
        conn = store.open_db(":memory:")
        token = store.create_user(conn, "alice", "approver")
        stored = conn.execute("SELECT token_hash FROM users WHERE name = 'alice'").fetchone()[0]
        self.assertNotEqual(stored, token)
        self.assertEqual(stored, store.hash_token(token))
        everything = json.dumps([list(r) for r in conn.execute("SELECT * FROM users")])
        self.assertNotIn(token, everything)

    def test_tokens_are_long_and_different(self):
        conn = store.open_db(":memory:")
        a = store.create_user(conn, "alice", "viewer")
        b = store.create_user(conn, "bob", "viewer")
        self.assertGreaterEqual(len(a), 30)
        self.assertNotEqual(a, b)

    def test_find_user(self):
        conn = store.open_db(":memory:")
        token = store.create_user(conn, "alice", "approver")
        self.assertEqual(store.find_user(conn, token), {"name": "alice", "role": "approver"})
        self.assertIsNone(store.find_user(conn, token + "x"))
        self.assertIsNone(store.find_user(conn, ""))
        self.assertIsNone(store.find_user(conn, None))

    def test_a_bad_role_is_refused(self):
        conn = store.open_db(":memory:")
        with self.assertRaises(ValueError):
            store.create_user(conn, "alice", "admin")

    def test_the_database_also_refuses_a_bad_role(self):
        conn = store.open_db(":memory:")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO users (name, role, token_hash, created_at) "
                         "VALUES ('x', 'admin', 'h', 'now')")

    def test_a_name_can_only_be_used_once(self):
        conn = store.open_db(":memory:")
        store.create_user(conn, "alice", "viewer")
        with self.assertRaises(sqlite3.IntegrityError):
            store.create_user(conn, "alice", "approver")

    def test_the_decision_records_who_made_it(self):
        conn = store.open_db(":memory:")
        store.record_decision(conn, "INC-201", "approve", "key-00000001", "alice")
        self.assertEqual(store.decisions_for(conn, "INC-201")[0]["decided_by"], "alice")


class RateLimiterTests(unittest.TestCase):
    def test_blocks_after_the_limit_and_recovers_when_the_window_passes(self):
        now = [0.0]
        limiter = api.RateLimiter(2, window=60, clock=lambda: now[0])
        self.assertTrue(limiter.allow("a")[0])
        self.assertTrue(limiter.allow("a")[0])
        allowed, wait = limiter.allow("a")
        self.assertFalse(allowed)
        self.assertGreaterEqual(wait, 1)
        self.assertTrue(limiter.allow("b")[0])          # another key is not affected
        now[0] = 61
        self.assertTrue(limiter.allow("a")[0])

    def test_has_room_counts_nothing(self):
        limiter = api.RateLimiter(1)
        for _ in range(5):
            self.assertTrue(limiter.has_room("a")[0])
        limiter.hit("a")
        self.assertFalse(limiter.has_room("a")[0])


class SecondServerMixin:
    def start_second(self, **options):
        server = self.make_test_server(**options)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server, "http://127.0.0.1:%d" % server.server_address[1]

    def call_on(self, base, *args, **kwargs):
        original, self.base = self.base, base
        try:
            return self.call(*args, **kwargs)
        finally:
            self.base = original


class AuthTests(SecondServerMixin, ApiTestCase):
    def test_health_needs_no_token(self):
        self.assertEqual(self.call("GET", "/health", token=None)[0], 200)

    def test_everything_else_needs_a_token(self):
        for path in ("/incidents", "/incidents/INC-201", "/incidents/INC-201/decisions", "/metrics"):
            status, _, headers = self.call("GET", path, token=None)
            self.assertEqual(status, 401, path)
            self.assertEqual(headers["WWW-Authenticate"], "Bearer")

    def test_a_wrong_token_is_401(self):
        self.assertEqual(self.call("GET", "/incidents", token="not-a-real-token")[0], 401)

    def test_the_wrong_kind_of_login_header_is_401(self):
        status, _, _ = self.call("GET", "/incidents", token=None,
                                 headers={"Authorization": "Basic " + self.approver})
        self.assertEqual(status, 401)

    def test_a_token_in_the_address_is_ignored(self):
        status, _, _ = self.call("GET", "/incidents?token=" + self.approver, token=None)
        self.assertEqual(status, 401)

    def test_a_viewer_can_read(self):
        self.assertEqual(self.call("GET", "/incidents", token="viewer")[0], 200)
        self.assertEqual(self.call("GET", "/incidents/INC-201", token="viewer")[0], 200)

    def test_a_viewer_cannot_approve_and_nothing_is_saved(self):
        status, body, _ = self.decide_as("viewer", "INC-201", "approve", "key-00000001")
        self.assertEqual(status, 403)
        self.assertIn("viewer", body["error"])
        decisions = self.call("GET", "/incidents/INC-201/decisions")[1]["decisions"]
        self.assertEqual(decisions, [])

    def test_no_token_cannot_approve(self):
        self.assertEqual(self.decide_as(None, "INC-201", "approve", "key-00000001")[0], 401)

    def test_an_approver_can_and_the_decision_names_them(self):
        self.assertEqual(self.decide_as("approver", "INC-201", "approve", "key-00000001")[0], 201)
        decisions = self.call("GET", "/incidents/INC-201/decisions", token="viewer")[1]["decisions"]
        self.assertEqual(decisions[0]["decided_by"], "test-approver")

    def test_repeated_wrong_tokens_lock_that_computer_out_even_for_a_right_token(self):
        _, base = self.start_second(max_failures=3)
        for _ in range(3):
            self.assertEqual(self.call_on(base, "GET", "/incidents", token="guess-guess-guess")[0], 401)
        status, _, headers = self.call_on(base, "GET", "/incidents", token="guess-guess-guess")
        self.assertEqual(status, 429)
        self.assertIn("Retry-After", headers)
        self.assertEqual(self.call_on(base, "GET", "/incidents", token="approver")[0], 429)
        self.assertEqual(self.call_on(base, "GET", "/health", token=None)[0], 200)   # health stays open

    def decide_as(self, who, incident, decision, key):
        return self.call("POST", "/incidents/%s/decision" % incident, {"decision": decision}, key, token=who)


class RateLimitTests(SecondServerMixin, ApiTestCase):
    def test_too_many_requests_get_429_with_a_wait_time(self):
        _, base = self.start_second(rate_limit=3)
        for _ in range(3):
            self.assertEqual(self.call_on(base, "GET", "/incidents")[0], 200)
        status, _, headers = self.call_on(base, "GET", "/incidents")
        self.assertEqual(status, 429)
        self.assertGreaterEqual(int(headers["Retry-After"]), 1)

    def test_each_user_has_their_own_allowance(self):
        _, base = self.start_second(rate_limit=2)
        for _ in range(3):
            self.call_on(base, "GET", "/incidents", token="approver")
        self.assertEqual(self.call_on(base, "GET", "/incidents", token="approver")[0], 429)
        self.assertEqual(self.call_on(base, "GET", "/incidents", token="viewer")[0], 200)


class TimeoutTests(SecondServerMixin, ApiTestCase):
    def test_a_silent_connection_is_closed_and_others_still_work(self):
        server, base = self.start_second(timeout=1)
        stuck = socket.create_connection(("127.0.0.1", server.server_address[1]))
        self.addCleanup(stuck.close)
        stuck.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\n")         # never finishes the request
        self.assertEqual(self.call_on(base, "GET", "/health", token=None)[0], 200)   # not blocked
        stuck.settimeout(5)
        self.assertEqual(stuck.recv(100), b"")                         # the server hung up


class MonitoringTests(ApiTestCase):
    def read_log(self):
        with open(self.log_path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_every_request_is_logged_with_the_expected_fields(self):
        self.call("GET", "/incidents", token="viewer")
        self.call("GET", "/incidents", token=None)
        first, second = self.read_log()
        self.assertEqual((first["method"], first["route"], first["status"], first["user"]),
                         ("GET", "/incidents", 200, "test-viewer"))
        self.assertEqual((second["status"], second["user"]), (401, "-"))
        self.assertIn("time", first)
        self.assertIsInstance(first["ms"], float)

    def test_tokens_and_bodies_never_reach_the_log(self):
        self.call("GET", "/incidents", token="viewer")
        self.call("POST", "/incidents/INC-201/decision", {"decision": "approve"}, "secret-key-0001")
        self.call("GET", "/incidents", token="a-wrong-token-value")
        text = open(self.log_path, encoding="utf-8").read()
        for secret in (self.approver, self.viewer, "a-wrong-token-value", "secret-key-0001"):
            self.assertNotIn(secret, text)

    def test_raw_addresses_are_not_logged(self):
        evil = urllib.parse.quote("INC-201'; DROP TABLE incidents;--")
        self.call("GET", "/incidents/" + evil)
        self.call("GET", "/some/odd/path%0d%0ainjected")
        routes = [r["route"] for r in self.read_log()]
        self.assertEqual(routes, ["/incidents/{id}", "(other)"])

    def test_metrics_count_requests_by_status(self):
        self.call("GET", "/incidents")
        self.call("GET", "/incidents", token=None)
        status, body, _ = self.call("GET", "/metrics")
        self.assertEqual(status, 200)
        self.assertEqual(body["by_status"]["200"], 1)
        self.assertEqual(body["by_status"]["401"], 1)
        self.assertGreaterEqual(body["requests"], 2)
        self.assertIn("uptime_seconds", body)


class ReliabilityTests(ApiTestCase):
    def test_an_unexpected_failure_gives_a_safe_500_and_is_logged(self):
        with mock.patch.object(api.store, "record_decision", side_effect=RuntimeError("secret inner detail")):
            status, body, _ = self.call("POST", "/incidents/INC-201/decision",
                                        {"decision": "approve"}, "key-00000001")
        self.assertEqual(status, 500)
        self.assertEqual(body, {"error": "internal error"})
        self.assertNotIn("secret inner detail", json.dumps(body))
        log = open(self.log_path, encoding="utf-8").read()
        self.assertIn("RuntimeError", log)
        self.assertNotIn("secret inner detail", log)

    def test_a_busy_database_gives_503_and_a_retry_hint(self):
        busy = sqlite3.OperationalError("database is locked")
        with mock.patch.object(api.store, "record_decision", side_effect=busy):
            status, _, headers = self.call("POST", "/incidents/INC-201/decision",
                                           {"decision": "approve"}, "key-00000001")
        self.assertEqual(status, 503)
        self.assertEqual(headers["Retry-After"], "2")

    def test_the_service_keeps_working_after_a_failure(self):
        with mock.patch.object(api.store, "record_decision", side_effect=RuntimeError("boom")):
            self.call("POST", "/incidents/INC-201/decision", {"decision": "approve"}, "key-00000001")
        self.assertEqual(self.call("GET", "/health", token=None)[0], 200)
        self.assertEqual(self.call("POST", "/incidents/INC-201/decision",
                                   {"decision": "approve"}, "key-00000001")[0], 201)

    def test_the_first_start_creates_two_demo_users_only_once(self):
        path = os.path.join(tempfile.mkdtemp(), "fresh.db")
        tokens = api.first_start_users(path)
        self.assertEqual(sorted(tokens), ["demo-approver", "demo-viewer"])
        self.assertIsNone(api.first_start_users(path))
        conn = store.open_db(path)
        self.assertEqual(store.find_user(conn, tokens["demo-viewer"])["role"], "viewer")


if __name__ == "__main__":
    unittest.main()