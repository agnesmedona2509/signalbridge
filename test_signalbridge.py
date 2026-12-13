"""Tests for SignalBridge v0. Run:  python -m unittest -v"""
import unittest

import signalbridge as sb


def alert(service, signal, value):
    return {"service": service, "signal": signal, "value": value, "unit": "", "message": "test"}


class PriorityTests(unittest.TestCase):
    def test_high_error_rate_is_high(self):
        self.assertEqual(sb.get_priority(alert("a", "error rate", 7.8))[0], "high")

    def test_low_latency_is_low(self):
        self.assertEqual(sb.get_priority(alert("a", "latency p95", 300))[0], "low")

    def test_certificate_soon_is_medium(self):
        self.assertEqual(sb.get_priority(alert("a", "certificate expiry", 2))[0], "medium")

    def test_certificate_far_is_low(self):
        self.assertEqual(sb.get_priority(alert("a", "certificate expiry", 30))[0], "low")


class GroupingTests(unittest.TestCase):
    def test_dependent_services_share_an_incident(self):
        alerts = sb.load_json("alerts.json")
        groups = sb.group_alerts(alerts)
        self.assertEqual(len(groups), 3)
        self.assertEqual(len(groups["payments-db"]), 3)

    def test_worst_priority_wins(self):
        group = [alert("a", "latency p95", 300), alert("a", "error rate", 9)]
        self.assertEqual(sb.worst_priority(group), "high")


class EvidenceTests(unittest.TestCase):
    def test_database_incident_finds_database_runbook(self):
        alerts = sb.load_json("alerts.json")
        group = sb.group_alerts(alerts)["payments-db"]
        runbook, _ = sb.best_match(sb.load_json("runbooks.json"), sb.words_from(group))
        self.assertEqual(runbook["id"], "RB-12")

    def test_certificate_incident_finds_certificate_runbook(self):
        alerts = sb.load_json("alerts.json")
        group = sb.group_alerts(alerts)["login-service"]
        runbook, _ = sb.best_match(sb.load_json("runbooks.json"), sb.words_from(group))
        self.assertEqual(runbook["id"], "RB-21")

    def test_unknown_incident_finds_nothing(self):
        runbook, score = sb.best_match(sb.load_json("runbooks.json"), ["zzzz", "qqqq"])
        self.assertIsNone(runbook)
        self.assertEqual(score, 0)

    def test_summary_cites_its_source(self):
        runbook = sb.load_json("runbooks.json")[0]
        text = sb.build_summary([alert("a", "error rate", 9)], runbook)
        self.assertIn("[RB-12]", text)


if __name__ == "__main__":
    unittest.main()