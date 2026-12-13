import json

with open("alerts.json") as f:
    alerts = json.load(f)

for a in alerts:
    print(a["time"], a["service"], a["signal"], a["value"], a["unit"])

print("Total alerts:", len(alerts))