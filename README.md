# SignalBridge (practice project)

An incident-insight assistant. It groups alerts into incidents, sets a priority, finds the matching runbook and drafts a short summary with its source. **A person approves or rejects every suggested step.** All data is made up. No employer or customer data is used.

**Status:** Version 0 (rules and keyword search, no AI model yet). Version 1 will add an AI-written summary. Version 2 will add security checks, cost per task and deployment.

**How it was built:** with AI assistance (Claude). I set up Python, VS Code and GitHub myself on my own laptop. I typed and ran the first scripts (reading alerts, setting priority, grouping incidents), ran the program and its 10 tests, and published the project to GitHub. I am extending it in Version 1 and learning how each part works.

## The problem
When something breaks, a service owner gets many alerts from different tools and has to work out what is related, how urgent it is and what to do first.

## How it works

```mermaid
flowchart LR
    A[Sample alerts] --> B[Group into incidents]
    B --> C[Rules engine: priority]
    B --> D[Runbook search]
    C --> E[Draft summary]
    D --> E
    E --> F[Human review: approve or reject]
    F --> G[Audit log]
```

1. Alerts come from sample data (`alerts.json`).
2. Related alerts become one incident, using a service-dependency map.
3. Simple if-then rules set the priority: low, medium or high.
4. The best matching runbook and past incident are found by keywords.
5. A short summary is drafted with its source. (An AI model writes this in Version 1.)
6. A person approves, rejects or asks for more information. Every decision is written to an audit log.

## Safety rules
- Sample data only.
- The tool suggests. A person decides. Nothing real is changed.
- Every decision is logged.

## Run it
```
python signalbridge.py
python -m unittest -v
```
Needs Python 3 only. No other packages.

## Tests
10 automated tests cover the priority rules, the grouping, the runbook search and the source citation. All 10 pass.

## What I learned
- A rule is an "if this, then that" check. My program uses rules to decide if an alert is low, medium or high priority.
- Many alerts can be one problem. The program connects related alerts (for example `checkout-api` and `payments-db`) into one incident.

## Limits (honest)
- Keyword search misses meaning. Version 1 will use meaning-based retrieval.
- The rules are simple and fixed.
- The summary is a template, not AI-written.

## Next
- Version 1: an AI-written summary that cites its runbook, with tests for wrong answers and prompt injection.
- Version 2: cost per task, monitoring, a launch decision and deployment.
