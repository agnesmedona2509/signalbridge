import json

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

with open("alerts.json") as f:
    alerts = json.load(f)

for a in alerts:
    print(a["service"], a["signal"], "->", get_priority(a))