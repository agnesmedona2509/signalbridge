"""Version 3: the database (SQLite, built into Python; no installs).

Tables
  runbooks, past_incidents   the knowledge we search
  incidents                  one row per group of related alerts
  alerts                     each alert belongs to one incident (a "foreign key")
  decisions                  every human decision, saved safely

Safe habits shown here
  - Values are NEVER pasted into SQL text. We use ? placeholders (stops SQL injection).
  - Rules live in the database itself (CHECK, UNIQUE, FOREIGN KEY).
  - A decision and the incident's new status are saved together or not at all (a transaction).
  - The same approval sent twice is saved once (an "idempotency key").
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime

import signalbridge as sb

DEFAULT_DB = os.path.join(sb.HERE, "signalbridge.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS runbooks (
    id        TEXT PRIMARY KEY,
    title     TEXT NOT NULL,
    keywords  TEXT NOT NULL,
    step      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS past_incidents (
    id        TEXT PRIMARY KEY,
    title     TEXT NOT NULL,
    keywords  TEXT NOT NULL,
    fix       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
    id         TEXT PRIMARY KEY,
    group_key  TEXT NOT NULL,
    priority   TEXT NOT NULL CHECK (priority IN ('low', 'medium', 'high')),
    status     TEXT NOT NULL DEFAULT 'open'
               CHECK (status IN ('open', 'needs_info', 'approved', 'rejected'))
);
CREATE TABLE IF NOT EXISTS alerts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id  TEXT NOT NULL REFERENCES incidents(id),
    service      TEXT NOT NULL,
    signal       TEXT NOT NULL,
    value        NUMERIC NOT NULL,
    unit         TEXT NOT NULL,
    message      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alerts_incident ON alerts(incident_id);
CREATE TABLE IF NOT EXISTS decisions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id      TEXT NOT NULL REFERENCES incidents(id),
    decision         TEXT NOT NULL CHECK (decision IN ('approve', 'reject', 'more_info')),
    idempotency_key  TEXT NOT NULL UNIQUE,
    decided_at       TEXT NOT NULL
);
"""

NEW_STATUS = {"approve": "approved", "reject": "rejected", "more_info": "needs_info"}
FINAL_STATUSES = ("approved", "rejected")


def connect(path=None):
    """Open the database. Rows can be read like dictionaries. Foreign keys are enforced."""
    conn = sqlite3.connect(path or DEFAULT_DB)
    conn.row_factory = sqlite3.Row
    conn.isolation_level = None          # we start and end transactions ourselves
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(conn):
    """Everything inside happens completely, or not at all."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def create_schema(conn):
    conn.executescript(SCHEMA)


def seed_if_empty(conn):
    """Fill the tables from the JSON files the first time only."""
    if conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] > 0:
        return
    with transaction(conn):
        for r in sb.load_json("runbooks.json"):
            conn.execute("INSERT INTO runbooks (id, title, keywords, step) VALUES (?, ?, ?, ?)",
                         (r["id"], r["title"], r["keywords"], r["step"]))
        for p in sb.load_json("past_incidents.json"):
            conn.execute("INSERT INTO past_incidents (id, title, keywords, fix) VALUES (?, ?, ?, ?)",
                         (p["id"], p["title"], p["keywords"], p["fix"]))
        number = 201
        for key, group in sb.group_alerts(sb.load_json("alerts.json")).items():
            incident_id = "INC-%d" % number
            number += 1
            conn.execute("INSERT INTO incidents (id, group_key, priority) VALUES (?, ?, ?)",
                         (incident_id, key, sb.worst_priority(group)))
            for a in group:
                conn.execute(
                    "INSERT INTO alerts (incident_id, service, signal, value, unit, message) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (incident_id, a["service"], a["signal"], a["value"], a["unit"], a["message"]))


def open_db(path=None):
    """Open the database, create the tables if needed, and fill them the first time."""
    conn = connect(path)
    create_schema(conn)
    seed_if_empty(conn)
    return conn


# ---------- Reading ----------

def list_incidents(conn):
    rows = conn.execute(
        "SELECT i.id, i.group_key, i.priority, i.status, COUNT(a.id) AS alert_count "
        "FROM incidents i LEFT JOIN alerts a ON a.incident_id = i.id "
        "GROUP BY i.id ORDER BY i.id").fetchall()
    return [dict(r) for r in rows]


def get_incident(conn, incident_id):
    """One incident with its alerts, or None."""
    row = conn.execute("SELECT id, group_key, priority, status FROM incidents WHERE id = ?",
                       (incident_id,)).fetchone()
    if row is None:
        return None
    incident = dict(row)
    alerts = conn.execute(
        "SELECT service, signal, value, unit, message FROM alerts WHERE incident_id = ? ORDER BY id",
        (incident_id,)).fetchall()
    incident["alerts"] = [dict(a) for a in alerts]
    return incident


# A database table has no guaranteed order unless you ask for one. The keyword search breaks
# ties by taking the first match, so we ask for the order the rows were saved in (rowid),
# which is the same order as the JSON files. (Sorting by id changed the answer: a real bug.)
def all_runbooks(conn):
    return [dict(r) for r in conn.execute("SELECT id, title, keywords, step FROM runbooks ORDER BY rowid")]


def all_past_incidents(conn):
    return [dict(r) for r in conn.execute("SELECT id, title, keywords, fix FROM past_incidents ORDER BY rowid")]


def decisions_for(conn, incident_id):
    rows = conn.execute(
        "SELECT id, incident_id, decision, decided_at FROM decisions "
        "WHERE incident_id = ? ORDER BY id", (incident_id,)).fetchall()
    return [dict(r) for r in rows]


# ---------- Writing: a safe approval ----------

def _decision_row(conn, key):
    row = conn.execute(
        "SELECT d.id, d.incident_id, d.decision, d.decided_at, i.status AS incident_status "
        "FROM decisions d JOIN incidents i ON i.id = d.incident_id WHERE d.idempotency_key = ?",
        (key,)).fetchone()
    return dict(row) if row else None


def record_decision(conn, incident_id, decision, key):
    """Save a human decision. Returns (outcome, data).

    outcome is one of:
      created     saved now
      replay      this exact request was already saved; nothing new is written
      key_reused  the same key was used for a different request
      conflict    the incident is already approved or rejected
      not_found   no such incident
    """
    with transaction(conn):
        incident = conn.execute("SELECT id, status FROM incidents WHERE id = ?",
                                (incident_id,)).fetchone()
        if incident is None:
            return "not_found", None

        existing = _decision_row(conn, key)
        if existing:
            if existing["incident_id"] == incident_id and existing["decision"] == decision:
                return "replay", existing
            return "key_reused", None

        if incident["status"] in FINAL_STATUSES:
            return "conflict", {"incident_status": incident["status"]}

        conn.execute(
            "INSERT INTO decisions (incident_id, decision, idempotency_key, decided_at) "
            "VALUES (?, ?, ?, ?)",
            (incident_id, decision, key, datetime.now().isoformat(timespec="seconds")))
        conn.execute("UPDATE incidents SET status = ? WHERE id = ?",
                     (NEW_STATUS[decision], incident_id))
        return "created", _decision_row(conn, key)