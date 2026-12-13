"""Version 4: remember how much AI each task used (usage_log.csv).

One line per agent run: when, which incident, how many AI calls, tokens in and out.
Only numbers are saved. No alert text, no AI answers, no keys.
"""
import csv
import os
from datetime import datetime

import signalbridge as sb

DEFAULT_PATH = os.path.join(sb.HERE, "usage_log.csv")
HEADER = ["time", "incident", "kind", "calls", "tokens_in", "tokens_out", "source"]


def write_usage(incident_id, kind, calls, tokens_in, tokens_out, source, path=None):
    path = path or DEFAULT_PATH
    new_file = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(HEADER)
        w.writerow([datetime.now().isoformat(timespec="seconds"), incident_id, kind,
                    int(calls), int(tokens_in), int(tokens_out), source])


def read_usage(path=None):
    """Return the saved rows as dictionaries with numbers as numbers. Bad rows are skipped."""
    path = path or DEFAULT_PATH
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                rows.append({"time": row["time"], "incident": row["incident"], "kind": row["kind"],
                             "calls": int(row["calls"]), "tokens_in": int(row["tokens_in"]),
                             "tokens_out": int(row["tokens_out"]), "source": row["source"]})
            except (KeyError, TypeError, ValueError):
                continue
    return rows