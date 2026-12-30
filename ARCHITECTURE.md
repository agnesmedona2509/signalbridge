# SignalBridge: architecture, trade-offs and launch decision

SignalBridge is a practice project with made-up data. It was built and tested step by step by its author. It is not a production system and has no real users.
## How one incident flows

```text
Alert (untrusted text, from a file or sent to the API)
  |
Rules: priority and grouping
  |
Evidence: keyword runbook search
  |
Draft: template summary (AI summary only if a key is set)
  |
Checker: rejects a bad AI answer, the template is used instead
  |
Person: approves, rejects or asks for more information
  |
Web API (token and role) -> Database (one transaction) -> audit log
```

Rules decide first, the AI only drafts, and a person decides last.

## Parts

| Part | Files | Job |
| --- | --- | --- |
| Input data | `alerts.json`, `runbooks.json`, `past_incidents.json` | Made-up alerts and the knowledge to search |
| Rules engine | `signalbridge.py` | Priority, grouping, runbook match, template summary, audit log |
| AI layer | `ai_client.py`, `ai_summary.py`, `ai_check.py` | Calls the AI with retries, keeps alert text in a separate box, checks every answer |
| Agent | `agent.py`, `run_agent.py` | Picks one of three read-only tools per step, at most 4 AI calls, every step traced |
| Storage | `store.py` | SQLite database, constraints, upgrades, idempotency keys |
| Web API | `api.py` | 127.0.0.1 only: tokens, roles, lockouts, limits, timeouts, monitoring log |
| Web page | `page.html`, `page.css`, `page.js` | Shows incidents and evidence, sends the decision to the API |
| Operations | `start.py`, `manage_users.py`, `usage.py`, `cost_report.py` | One-command start, users, AI usage log, cost per task |

## Trust boundaries

- Untrusted: alert text, AI output and every API request.
- Trusted: the rules and checker code, the database constraints and the approver's decision.
- Only made-up data is ever sent to the AI. The API key is kept outside the project folder.

## Key trade-offs

| Decision | Chosen | Why | What it costs |
| --- | --- | --- | --- |
| Priority and grouping | Rules, not AI | Predictable, testable and free | Misses anything not written down |
| Summary source | AI with a checker, template as fallback | A real 503 from the AI service was handled safely | The template is plainer, and the checker can reject a good answer |
| Agent protocol | JSON text protocol with limits in code | Unknown tools refused, at most 4 AI calls, repeats not re-run | More parsing code, and the AI can answer in the wrong shape |
| One call or an agent | Both kept | The agent is more flexible | About 4 times more input, and slower |
| Free-tier AI limits | 13 second pause and a fake AI in tests | Free tier allows 5 calls a minute and 20 a day | Slow runs, 20 AI runs a day at most |
| Web server | Python standard library | Nothing to install on a locked-down laptop | Routing, limits and logging written by hand |
| Web page | Plain HTML and JavaScript, token kept in memory only | Nothing to install, and no saved token to steal | Reloading the page signs you out |
| Storage | SQLite | Built in, real constraints and transactions | One process, not for heavy traffic |
| Repeated approvals | Idempotency key in one transaction | The same approval sent twice is saved once | Clients must send a key |
| Authentication | Random tokens stored as hashes, three roles (viewer, approver, sender) | Safe to store and simple to explain | No token removal or rotation yet, no HTTPS |
| Request limits | In memory | No extra service to run | Reset on restart, one server only |
| Deployment | A launcher script and a Dockerfile | Simple to start, and the tests can run in a container | Container tested in a Codespace only, never in a cloud |
| Alerts no rule covers | Marked "unknown", no runbook guessed | A wrong "low" could hide a real problem | More work for a person |
| Who decides | A person always approves | The AI can be wrong | Slower, and needs a person |

Measured: one AI summary used 443 tokens in and 138 out. One agent run used 1,804 in and 204 out, about 4 times more input.

## Launch decision

SignalBridge is fine as a learning and portfolio project. It is not ready for real incident work. These gates would have to pass first.

| Gate | Today | Needed before real use |
| --- | --- | --- |
| Transport and identity | Plain HTTP on 127.0.0.1, random tokens | HTTPS, a real sign-in system, token expiry and removal |
| Request limits | In memory, one server | Shared, persistent limits |
| Database | One SQLite file, no backups | A managed database with backups and a restore test |
| Monitoring | A local log and a metrics page | Central logs, alerts and an on-call owner |
| AI accuracy | Checker rules and unit tests only | A labelled set of real past incidents and a measured error rate |
| Data privacy | Only made-up data goes to the AI | A privacy and security review before any real data leaves the company |
| Cost | Measured per task with example prices | Real prices, a monthly budget and a spending alert |
| Ownership | None | Named owners for the service, the runbooks and the AI settings |

Current proof: 191 automated tests pass, including prompt-injection and security tests. They show the code does what it was written to do. They do not show that the AI is right on real incidents.

## What this project does not claim

- No real users, no production use and no measured savings or results.
- No employer data of any kind. Every alert, runbook and incident is made up.
- Not a claim of expertise in every technology it touches. It is a learning project.
