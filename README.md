# SignalBridge

SignalBridge is a practice project: a small incident-insight assistant. It reads monitoring alerts, groups related ones into incidents, suggests a priority, finds a matching runbook, writes a short summary with a citation, and asks a person to approve or reject before anything is recorded.

**All data is made up.** The alerts, runbooks and past incidents are invented for learning. No real company, customer or employer data is used.

## Status

Version 3 of 6.

| Version | What it adds | Status |
|---|---|---|
| 0 | Rules engine, grouping, runbook search, template summary, human approval, audit log | Done |
| 1 | AI-written summary with an output checker and a safe fallback | Done |
| 2 | AI agent with three read-only tools, a step limit and retries | Done |
| 3 | SQLite database and a small web API with safe approvals | Done |
| 4 | Security, reliability and cost controls | Planned |
| 5 | Packaging and deployment | Planned |
| 6 | Architecture write-up and trade-offs | Planned |

## What it does

1. **Priority rules:** each alert is rated low, medium or high from its numbers (for example, error rate above 5%).
2. **Grouping:** alerts that depend on each other are grouped into one incident (for example, `checkout-api` depends on `payments-db`).
3. **Runbook search:** keyword matching finds the most relevant runbook and a similar past incident.
4. **Summary:** a template summary
