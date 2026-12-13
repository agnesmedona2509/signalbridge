"""Tests for the one-command launcher (Version 5).

Run:  python -m unittest -v
"""
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import start


def temp_folder_with_tests(passing=True):
    folder = tempfile.mkdtemp()
    name = "test_tiny_%s_%d.py" % ("ok" if passing else "bad", abs(hash(folder)) % 100000)
    body = ("import unittest\n"
            "class T(unittest.TestCase):\n"
            "    def test_it(self):\n"
            "        self.assertEqual(1, %d)\n" % (1 if passing else 2))
    with open(os.path.join(folder, name), "w") as f:
        f.write(body)
    return folder


class CheckTests(unittest.TestCase):
    def test_an_old_python_is_reported(self):
        self.assertIn("3.9", start.check_python((3, 8, 0)))

    def test_a_new_enough_python_is_fine(self):
        self.assertIsNone(start.check_python((3, 13, 1)))
        self.assertIsNone(start.check_python((3, 9, 0)))

    def test_every_required_file_exists_in_the_project(self):
        self.assertEqual(start.missing_files(), [])

    def test_missing_files_are_listed(self):
        missing = start.missing_files(tempfile.mkdtemp())
        self.assertEqual(sorted(missing), sorted(start.REQUIRED_FILES))


class RunTestsTests(unittest.TestCase):
    def test_passing_tests_are_reported_as_ok(self):
        outcome = start.run_tests(temp_folder_with_tests(True))
        self.assertTrue(outcome["ok"])
        self.assertEqual(outcome["ran"], 1)
        self.assertEqual(outcome["failed"], [])

    def test_a_failing_test_is_named(self):
        outcome = start.run_tests(temp_folder_with_tests(False))
        self.assertFalse(outcome["ok"])
        self.assertEqual(len(outcome["failed"]), 1)
        self.assertIn("test_it", outcome["failed"][0])


class MainTests(unittest.TestCase):
    GOOD = {"ok": True, "ran": 5, "seconds": 0.1, "failed": []}
    BAD = {"ok": False, "ran": 5, "seconds": 0.1, "failed": ["test_x.T.test_it"]}

    def setUp(self):
        quiet = contextlib.redirect_stdout(io.StringIO())     # keep the launcher's messages out of the test output
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_check_mode_runs_tests_and_does_not_start_the_server(self):
        with mock.patch.object(start, "run_tests", return_value=self.GOOD) as tests, \
                mock.patch.object(start.api, "main") as server:
            self.assertEqual(start.main(["--check"]), 0)
        tests.assert_called_once()
        server.assert_not_called()

    def test_failing_tests_stop_everything(self):
        with mock.patch.object(start, "run_tests", return_value=self.BAD), \
                mock.patch.object(start.api, "main") as server:
            self.assertEqual(start.main([]), 1)
        server.assert_not_called()

    def test_a_normal_start_runs_tests_then_the_server(self):
        with mock.patch.object(start, "run_tests", return_value=self.GOOD), \
                mock.patch.object(start.api, "main") as server:
            self.assertEqual(start.main([]), 0)
        server.assert_called_once()

    def test_no_tests_option_skips_the_tests(self):
        with mock.patch.object(start, "run_tests") as tests, \
                mock.patch.object(start.api, "main") as server:
            self.assertEqual(start.main(["--no-tests"]), 0)
        tests.assert_not_called()
        server.assert_called_once()

    def test_missing_files_stop_before_the_tests(self):
        with mock.patch.object(start, "missing_files", return_value=["store.py"]), \
                mock.patch.object(start, "run_tests") as tests, \
                mock.patch.object(start.api, "main") as server:
            self.assertEqual(start.main([]), 1)
        tests.assert_not_called()
        server.assert_not_called()

    def test_an_old_python_stops_everything(self):
        with mock.patch.object(start, "check_python", return_value="too old"), \
                mock.patch.object(start.api, "main") as server:
            self.assertEqual(start.main([]), 1)
        server.assert_not_called()


if __name__ == "__main__":
    unittest.main()