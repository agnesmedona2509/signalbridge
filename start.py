"""One command to check, test and start SignalBridge (Version 5).

  python start.py             check Python and files, run all tests, then start the API
  python start.py --check     check Python and files, run all tests, then stop
  python start.py --no-tests  skip the tests (quicker start)

Nothing is installed: only Python's standard library is used.
"""
import io
import os
import sys
import time
import unittest
import warnings

import api

HERE = os.path.dirname(os.path.abspath(__file__))
MIN_PYTHON = (3, 9)
REQUIRED_FILES = (
    "alerts.json", "runbooks.json", "past_incidents.json",
    "signalbridge.py", "ai_client.py", "ai_summary.py", "agent.py", "run_agent.py",
    "store.py", "api.py", "manage_users.py", "usage.py", "cost_report.py",
    "page.html", "page.css", "page.js",
)


def check_python(version=None):
    """Return a message if Python is too old, otherwise None."""
    version = version or sys.version_info[:3]
    if tuple(version[:2]) < MIN_PYTHON:
        return "Python %d.%d or newer is needed (this is %d.%d)." % (MIN_PYTHON + tuple(version[:2]))
    return None


def missing_files(folder=HERE):
    """Names of required files that are not in the folder."""
    return [name for name in REQUIRED_FILES if not os.path.exists(os.path.join(folder, name))]


def run_tests(folder=HERE, pattern="test_*.py"):
    """Run every test in the folder quietly. Returns {'ok', 'ran', 'seconds', 'failed'}."""
    started = time.monotonic()
    suite = unittest.TestLoader().discover(folder, pattern=pattern, top_level_dir=folder)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
    failed = [test.id() for test, _ in result.failures + result.errors]
    return {"ok": result.wasSuccessful(), "ran": result.testsRun,
            "seconds": time.monotonic() - started, "failed": failed}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    print("SignalBridge (practice project, made-up data)\n")

    print("1/3 Checking Python and files ...", end=" ")
    problem = check_python()
    missing = missing_files()
    if problem or missing:
        print("PROBLEM")
        if problem:
            print("  " + problem)
        if missing:
            print("  Missing files: " + ", ".join(missing))
            print("  Run this from the project folder, and make sure every file was copied.")
        return 1
    print("OK")

    if "--no-tests" in argv:
        print("2/3 Tests skipped (--no-tests)")
    else:
        print("2/3 Running tests ...", end=" ", flush=True)
        outcome = run_tests()
        if not outcome["ok"]:
            print("FAILED")
            print("  %d tests ran. Failed: %s" % (outcome["ran"], ", ".join(outcome["failed"][:5])))
            print("  Run  python -m unittest  to see the details. The API was not started.")
            return 1
        print("%d passed in %.1f s" % (outcome["ran"], outcome["seconds"]))

    if "--check" in argv:
        print("3/3 Start skipped (--check). Everything looks good.")
        return 0

    print("3/3 Starting the API\n")
    api.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())