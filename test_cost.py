"""Tests for the usage log and the cost report (Version 4).

Run:  python -m unittest -v
"""
import os
import tempfile
import unittest

import cost_report
import usage


def temp_log():
    return os.path.join(tempfile.mkdtemp(), "usage_log.csv")


class UsageLogTests(unittest.TestCase):
    def test_a_run_is_saved_and_read_back_as_numbers(self):
        path = temp_log()
        usage.write_usage("INC-201", "agent", 3, 1804, 204, "ai", path)
        rows = usage.read_usage(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["calls"], rows[0]["tokens_in"], rows[0]["tokens_out"]), (3, 1804, 204))
        self.assertEqual(rows[0]["incident"], "INC-201")

    def test_the_header_is_written_once(self):
        path = temp_log()
        usage.write_usage("INC-201", "agent", 1, 10, 5, "ai", path)
        usage.write_usage("INC-202", "agent", 1, 10, 5, "ai", path)
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0], ",".join(usage.HEADER))

    def test_only_numbers_and_ids_are_saved(self):
        path = temp_log()
        usage.write_usage("INC-201", "agent", 3, 1804, 204, "ai", path)
        text = open(path, encoding="utf-8").read()
        self.assertNotIn("key", text.lower())

    def test_a_missing_file_gives_no_rows(self):
        self.assertEqual(usage.read_usage(temp_log()), [])

    def test_a_damaged_row_is_skipped(self):
        path = temp_log()
        usage.write_usage("INC-201", "agent", 3, 1804, 204, "ai", path)
        with open(path, "a", encoding="utf-8") as f:
            f.write("2026-01-01T00:00:00,INC-202,agent,three,x,y,ai\n")
        self.assertEqual(len(usage.read_usage(path)), 1)


class CostReportTests(unittest.TestCase):
    def test_cost_arithmetic(self):
        self.assertAlmostEqual(cost_report.cost_of(1_000_000, 0, 1.0, 4.0), 1.0)
        self.assertAlmostEqual(cost_report.cost_of(0, 1_000_000, 1.0, 4.0), 4.0)
        self.assertAlmostEqual(cost_report.cost_of(500_000, 250_000, 2.0, 8.0), 3.0)

    def test_summary_numbers(self):
        s = cost_report.summarise(cost_report.SAMPLE_ROWS, 1.0, 4.0)
        self.assertEqual(s["runs"], 3)
        self.assertEqual(s["calls"], 9)
        self.assertEqual(s["tokens_in"], 5100)
        self.assertEqual(s["tokens_out"], 550)
        self.assertAlmostEqual(s["avg_calls"], 3.0)
        self.assertEqual(s["fallbacks"], 1)
        total = 5100 / 1e6 * 1.0 + 550 / 1e6 * 4.0
        self.assertAlmostEqual(s["total_cost"], total)
        self.assertAlmostEqual(s["avg_cost"], total / 3)
        self.assertAlmostEqual(s["cost_per_1000_runs"], total / 3 * 1000)

    def test_the_most_expensive_run_is_found(self):
        s = cost_report.summarise(cost_report.SAMPLE_ROWS, 1.0, 4.0)
        self.assertAlmostEqual(s["max_cost"], cost_report.cost_of(2400, 260, 1.0, 4.0))

    def test_nothing_to_report(self):
        self.assertIsNone(cost_report.summarise([]))
        self.assertIn("No usage yet", cost_report.format_report(None))

    def test_free_limit_warning(self):
        rows = [{"time": "2026-01-01T10:00:00", "incident": "INC-201", "kind": "agent", "calls": 21,
                 "tokens_in": 1, "tokens_out": 1, "source": "ai"}]
        text = cost_report.format_report(cost_report.summarise(rows))
        self.assertIn("21 of 20", text)
        self.assertIn("reached the daily free limit", text)

    def test_the_report_says_the_prices_are_examples(self):
        text = cost_report.format_report(cost_report.summarise(cost_report.SAMPLE_ROWS))
        self.assertIn("EXAMPLE prices", text)
        self.assertIn("free tier costs nothing", text)


if __name__ == "__main__":
    unittest.main()