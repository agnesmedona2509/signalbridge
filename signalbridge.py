"""SignalBridge: a practice incident-insight assistant.

Uses made-up data only. It suggests; a person decides.
Rules and keyword search find the evidence. Version 1 adds an optional AI-written
summary that is checked before use. Without an AI key, a template summary is used.

Run:   python signalbridge.py
"""
import csv
import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))

# Which service depends on which. Alerts from both belong to one incident.
DEPENDS_ON = {"checkout-api": "payments-db"}

# Turns the priority words into numbers so we can compare them.
# "unknown" ranks above "low": an alert nobody wrote a rule for must never look safe.
RANK = {"low": 1, "unknown": 2, "medium": 3, "high": 4}

# The signals our rules understand. Anything else is "unknown" and needs a person.
KNOWN_SIGNALS = ("error rate", "connections used", "certificate expiry", "latency p95")


def load_json(name):
    """Read a JSON file that sits next to this program."""
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


# ---------- Step 1: rules engine ----------

def get_priority(alert):
    """Return (priority, reason) for one alert using simple if-then rules."""
    if alert["signal"] == "error rate" and alert["value"] > 5:
        return "high", "error rate %s%% is above 5%%" % alert["value"]
    if alert["signal"] == "connections used" and alert["value"] > 90:
        return "high", "connections %s%% are above 90%%" % alert["value"]
    if alert["signal"] == "certificate expiry" and alert["value"] < 7:
        return "medium", "certificate expires in %s days (under 7)" % alert["value"]
    if alert["signal"] == "latency p95" and alert["value"] > 1000:
        return "medium", "p95 latency %s ms is above 1000 ms" % alert["value"]
    if alert["signal"] in KNOWN_SIGNALS:
        return "low", "%s is within its limit" % alert["signal"]
    return "unknown", "no rule covers '%s', so a person must judge it" % alert["signal"]


# ---------- Step 2: group alerts into incidents ----------

def group_alerts(alerts):
    """Put related alerts into one box (one incident)."""
    groups = {}
    for a in alerts:
        key = DEPENDS_ON.get(a["service"], a["service"])
        if key not in groups:
            groups[key] = []
        groups[key].append(a)
    return groups


def worst_priority(group):
    """The highest priority among the alerts of one incident."""
    worst = "low"
    for a in group:
        p, _reason = get_priority(a)
        if RANK[p] > RANK[worst]:
            worst = p
    return worst


# ---------- Step 3: find evidence ----------

def words_from(group):
    """Collect the useful words from an incident's alerts."""
    words = []
    for a in group:
        text = (a["service"] + " " + a["signal"] + " " + a["message"]).lower()
        for w in text.replace("/", " ").split():
            if len(w) > 3 and w not in words:
                words.append(w)
    return words


def best_match(items, words):
    """Return (item, score) with the most matching keywords, or (None, 0)."""
    best, best_score = None, 0
    for item in items:
        score = sum(1 for w in words if w in item["keywords"])
        if score > best_score:
            best, best_score = item, score
    return best, best_score


def find_runbook(runbooks, group):
    """The best runbook, or None when no rule understands the problem (a guess could mislead)."""
    if worst_priority(group) == "unknown":
        return None
    runbook, _score = best_match(runbooks, words_from(group))
    return runbook


# ---------- Step 4: draft a summary (a template in v0) ----------

def build_summary(group, runbook):
    """Write a short summary that cites its source. An AI model replaces this in v1."""
    facts = "; ".join(
        "%s %s %s %s" % (a["service"], a["signal"], a["value"], a["unit"]) for a in group
    )
    if runbook:
        step = "%s [%s]" % (runbook["step"], runbook["id"])
    else:
        step = "No matching runbook. Ask a person to investigate."
    unknown = [a["signal"] for a in group if get_priority(a)[0] == "unknown"]
    if unknown:
        step += "\nNeeds a person: no rule covers " + ", ".join(sorted(set(unknown))) + "."
    # The alert's own message is untrusted text from a monitoring tool.
    # It is shown in quotes and labelled, never used as our own wording.
    raw = group[0]["message"][:100]
    return (
        "Likely situation: %s priority problem around %s.\n"
        "Evidence: %s.\n"
        "Suggested next step: %s\n"
        "Alert text (untrusted, quoted from the monitoring tool): \"%s\"\n"
        "Confidence: low to medium. Based on rules and keywords only. A person must verify."
        % (worst_priority(group), group[0]["service"], facts, step, raw)
    )


# ---------- Step 5: human review and audit log ----------

def write_audit(incident_id, decision):
    """Add one line to audit_log.csv so every decision can be traced."""
    path = os.path.join(HERE, "audit_log.csv")
    new_file = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["time", "incident", "decision"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), incident_id, decision])


def make_summary(group, runbook, similar):
    """Use the AI summary when a key is set; otherwise (or if it fails a check) use the template."""
    if os.environ.get("GEMINI_API_KEY") and os.environ.get("GEMINI_MODEL"):
        import ai_client
        import ai_summary
        text, source, problems = ai_summary.summarize(group, runbook, similar, ai_client.call_model)
        if source == "ai" and ai_client.last_usage:
            problems = ["tokens used: %s" % ai_client.last_usage]
        return text, source, problems
    return build_summary(group, runbook), "template", ["no AI key set, so the template was used"]


def main():
    alerts = load_json("alerts.json")
    runbooks = load_json("runbooks.json")
    past = load_json("past_incidents.json")

    groups = group_alerts(alerts)
    incidents = []
    number = 201
    for key, group in groups.items():
        incidents.append(("INC-%d" % number, key, group))
        number += 1

    print("SignalBridge (practice project, made-up data)\n")
    for inc_id, key, group in incidents:
        print("%s  %-16s priority: %-7s alerts: %d" % (inc_id, key, worst_priority(group), len(group)))

    choice = input("\nType an incident number (for example 201), or press Enter to quit: ").strip()
    selected = [i for i in incidents if i[0] == "INC-" + choice]
    if not selected:
        print("Goodbye.")
        return
    inc_id, key, group = selected[0]

    print("\n== %s: %s ==" % (inc_id, key))
    print("\nRules engine:")
    for a in group:
        p, reason = get_priority(a)
        print("  %s / %s -> %s (%s)" % (a["service"], a["signal"], p, reason))

    words = words_from(group)
    runbook = find_runbook(runbooks, group)
    similar, sim_score = best_match(past, words)
    print("\nEvidence:")
    if runbook:
        print("  Runbook [%s] %s" % (runbook["id"], runbook["title"]))
    if similar and sim_score > 1:
        print("  Similar past incident [%s] %s. Fix then: %s" % (similar["id"], similar["title"], similar["fix"]))

    summary, source, problems = make_summary(group, runbook, similar if sim_score > 1 else None)
    print("\nDrafted summary (source: %s):\n%s" % (source, summary))
    for problem in problems:
        print("  Note: %s" % problem)

    answer = input("\nApprove the suggested step? (y = approve, n = reject, m = need more info): ").strip().lower()
    decisions = {"y": "APPROVED", "n": "REJECTED", "m": "MORE INFO REQUESTED"}
    decision = decisions.get(answer, "NO DECISION")
    write_audit(inc_id, decision)
    print("\nRecorded: %s (nothing real was changed; this is a demo)." % decision)


if __name__ == "__main__":
    main()