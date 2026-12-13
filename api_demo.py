"""A guided tour of the SignalBridge API, Version 4. It starts its own temporary server and
database, so it changes nothing of yours and uses no AI calls.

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
import store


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
    db_path = os.path.join(folder, "demo.db")
    log_path = os.path.join(folder, "api_log.jsonl")
    conn = store.open_db(db_path)
    approver = store.create_user(conn, "demo-approver", "approver")
    viewer = store.create_user(conn, "demo-viewer", "viewer")
    conn.close()

    server = api.make_server(db_path, port=0, quiet=True, log_path=log_path)
    base = "http://127.0.0.1:%d" % server.server_address[1]
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def auth(token, key=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        return headers

    def step(title):
        print("\n--- %s" % title)

    step("1. GET /incidents with NO token")
    status, body, _ = call("GET", base + "/incidents")
    print("status:", status, "(401 = not logged in) |", body["error"])

    step("2. GET /incidents with a viewer token")
    status, body, _ = call("GET", base + "/incidents", headers=auth(viewer))
    print("status:", status, "| incidents:", [i["id"] for i in body["incidents"]])

    step("3. The viewer tries to approve (not allowed for this role)")
    status, body, _ = call("POST", base + "/incidents/INC-201/decision", {"decision": "approve"},
                           auth(viewer, "demo-key-0000"))
    print("status:", status, "(403 = not allowed) |", body["error"])

    step("4. The approver approves INC-201 (first time)")
    status, body, _ = call("POST", base + "/incidents/INC-201/decision", {"decision": "approve"},
                           auth(approver, "demo-key-0001"))
    print("status:", status, "(201 = Created) | decided by:", body["decision"]["decided_by"])

    step("5. The SAME request again, like clicking 'approve' twice")
    status, body, hdr = call("POST", base + "/incidents/INC-201/decision", {"decision": "approve"},
                             auth(approver, "demo-key-0001"))
    print("status:", status, "(200 = already done, nothing new saved) | replay:", hdr.get("Idempotent-Replay"))

    step("6. A DIFFERENT decision after it was already decided")
    status, body, _ = call("POST", base + "/incidents/INC-201/decision", {"decision": "reject"},
                           auth(approver, "demo-key-0002"))
    print("status:", status, "(409 = Conflict) |", body["error"])

    step("7. Who decided what? (the audit trail)")
    status, body, _ = call("GET", base + "/incidents/INC-201/decisions", headers=auth(viewer))
    for d in body["decisions"]:
        print("  %s by %s at %s" % (d["decision"], d["decided_by"], d["decided_at"]))

    step("8. Someone guesses tokens (the computer gets locked out)")
    codes = [call("GET", base + "/incidents", headers=auth("guess-%d-guess-guess" % n))[0] for n in range(12)]
    print("statuses:", codes)
    print("  401 = wrong token, 429 = too many wrong guesses, wait a minute")
    status, _, _ = call("GET", base + "/incidents", headers=auth(approver))
    print("  even the right token is refused for now:", status)

    step("9. What the monitoring log recorded (no tokens, no secrets)")
    with open(log_path, encoding="utf-8") as f:
        lines = [json.loads(line) for line in f]
    print("  %d requests logged. The first four:" % len(lines))
    for r in lines[:4]:
        print("  %s %-5s %-28s status=%s user=%s" % (r["time"][11:], r["method"], r["route"], r["status"], r["user"]))
    print("  A token appears in the log?", any(approver in json.dumps(r) or viewer in json.dumps(r) for r in lines))

    server.shutdown()
    server.server_close()
    print("\nDone. This was a temporary demo database, so your real data is untouched.")


if __name__ == "__main__":
    main()