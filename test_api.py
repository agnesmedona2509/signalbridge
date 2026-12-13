"""Tests for the web API (Versions 3 and 4). Each test starts its own server and temporary database.

Run:  python -m unittest -v
"""
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

import api
import store


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.db_path = os.path.join(self.folder, "test.db")
        self.log_path = os.path.join(self.folder, "api_log.jsonl")
        conn = store.open_db(self.db_path)
        self.approver = store.create_user(conn, "test-approver", "approver")
        self.viewer = store.create_user(conn, "test-viewer", "viewer")
        conn.close()
        self.server = self.make_test_server()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def make_test_server(self, **options):
        return api.make_server(self.db_path, port=0, quiet=True, log_path=self.log_path, **options)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.folder, ignore_errors=True)

    def call(self, method, path, body=None, key=None, raw=None, headers=None, token="approver"):
        """Returns (status, json_body, response_headers). token: "approver", "viewer", None or a text."""
        all_headers = {"Content-Type": "application/json"}
        chosen = {"approver": self.approver, "viewer": self.viewer}.get(token, token)
        if chosen:
            all_headers["Authorization"] = "Bearer " + chosen
        if key:
            all_headers["Idempotency-Key"] = key
        all_headers.update(headers or {})
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=all_headers)
        try:
            with urllib.request.urlopen(request) as r:
                return r.status, json.loads(r.read().decode()), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode()), dict(e.headers)

    def decide(self, incident, decision, key):
        return self.call("POST", "/incidents/%s/decision" % incident, {"decision": decision}, key)


class ReadingTests(ApiTestCase):
    def test_health(self):
        status, body, _ = self.call("GET", "/health")
        self.assertEqual((status, body), (200, {"status": "ok"}))

    def test_list_incidents(self):
        status, body, _ = self.call("GET", "/incidents")
        self.assertEqual(status, 200)
        self.assertEqual([i["id"] for i in body["incidents"]], ["INC-201", "INC-202", "INC-203"])
        self.assertEqual(body["incidents"][0]["alert_count"], 3)

    def test_incident_detail_has_evidence_and_a_cited_summary(self):
        status, body, _ = self.call("GET", "/incidents/INC-201")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["alerts"]), 3)
        self.assertEqual(body["runbook"]["id"], "RB-12")
        self.assertIn("[RB-12]", body["summary"])
        self.assertIn("priority", body["alerts"][0])

    def test_unknown_incident_is_404(self):
        self.assertEqual(self.call("GET", "/incidents/INC-999")[0], 404)

    def test_badly_shaped_id_is_404(self):
        self.assertEqual(self.call("GET", "/incidents/hello")[0], 404)

    def test_unknown_address_is_404(self):
        self.assertEqual(self.call("GET", "/secrets")[0], 404)

    def test_sql_injection_attempt_is_harmless(self):
        evil = urllib.parse.quote("INC-201'; DROP TABLE incidents;--")
        self.assertEqual(self.call("GET", "/incidents/" + evil)[0], 404)
        status, body, _ = self.call("GET", "/incidents")
        self.assertEqual((status, len(body["incidents"])), (200, 3))

    def test_responses_are_json_with_safe_headers(self):
        _, _, headers = self.call("GET", "/health")
        self.assertIn("application/json", headers["Content-Type"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_server_listens_only_on_this_laptop(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")


class ValidationTests(ApiTestCase):
    def test_missing_idempotency_key_is_400(self):
        status, _, _ = self.call("POST", "/incidents/INC-201/decision", {"decision": "approve"})
        self.assertEqual(status, 400)

    def test_short_idempotency_key_is_400(self):
        self.assertEqual(self.decide("INC-201", "approve", "abc")[0], 400)

    def test_invalid_json_is_400(self):
        status, _, _ = self.call("POST", "/incidents/INC-201/decision", raw=b"not json", key="key-00000001")
        self.assertEqual(status, 400)

    def test_json_that_is_not_an_object_is_400(self):
        status, _, _ = self.call("POST", "/incidents/INC-201/decision", raw=b"[1, 2]", key="key-00000001")
        self.assertEqual(status, 400)

    def test_unknown_decision_word_is_400(self):
        self.assertEqual(self.decide("INC-201", "delete_everything", "key-00000001")[0], 400)

    def test_oversized_body_is_413(self):
        big = json.dumps({"decision": "approve", "note": "x" * 2000}).encode()
        status, _, _ = self.call("POST", "/incidents/INC-201/decision", raw=big, key="key-00000001")
        self.assertEqual(status, 413)

    def test_decision_for_an_unknown_incident_is_404(self):
        self.assertEqual(self.decide("INC-999", "approve", "key-00000001")[0], 404)

    def test_methods_we_do_not_offer_are_405(self):
        for method in ("PUT", "DELETE", "PATCH"):
            status, _, headers = self.call(method, "/incidents/INC-201")
            self.assertEqual(status, 405)
            self.assertEqual(headers["Allow"], "GET, POST")


class SafeApprovalTests(ApiTestCase):
    def test_first_decision_is_201_and_changes_the_status(self):
        status, body, _ = self.decide("INC-201", "approve", "key-00000001")
        self.assertEqual(status, 201)
        self.assertEqual(body["decision"]["incident_status"], "approved")
        self.assertEqual(self.call("GET", "/incidents/INC-201")[1]["status"], "approved")

    def test_double_click_saves_one_decision(self):
        first = self.decide("INC-201", "approve", "key-00000001")
        second = self.decide("INC-201", "approve", "key-00000001")
        self.assertEqual(second[0], 200)
        self.assertEqual(second[2]["Idempotent-Replay"], "true")
        self.assertEqual(first[1]["decision"]["id"], second[1]["decision"]["id"])
        decisions = self.call("GET", "/incidents/INC-201/decisions")[1]["decisions"]
        self.assertEqual(len(decisions), 1)

    def test_a_different_decision_after_a_final_one_is_409(self):
        self.decide("INC-201", "approve", "key-00000001")
        status, body, _ = self.decide("INC-201", "reject", "key-00000002")
        self.assertEqual(status, 409)
        self.assertIn("already approved", body["error"])

    def test_reusing_a_key_for_a_different_request_is_422(self):
        self.decide("INC-201", "approve", "key-00000001")
        self.assertEqual(self.decide("INC-202", "approve", "key-00000001")[0], 422)

    def test_more_info_then_a_final_decision_is_allowed(self):
        self.assertEqual(self.decide("INC-201", "more_info", "key-00000001")[0], 201)
        self.assertEqual(self.decide("INC-201", "approve", "key-00000002")[0], 201)
        self.assertEqual(self.decide("INC-201", "reject", "key-00000003")[0], 409)

    def test_decisions_are_listed_in_order(self):
        self.decide("INC-201", "more_info", "key-00000001")
        self.decide("INC-201", "approve", "key-00000002")
        decisions = self.call("GET", "/incidents/INC-201/decisions")[1]["decisions"]
        self.assertEqual([d["decision"] for d in decisions], ["more_info", "approve"])


if __name__ == "__main__":
    unittest.main()