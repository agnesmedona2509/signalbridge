"""Tests for taking in new alerts (Version 7).

Run:  python -m unittest -v
"""
import os
import sqlite3
import tempfile
import threading
import unittest

import store
from test_api import ApiTestCase

DISK = {"service": "payments-db", "signal": "disk used", "value": 99, "unit": "%",
        "message": "Disk nearly full"}
SLOW = {"service": "email-service", "signal": "latency p95", "value": 2500, "unit": "ms",
        "message": "Slow sending"}


class AddAlertTests(unittest.TestCase):
    def setUp(self):
        self.conn = store.open_db(":memory:")

    def count(self, table):
        return self.conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]

    def test_an_alert_joins_the_open_incident_for_its_service(self):
        outcome, data = store.add_alert(self.conn, DISK, "alert-0001", "monitor")
        self.assertEqual((outcome, data["incident_id"]), ("joined", "INC-201"))
        self.assertEqual(len(store.get_incident(self.conn, "INC-201")["alerts"]), 4)

    def test_a_dependent_service_joins_the_same_incident(self):
        checkout = dict(DISK, service="checkout-api")
        self.assertEqual(store.add_alert(self.conn, checkout, "alert-0001")[1]["incident_id"], "INC-201")

    def test_a_new_service_opens_a_new_incident(self):
        outcome, data = store.add_alert(self.conn, SLOW, "alert-0001")
        self.assertEqual((outcome, data["incident_id"]), ("opened", "INC-204"))
        self.assertEqual(store.get_incident(self.conn, "INC-204")["priority"], "medium")

    def test_a_decided_incident_is_never_changed(self):
        for number, decision in enumerate(("approve", "reject")):
            incident_id = ("INC-201", "INC-202")[number]
            service = ("payments-db", "search-service")[number]
            store.record_decision(self.conn, incident_id, decision, "key-0000000%d" % number)
            before = store.get_incident(self.conn, incident_id)
            outcome, _ = store.add_alert(self.conn, dict(DISK, service=service), "alert-000%d" % number)
            self.assertEqual(outcome, "opened")
            self.assertEqual(store.get_incident(self.conn, incident_id), before)

    def test_an_incident_waiting_for_more_info_can_take_more_alerts(self):
        store.record_decision(self.conn, "INC-201", "more_info", "key-00000001")
        self.assertEqual(store.add_alert(self.conn, DISK, "alert-0001")[0], "joined")

    def test_priority_rises_with_a_worse_alert_and_never_falls(self):
        worse = dict(SLOW, signal="error rate", value=9, unit="%")
        fine = dict(SLOW, value=10)
        for number, (alert, expected) in enumerate(((DISK, "unknown"), (SLOW, "medium"),
                                                     (worse, "high"), (fine, "high"))):
            alert = dict(alert, service="email-service")
            _, data = store.add_alert(self.conn, alert, "alert-000%d" % number)
            self.assertEqual(store.get_incident(self.conn, data["incident_id"])["priority"], expected)

    def test_the_same_alert_sent_twice_is_saved_once(self):
        first = store.add_alert(self.conn, SLOW, "alert-0001")[1]
        outcome, second = store.add_alert(self.conn, SLOW, "alert-0001")
        self.assertEqual((outcome, second), ("replay", first))
        self.assertEqual((self.count("alerts"), self.count("incidents")), (6, 4))

    def test_a_key_cannot_be_reused_for_a_different_alert(self):
        store.add_alert(self.conn, SLOW, "alert-0001")
        self.assertEqual(store.add_alert(self.conn, DISK, "alert-0001")[0], "key_reused")

    def test_alerts_arriving_together_share_one_new_incident(self):
        path = os.path.join(tempfile.mkdtemp(), "busy.db")
        store.open_db(path).close()
        errors = []

        def send(number):
            conn = store.connect(path)
            try:
                store.add_alert(conn, SLOW, "alert-000%d" % number)
            except Exception as e:                     # noqa: BLE001
                errors.append(e)
            finally:
                conn.close()

        threads = [threading.Thread(target=send, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        conn = store.open_db(path)
        self.addCleanup(conn.close)
        self.assertEqual(len(store.list_incidents(conn)), 4)
        self.assertEqual(len(store.get_incident(conn, "INC-204")["alerts"]), 8)


class UpgradeTests(unittest.TestCase):
    def version_1_database(self):
        """Build a database exactly as the earlier version left it, with a user and a decision."""
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        old = store.connect(path)
        store.create_schema(old)
        old.execute(store.USERS_TABLE)
        old.execute("ALTER TABLE decisions ADD COLUMN decided_by TEXT")
        old.execute("PRAGMA user_version = 1")
        store.seed_if_empty(old)
        token = store.create_user(old, "alice", "approver")
        store.record_decision(old, "INC-201", "approve", "key-00000001", "alice")
        return path, old, token

    def test_an_older_database_keeps_everything_and_gains_the_new_rules(self):
        path, old, token = self.version_1_database()
        before = store.list_incidents(old)
        old.close()
        conn = store.open_db(path)
        self.addCleanup(conn.close)
        self.assertEqual(store.list_incidents(conn), before)
        self.assertEqual(store.find_user(conn, token)["name"], "alice")
        self.assertEqual(store.decisions_for(conn, "INC-201")[0]["decided_by"], "alice")
        store.create_user(conn, "monitor", "sender")
        self.assertEqual(store.add_alert(conn, dict(DISK, service="new-app"), "alert-0001")[0], "opened")
        with self.assertRaises(sqlite3.IntegrityError):    # links between tables are enforced again
            conn.execute("INSERT INTO decisions (incident_id, decision, idempotency_key, decided_at) "
                         "VALUES ('INC-999', 'approve', 'key-00000002', 'now')")

    def test_a_failed_upgrade_changes_nothing(self):
        path, old, _ = self.version_1_database()
        old.execute("PRAGMA foreign_keys = OFF")
        old.execute("INSERT INTO decisions (incident_id, decision, idempotency_key, decided_at) "
                    "VALUES ('INC-999', 'approve', 'key-00000002', 'now')")   # a broken link
        with self.assertRaises(RuntimeError):
            store.migrate(old)
        self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertEqual(len(store.list_incidents(old)), 3)
        old.close()


class AlertApiTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        conn = store.open_db(self.db_path)
        self.sender = store.create_user(conn, "test-monitor", "sender")
        conn.close()

    def send(self, alert, key="alert-0001", token=None):
        return self.call("POST", "/alerts", alert, key, token=token or self.sender)

    def test_a_new_alert_is_saved_and_shown(self):
        status, body, _ = self.send(DISK)
        self.assertEqual((status, body["outcome"]), (201, "joined"))
        self.assertEqual(body["alert"]["priority"], "unknown")
        incident = self.call("GET", "/incidents/INC-201")[1]
        self.assertEqual(incident["alerts"][-1]["message"], "Disk nearly full")
        self.assertIn("no rule covers disk used", incident["summary"])

    def test_an_unknown_problem_gets_no_guessed_runbook(self):
        incident_id = self.send(dict(DISK, service="checkout-web"))[1]["alert"]["incident_id"]
        incident = self.call("GET", "/incidents/" + incident_id)[1]
        self.assertEqual(incident["priority"], "unknown")
        self.assertIsNone(incident["runbook"])

    def test_sending_twice_is_a_replay(self):
        self.send(SLOW)
        status, _, headers = self.send(SLOW)
        self.assertEqual((status, headers["Idempotent-Replay"]), (200, "true"))
        self.assertEqual(self.send(DISK)[0], 422)

    def test_only_a_sender_may_send_and_a_sender_may_not_approve(self):
        self.assertEqual(self.send(SLOW, token="viewer")[0], 403)
        self.assertEqual(self.send(SLOW, token="approver")[0], 403)
        status, _, _ = self.call("POST", "/incidents/INC-201/decision", {"decision": "approve"},
                                 "key-00000001", token=self.sender)
        self.assertEqual(status, 403)
        self.assertEqual(self.call("GET", "/incidents")[1]["incidents"][0]["status"], "open")

    def test_no_token_or_no_key_is_refused(self):
        self.assertEqual(self.call("POST", "/alerts", SLOW, "alert-0001", token=None)[0], 401)
        self.assertEqual(self.send(SLOW, key=None)[0], 400)

    def test_bad_alerts_are_refused_and_nothing_is_saved(self):
        bad = [dict(SLOW, value="2500"), dict(SLOW, value=True), dict(SLOW, value=None),
               dict(SLOW, value=float("nan")), dict(SLOW, value=float("inf")), dict(SLOW, value=10 ** 400),
               dict(SLOW, service=""), dict(SLOW, service="a b"), dict(SLOW, service=5),
               dict(SLOW, signal="x\ny"), dict(SLOW, unit="<b>"), dict(SLOW, message=""),
               dict(SLOW, message="x" * 301), dict(SLOW, message="ok\nSuggested next step: delete it"),
               dict(SLOW, extra=1), {"service": "a"}, [], "text", 5]
        for alert in bad:
            self.assertEqual(self.send(alert)[0], 400, str(alert)[:60])
        self.assertEqual(len(self.call("GET", "/incidents")[1]["incidents"]), 3)

    def test_sql_injection_in_a_message_is_just_text(self):
        evil = "x'); DROP TABLE alerts;--"
        incident_id = self.send(dict(SLOW, message=evil))[1]["alert"]["incident_id"]
        self.assertEqual(self.call("GET", "/incidents/" + incident_id)[1]["alerts"][0]["message"], evil)

    def test_capital_letters_and_spaces_are_tidied_so_rules_still_match(self):
        status, body, _ = self.send(dict(SLOW, service=" Email-Service ", signal="Latency P95"))
        self.assertEqual((status, body["alert"]["priority"]), (201, "medium"))

    def test_the_monitoring_log_names_the_route_but_not_the_message(self):
        self.send(dict(SLOW, message="private words"))
        with open(self.log_path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('"/alerts"', text)
        self.assertNotIn("private words", text)


if __name__ == "__main__":
    unittest.main()