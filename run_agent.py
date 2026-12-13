"""Run the SignalBridge agent (Version 2, with the Version 4 usage log).

Run:   python run_agent.py
Needs GEMINI_API_KEY and GEMINI_MODEL set in the terminal (same as ai_check.py).
One incident uses up to 4 AI calls. The free limit is 20 a day.
"""
import os
import time

import agent
import ai_client
import signalbridge as sb
import usage


def polite_sleep(seconds):
    print("  (waiting %d seconds to stay under the free limit of 5 AI calls a minute)" % seconds)
    time.sleep(seconds)


def main():
    if not (os.environ.get("GEMINI_API_KEY") and os.environ.get("GEMINI_MODEL")):
        print("Set GEMINI_API_KEY and GEMINI_MODEL in this terminal first (see ai_check.py).")
        return

    alerts = sb.load_json("alerts.json")
    incidents = []
    number = 201
    for key, group in sb.group_alerts(alerts).items():
        incidents.append(("INC-%d" % number, key, group))
        number += 1

    print("SignalBridge agent (practice project, made-up data)\n")
    for inc_id, key, group in incidents:
        print("%s  %-16s priority: %-6s alerts: %d" % (inc_id, key, sb.worst_priority(group), len(group)))

    choice = input("\nType an incident number (for example 201), or press Enter to quit: ").strip()
    selected = [i for i in incidents if i[0] == "INC-" + choice]
    if not selected:
        print("Goodbye.")
        return
    inc_id, key, group = selected[0]

    print("\nThe agent may use up to %d AI calls for this incident (free limit: 20 a day)." % agent.MAX_STEPS)
    if input("Continue? (y = yes, anything else = stop): ").strip().lower() != "y":
        print("Stopped. No AI call was made.")
        return

    print("\n== %s: %s ==\nAgent is working...\n" % (inc_id, key))
    result = agent.run_agent(group, ai_client.call_model, sleep=polite_sleep,
                             usage_fn=lambda: dict(ai_client.last_usage))

    print("What the agent did:")
    print(agent.format_trace(result["trace"]))
    print("\nSummary (source: %s):\n%s" % (result["source"], result["text"]))
    for problem in result["problems"]:
        print("  Note: %s" % problem)
    print("\nAI calls used: %d. Tokens: %d in, %d out." % (
        result["calls"], result["tokens"]["input"], result["tokens"]["output"]))

    answer = input("\nApprove the suggested step? (y = approve, n = reject, m = need more info): ").strip().lower()
    decisions = {"y": "APPROVED", "n": "REJECTED", "m": "MORE INFO REQUESTED"}
    decision = decisions.get(answer, "NO DECISION")
    sb.write_audit(inc_id, decision)
    agent.write_agent_trace(inc_id, result["trace"])
    usage.write_usage(inc_id, "agent", result["calls"], result["tokens"]["input"],
                      result["tokens"]["output"], result["source"])
    print("\nRecorded: %s (nothing real was changed; this is a demo)." % decision)


if __name__ == "__main__":
    main()