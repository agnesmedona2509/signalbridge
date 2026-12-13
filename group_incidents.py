import json

DEPENDS_ON = {"checkout-api": "payments-db"}
RANK = {"low": 1, "medium": 2, "high": 3}

def get_priority(alert):
    if alert["signal"] == "error rate" and alert["value"] > 5:
        return "high"
    if alert["signal"] == "connections used" and alert["value"] > 90:
        return "high"
    if alert["signal"] == "certificate expiry" and alert["value"] < 7:
        return "medium"
    if alert["signal"] == "latency p95" and alert["value"] > 1000:
        return "medium"
    return "low"

def group_alerts(alerts):
    groups = {}
    for a in alerts:
        key = DEPENDS_ON.get(a["service"], a["service"])
        if key not in groups:
            groups[key] = []
        groups[key].append(a)
    return groups

def worst_priority(group):
    worst = "low"
    for a in group:
        p = get_priority(a)
        if RANK[p] > RANK[worst]:
            worst = p
    return worst

with open("alerts.json") as f:
    alerts = json.load(f)

groups = group_alerts(alerts)
number = 201
for key, group in groups.items():
    print("INC-" + str(number), key, "| priority:", worst_priority(group), "| alerts:", len(group))
    number += 1