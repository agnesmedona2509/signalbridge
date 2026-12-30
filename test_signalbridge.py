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

    def test_a_signal_no_rule_covers_is_unknown_not_low(self):
        priority, reason = sb.get_priority(alert("a", "disk used", 99))
        self.assertEqual(priority, "unknown")
        self.assertIn("person", reason)

    def test_known_signals_match_the_rules(self):
        for signal in sb.KNOWN_SIGNALS:
            found = {sb.get_priority(alert("a", signal, value))[0] for value in (0, 50, 5000)}
            self.assertTrue(found & {"medium", "high"}, signal)
            self.assertNotIn("unknown", found)


class UnknownAlertTests(unittest.TestCase):
    def setUp(self):
        self.runbooks = sb.load_json("runbooks.json")
        self.disk = alert("payments-db", "disk used", 99)

    def test_unknown_outranks_low_but_not_medium_or_high(self):
        self.assertEqual(sb.worst_priority([alert("a", "latency p95", 300), self.disk]), "unknown")
        self.assertEqual(sb.worst_priority([alert("a", "latency p95", 3000), self.disk]), "medium")

    def test_no_runbook_is_guessed_for_an_unknown_problem(self):
        self.assertIsNone(sb.find_runbook(self.runbooks, [self.disk]))
        self.assertIn("Ask a person to investigate", sb.build_summary([self.disk], None))

    def test_a_known_problem_keeps_its_runbook_and_still_flags_the_unknown_alert(self):
        group = [alert("payments-db", "connections used", 98), self.disk]
        runbook = sb.find_runbook(self.runbooks, group)
        self.assertEqual(runbook["id"], "RB-12")
        self.assertIn("no rule covers disk used", sb.build_summary(group, runbook))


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