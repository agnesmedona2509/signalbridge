# SignalBridge

SignalBridge is a practice project: a small incident-insight assistant. It reads monitoring alerts, groups related ones into incidents, suggests a priority, finds a matching runbook, writes a short summary with a citation, and asks a person to approve or reject before anything is recorded.

**All data is made up.** The alerts, runbooks and past incidents are invented for learning. No real company, customer or employer data is used.

**How it was built:** step by step: I set up the tools, ran and tested every file on my own computer, and reviewed each result before moving on.

**Try the demo:** [open the demo page](https://agnesmedona2509.github.io/signalbridge/). It runs only in your browser, on made-up data. The API, database, login and server checks are not running there. They are in this repository.

## Status

Version 8 of 8.

| Version | What it adds | Status |
|---|---|---|
| 0 | Rules engine, grouping, runbook search, template summary, human approval, audit log | Done |
| 1 | AI-written summary with an output checker and a safe fallback | Done |
| 2 | AI agent with three read-only tools, a step limit and retries | Done |
| 3 | SQLite database and a small web API with safe approvals | Done |
| 4 | Roles and tokens, request limits, timeouts, monitoring log, cost report | Done |
| 5 | One-command launcher (`start.py`), `.gitignore` and requirements file | Done |
| 6 | Architecture write-up and trade-offs (see ARCHITECTURE.md) | Done |
| 7 | Takes in new alerts through the API, and marks alerts no rule covers as "unknown" | Done |
| 8 | A web page to read incidents and approve or reject | Done |

## Quick start

You need Python 3.9 or newer. Nothing else is installed: only the standard library is used.

```
python start.py
```

This checks Python and the project files, runs all the tests, and only then starts the API. If a test fails, it stops and names the failing test. On the first start it creates two demo users and shows their tokens once, so copy them somewhere private. Use `python start.py --check` to check and test without starting the server.

## What it does

1. **Priority rules:** each alert is rated low, medium or high from its numbers (for example, error rate above 5%). If no rule covers it, it is marked "unknown" and a person must judge it.
2. **Grouping:** alerts that depend on each other are grouped into one incident (for example, `checkout-api` depends on `payments-db`).
3. **Runbook search:** keyword matching finds the most relevant runbook and a similar past incident.
4. **Summary:** a template summary always works. If an AI key is set, an AI summary is used, but only if it passes the checks below.
5. **Human decision:** a person approves, rejects or asks for more information. Every decision is recorded.

## How the AI is kept safe

- **Untrusted text is separated.** Alert text is put in its own labelled box and the AI is told never to follow instructions found inside it (prompt-injection defence).
- **Output is checked.** A summary is rejected if it has no citation, invents numbers, is missing its structure, cites an unknown id, or is too long. The template summary is used instead.
- **The agent is limited.** It has three read-only tools, a hard limit of 4 AI calls per run, repeat detection, an input length cap, and refuses unknown tools.
- **Retries are careful.** Temporary server errors (500, 502, 503, 504) are retried up to 3 tries. Rate-limit (429) and bad-request (400) errors are never retried.
- **Every agent run is traced** to `agent_trace.csv` so the steps can be reviewed.
- **The API key is never stored in the project.** It is read from an environment variable only.

- ## Database (Version 3)

`store.py` uses SQLite, which is built into Python.

- Tables: `runbooks`, `past_incidents`, `incidents`, `alerts`, `decisions`, and `users` (Version 4).
- The database enforces its own rules: `CHECK`, `UNIQUE` and `FOREIGN KEY` constraints, plus an index on alerts.
- All values go through `?` placeholders, so SQL injection text is treated as plain data.
- A decision and the incident's new status are saved in one transaction: both happen or neither does.
- An **idempotency key** makes approvals safe to repeat. Sending the same approval twice saves it once.
- Older database files are upgraded automatically (a "migration" tracked with `PRAGMA user_version`), and existing data is kept.

## Web API (Versions 3 and 4)

`api.py` uses only the Python standard library. Everything except `/health` and the web page needs a token: `Authorization: Bearer <token>`.

| Request | Who | What it does |
|---|---|---|
| `GET /health` | anyone | Is the service alive? |
| `GET /` | anyone | The web page. It holds no incident data |
| `GET /me` | any user | Your own name and role |
| `GET /metrics` | any user | Request counts by status code |
| `GET /incidents` | any user | List incidents |
| `GET /incidents/INC-201` | any user | One incident with alerts, runbook, similar past incident and summary |
| `GET /incidents/INC-201/decisions` | any user | Saved decisions, with who made each one |
| `POST /incidents/INC-201/decision` | approver only | Save a decision (`approve`, `reject` or `more_info`). Needs an `Idempotency-Key` header |
| `POST /alerts` | sender only | Take in one new alert. It joins an undecided incident for its service or opens a new one. Needs an `Idempotency-Key` header |

Status codes used: 200, 201, 400, 401, 403, 404, 405, 409, 413, 422, 429, 500, 503.

## Web page (Version 8)

Start the API, open `http://127.0.0.1:8765/` in a browser and sign in with a token. In a GitHub Codespace, use the Ports tab and keep the port **private**.

- **The server decides, not the page.** The page hides the buttons from a viewer, but the API also refuses a viewer's decision with `403`.
- **Alert text cannot run as code.** It is shown as plain text only, and a Content-Security-Policy lets the browser run only the project's own script.
- **The token stays in the tab's memory.** It is never saved or put in an address. Reloading the page signs you out.
- **No approval of unseen evidence.** The page checks the incident again when you click. If it has changed, it shows the new version and asks you to read it first. A very small gap remains between that check and the save.

### Public demo page

The `docs` folder holds a demo of the web page for GitHub Pages. It has no server: `build_demo.py` runs the project's own rules on the made-up alerts once and saves the answers, and a small script (`docs/demo.js`) stands in for the API inside the browser. Decisions disappear when the page is reloaded. The demo shows how the page works. It does not prove the API's security, and SignalBridge itself is not deployed to a cloud.

After changing the page, the rules or the data, run `python build_demo.py`. A test fails if the demo is out of date.

## Security and reliability (Version 4)

- **Roles:** a `viewer` can read; only an `approver` can approve or reject. Each decision records who made it.
- **Tokens:** random, 192 bits, shown once when created. Only a SHA-256 hash is stored, so the database file does not contain working tokens. Create users with `python manage_users.py add <name> <viewer|approver>`.
- **Brute-force protection:** too many wrong tokens from one computer locks it out for a minute, even for a right token.
- **Request limit:** 60 requests per user per minute (`429` with a `Retry-After` header).
- **Timeouts:** a connection that stays silent for 10 seconds is closed, and each connection has its own thread, so one slow visitor cannot block the others.
- **Monitoring log:** `api_log.jsonl` has one line per request (time, method, route, status, milliseconds, user). It never contains tokens, request bodies or raw addresses.
- **Safe errors:** unexpected failures give a short "internal error"; a busy database gives `503` with a retry hint. Inner details are never shown to the caller.
- **Local only:** the API listens on `127.0.0.1`, validates every input and limits the request size.
- **Cost report:** each agent run records its AI calls and tokens in `usage_log.csv`; `python cost_report.py` shows cost per task. The prices in that file are **examples**, not real prices, and the free tier costs nothing.

## Files

| File | Purpose |
|---|---|
| `alerts.json`, `runbooks.json`, `past_incidents.json` | Made-up input data |
| `signalbridge.py` | Rules engine, grouping, runbook search, template summary, audit log |
| `ai_client.py` | Calls the AI service, with retries |
| `ai_check.py` | One-off check that the AI connection works |
| `ai_summary.py` | Builds the AI prompt and checks the AI answer |
| `agent.py` | The AI agent loop and its three tools |
| `run_agent.py` | Interactive program for the agent, with human approval and a usage log |
| `store.py` | SQLite database, users and tokens |
| `api.py` | Web API with roles, limits, timeouts and the monitoring log |
| `manage_users.py` | Create and list users |
| `page.html`, `page.css`, `page.js` | The web page: layout, style and behaviour |
| `build_demo.py`, `docs/` | Builds and holds the public demo page (browser only, no server) |
| `api_demo.py` | Guided tour of the API (temporary database, no AI calls) |
| `usage.py`, `cost_report.py` | Usage log and cost-per-task report |
| `start.py` | One command that checks, tests and starts the API |
| `requirements.txt`, `Dockerfile` | Says nothing needs installing; packages the project so its tests can run in a container |
| `.gitignore` | Keeps local data, logs and secrets out of the repository |
| `test_*.py` | Automated tests |
| `hello.py`, `read_alerts.py`, `priority.py`, `group_incidents.py` | Early practice scripts |
| `ARCHITECTURE.md`, `CLOUD_DESIGN.md`, `NETWORK_SECURITY.md` | Write-ups: trade-offs, a cloud design on paper, and a network and security review |

## How to run

You need Python 3. There is nothing to install: only the standard library is used.

```
python start.py             # check, test, then start the API (recommended)
python start.py --check     # check and test only
python -m unittest          # run all 197 tests (no AI key needed)
python signalbridge.py      # run the rules engine and approval flow
python api_demo.py          # guided tour of the web API
python cost_report.py --sample   # example cost report with made-up numbers
python api.py               # start the API directly (shows two tokens once, on first start)
```

Press `Ctrl + C` to stop the API. Keep tokens private and never commit them.

**Optional: use a real AI.** Set these environment variables in your terminal, then run `python run_agent.py`:

```
GEMINI_API_KEY   your own key (never put it in a file or commit it)
GEMINI_MODEL     the model name you want to use
```

Free-tier AI services may use what you send, so only send made-up data. Free tiers also have small daily limits, so the tests use a fake AI.

## Tests

197 automated tests, all passing. They cover the rules, taking in new alerts, grouping, summary checks, prompt-injection cases, the agent's limits, retry behaviour, database rules and upgrades, safe approvals, roles and tokens, lockouts, rate limits, timeouts, the monitoring log, safe errors, the cost report, the launcher and how the web page is served. Clicking through the page is checked by hand, not by these tests. Tests use a fake AI, so they cost nothing and need no key.

## Limits

- Practice project with made-up data only.
- Matching uses keywords, not meaning, so similar wording with different words can be missed.
- The API is for local use. It has no HTTPS, so do not expose it to a network. New alerts have only been tested with made-up data, not with a real monitoring tool. There is no way yet to remove or rotate a user's token (you can only add users).
- Request limits and lockouts are kept in memory, so they reset when the server restarts.
- SQLite and a single process are fine for learning but are not designed for heavy traffic.
- Docker: a Dockerfile is included. I built the image and ran the 156 tests that existed at the time and `python api_demo.py` inside it, in a GitHub Codespace. The API listens only on 127.0.0.1, so it cannot be reached from outside a container. I did not run the API as a cloud service or publish the image.
- Tested on Python 3.12 (inside the container), 3.13 and 3.15 only. Other versions are untested.
- The AI can still be wrong. The checks reduce risk but do not remove it, which is why a person approves every result.
- Files such as `signalbridge.db`, `audit_log.csv`, `agent_trace.csv`, `usage_log.csv` and `api_log.jsonl` are created when you run the programs and are not part of the repository.

## Roadmap

All eight versions are done, and a tested Dockerfile is included. Optional later: tidy the harmless "unclosed socket" warnings that some tests print.
