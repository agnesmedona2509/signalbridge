"""Tests for the database (Version 3). They use a temporary in-memory database.

Run:  python -m unittest -v
"""
import sqlite3
import unittest

import signalbridge as sb
import store


def fresh():
    return store.open_db(":memory:")


class SchemaAndSeedTests(unittest.TestCase):
    def test_all_tables_exist(self):
        conn = fresh()
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for table in ("runbooks", "past_incidents", "incidents", "alerts", "decisions"):
            self.assertIn(table, names)

    def test_data_is_loaded(self):
        conn = fresh()
        counts = {t: conn.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
                  for t in ("runbooks", "past_incidents", "incidents", "alerts")}
        self.assertEqual(counts, {"runbooks": 4, "past_incidents": 2, "incidents": 3, "alerts": 5})

    def test_seeding_twice_does_not_duplicate(self):
        conn = fresh()
        store.seed_if_empty(conn)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], 5)

    def test_incident_201_has_three_alerts_and_high_priority(self):
        incident = store.get_incident(fresh(), "INC-201")
        self.assertEqual(len(incident["alerts"]), 3)
        self.assertEqual(incident["priority"], "high")
        self.assertEqual(incident["status"], "open")

    def test_numbers_keep_their_type(self):
        alerts = store.get_incident(fresh(), "INC-201")["alerts"]
        values = {a["signal"]: a["value"] for a in alerts}
        self.assertEqual(values["connections used"], 98)
        self.assertIsInstance(values["connections used"], int)
        self.assertEqual(values["error rate"], 7.8)

    def test_an_index_exists_for_alerts(self):
        conn = fresh()
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        self.assertIn("idx_alerts_incident", names)

    def test_database_gives_the_same_evidence_as_the_json_files(self):
        conn = fresh()
        json_runbooks = sb.load_json("runbooks.json")
        for incident in store.list_incidents(conn):
            alerts = store.get_incident(conn, incident["id"])["alerts"]
            words = sb.words_from(alerts)
            from_db, _ = sb.best_match(store.all_runbooks(conn), words)
            from_json, _ = sb.best_match(json_runbooks, words)
            self.assertEqual(from_db and from_db["id"], from_json and from_json["id"])


class RulesInTheDatabaseTests(unittest.TestCase):
    def test_foreign_key_blocks_a_decision_for_a_missing_incident(self):
        conn = fresh()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO decisions (incident_id, decision, idempotency_key, decided_at) "
                         "VALUES ('INC-999', 'approve', 'key-00000001', 'now')")

    def test_check_blocks_a_bad_priority(self):
        conn = fresh()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO incidents (id, group_key, priority) VALUES ('INC-900', 'x', 'urgent')")

    def test_check_blocks_a_bad_decision_word(self):
        conn = fresh()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO decisions (incident_id, decision, idempotency_key, decided_at) "
                         "VALUES ('INC-201', 'delete', 'key-00000001', 'now')")

    def test_unique_key_blocks_a_duplicate(self):
        conn = fresh()
        sql = ("INSERT INTO decisions (incident_id, decision, idempotency_key, decided_at) "
               "VALUES ('INC-201', 'approve', 'key-00000001', 'now')")
        conn.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(sql)


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.conn = fresh()

    def test_first_decision_is_created_and_updates_the_status(self):
        outcome, data = store.record_decision(self.conn, "INC-201", "approve", "key-00000001")
        self.assertEqual(outcome, "created")
        self.assertEqual(data["incident_status"], "approved")
        self.assertEqual(store.get_incident(self.conn, "INC-201")["status"], "approved")

    def test_same_request_again_is_a_replay_and_saves_nothing_new(self):
        store.record_decision(self.conn, "INC-201", "approve", "key-00000001")
        outcome, _ = store.record_decision(self.conn, "INC-201", "approve", "key-00000001")
        self.assertEqual(outcome, "replay")
        self.assertEqual(len(store.decisions_for(self.conn, "INC-201")), 1)

    def test_a_second_decision_after_a_final_one_is_a_conflict(self):
        store.record_decision(self.conn, "INC-201", "approve", "key-00000001")
        outcome, data = store.record_decision(self.conn, "INC-201", "reject", "key-00000002")
        self.assertEqual(outcome, "conflict")
        self.assertEqual(data["incident_status"], "approved")
        self.assertEqual(len(store.decisions_for(self.conn, "INC-201")), 1)

    def test_same_key_for_a_different_request_is_refused(self):
        store.record_decision(self.conn, "INC-201", "approve", "key-00000001")
        outcome, _ = store.record_decision(self.conn, "INC-202", "approve", "key-00000001")
        self.assertEqual(outcome, "key_reused")

    def test_unknown_incident(self):
        outcome, _ = store.record_decision(self.conn, "INC-999", "approve", "key-00000001")
        self.assertEqual(outcome, "not_found")

    def test_more_info_keeps_the_incident_open_for_a_final_decision(self):
        self.assertEqual(store.record_decision(self.conn, "INC-201", "more_info", "key-00000001")[0], "created")
        self.assertEqual(store.get_incident(self.conn, "INC-201")["status"], "needs_info")
        self.assertEqual(store.record_decision(self.conn, "INC-201", "approve", "key-00000002")[0], "created")
        self.assertEqual(store.record_decision(self.conn, "INC-201", "reject", "key-00000003")[0], "conflict")


class SafetyTests(unittest.TestCase):
    def test_sql_injection_in_an_incident_id_is_just_text(self):
        conn = fresh()
        evil = "INC-201'; DROP TABLE incidents;--"
        self.assertIsNone(store.get_incident(conn, evil))
        self.assertEqual(store.record_decision(conn, evil, "approve", "key-00000001")[0], "not_found")
        self.assertEqual(len(store.list_incidents(conn)), 3)

    def test_sql_injection_in_a_key_is_stored_as_plain_text(self):
        conn = fresh()
        evil_key = "x'); DROP TABLE decisions;--"
        self.assertEqual(store.record_decision(conn, "INC-201", "approve", evil_key)[0], "created")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 1)

    def test_a_failure_inside_a_transaction_undoes_everything(self):
        conn = fresh()
        with self.assertRaises(RuntimeError):
            with store.transaction(conn):
                conn.execute("INSERT INTO decisions (incident_id, decision, idempotency_key, decided_at) "
                             "VALUES ('INC-201', 'approve', 'key-00000001', 'now')")
                raise RuntimeError("something went wrong half way")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()