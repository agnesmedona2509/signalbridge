"""A guided tour of the SignalBridge API. It starts its own temporary server and database,
so it changes nothing of yours and uses no AI calls.

Run:   python api_demo.py
"""
import json
import os
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request

import api


def call(method, url, body=None, headers=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read().decode("utf-8")), dict(response.headers)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8")), dict(e.headers)


def main():
    folder = tempfile.mkdtemp()
    server = api.make_server(os.path.join(folder, "demo.db"), port=0, quiet=True)
    base = "http://127.0.0.1:%d" % server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def step(title):
        print("\n--- %s" % title)

    step("1. GET /incidents  (ask for the list)")
    status, body, _ = call("GET", base + "/incidents")
    print("status:", status)
    for i in body["incidents"]:
        print("  %s  %-15s priority=%-6s status=%-8s alerts=%d" % (
            i["id"], i["group_key"], i["priority"], i["status"], i["alert_count"]))

    step("2. GET /incidents/INC-201  (one incident with its evidence)")
    status, body, _ = call("GET", base + "/incidents/INC-201")
    print("status:", status, "| runbook:", body["runbook"]["id"], "| alerts:", len(body["alerts"]))

    step("3. POST a decision with an Idempotency-Key  (first time)")
    headers = {"Content-Type": "application/json", "Idempotency-Key": "demo-key-0001"}
    status, body, _ = call("POST", base + "/incidents/INC-201/decision", {"decision": "approve"}, headers)
    print("status:", status, "(201 = Created)  incident is now:", body["decision"]["incident_status"])

    step("4. The SAME request again, like clicking 'approve' twice")
    status, body, hdr = call("POST", base + "/incidents/INC-201/decision", {"decision": "approve"}, headers)
    print("status:", status, "(200 = already done, nothing new saved)  replay header:", hdr.get("Idempotent-Replay"))

    step("5. A DIFFERENT decision with a new key, after it was already decided")
    headers2 = {"Content-Type": "application/json", "Idempotency-Key": "demo-key-0002"}
    status, body, _ = call("POST", base + "/incidents/INC-201/decision", {"decision": "reject"}, headers2)
    print("status:", status, "(409 = Conflict)  message:", body["error"])

    step("6. How many decisions are saved for INC-201?")
    status, body, _ = call("GET", base + "/incidents/INC-201/decisions")
    print("status:", status, "| saved decisions:", len(body["decisions"]), "(should be 1)")

    step("7. An attack attempt: a fake incident id that tries to delete a table")
    evil = urllib.parse.quote("INC-201'; DROP TABLE incidents;--")
    status, body, _ = call("GET", base + "/incidents/" + evil)
    print("status:", status, "| message:", body["error"])
    status, body, _ = call("GET", base + "/incidents")
    print("incidents are still there:", len(body["incidents"]), "(should be 3)")

    server.shutdown()
    server.server_close()
    print("\nDone. This was a temporary demo database, so your real data is untouched.")


if __name__ == "__main__":
    main()