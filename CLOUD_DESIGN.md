# SignalBridge: cloud architecture design

This is a design on paper for running SignalBridge as a small internal service in the cloud. Nothing here has been deployed, no cost has been measured, and SignalBridge itself uses made-up data. It shows how the parts, risks and costs would be reasoned through, and it can be reviewed and challenged.

## Scope and assumptions

| Assumption | Value used for the design | Why |
| --- | --- | --- |
| Users | A small internal team of on-call engineers and approvers | Keeps the design simple and honest |
| Availability goal | Business-hours service, recovery inside one working day | Avoids over-building a practice project |
| Data | Incident and decision records, no customer data | Reduces privacy exposure |
| AI model | A managed model service, only approved data sent | The checker and template fallback stay in place |
| Exposure | Internal network only, reached through company sign-in | The current API has no HTTPS or real sign-in |

Each part is mapped to both an Azure and an AWS service, so the design does not depend on one vendor.

## Target architecture

```text
Browser (company network)
   |  HTTPS
Gateway: HTTPS + sign-in check
   |
App container: API, rules, checker  ----> AI service (approved data only)
   |
   +--> Database (managed, backed up)
   +--> Secrets vault (keys, never in files)
   +--> Monitoring (logs and alerts, no tokens or alert text)
```

Only the gateway is reachable. The app, database, secrets vault and monitoring sit in a private network with no public address. The checker still inspects every AI answer.

## Service mapping

Service names are written from general knowledge and change over time. Check them on the vendor's official pages before real use.

| SignalBridge part | Azure option | AWS option | Why a managed service |
| --- | --- | --- | --- |
| Private network | Virtual Network with private endpoints | VPC with private subnets and endpoints | Keeps the app and data off the public internet |
| Gateway, HTTPS | Application Gateway with web firewall | Application Load Balancer with web firewall | One public door, HTTPS and filtering in one place |
| Sign-in | Microsoft Entra ID | IAM Identity Center | Replaces hand-made tokens with company identity and roles |
| App container | Container Apps | ECS on Fargate | Runs the Docker image without managing servers |
| Image storage | Container Registry | ECR | Keeps the built image versioned and scannable |
| Database | Database for PostgreSQL, flexible server | RDS for PostgreSQL | Replaces the SQLite file with backups and failover |
| Secrets | Key Vault | Secrets Manager | The AI key is never in a file or the image |
| Monitoring and alerts | Azure Monitor with Log Analytics | CloudWatch | Central logs, metrics and alerts |
| AI model | A managed model service allowed by company policy | A managed model service allowed by company policy | Data handling and cost under one agreement |
| Build and deploy | GitHub Actions | GitHub Actions | Runs the 156 tests before every release |

What would change in the code when moving to the cloud:

1. SQLite becomes PostgreSQL, so `store.py` needs a database adapter and the same tests run against both.
2. The hand-made token login is replaced by company sign-in, but the viewer and approver roles stay.
3. Request limits and lockouts move out of memory into the gateway or a shared store.
4. The API key is read from the secrets vault instead of a laptop's environment.

## Network, identity and security

| Area | Today | In the cloud design |
| --- | --- | --- |
| Traffic | Plain HTTP on one computer | HTTPS at the gateway; the app and database have no public address |
| Who may sign in | Random tokens made by a script | Company sign-in; people are removed in one place |
| What a user may do | Viewer and approver roles | The same two roles, assigned through company groups |
| Secrets | Environment variable on one computer | A secrets vault, read at start, rotatable |
| Least privilege | One person runs everything | The app can read its own secret and database and nothing else |
| Data sent to the AI | Made-up data only | Only fields approved by a privacy review |
| Release safety | Tests run by hand | Tests run automatically before each release |

Principles: nothing is trusted by default; each part gets only the access it needs; secrets are never in code, images, logs or screenshots; a person makes the final decision and every decision records who made it.

Open question for a real review: which fields may reach the AI service, and who signs that off.

## Data and backups

| Topic | Design choice | Reason |
| --- | --- | --- |
| Database | Managed PostgreSQL in the private network | Backups, patching and failover handled by the platform |
| Backups | Daily backups plus point-in-time recovery | Restore to just before a mistake |
| Restore test | A scheduled test restore into a separate environment | A backup never restored is not proven |
| Migrations | The version-number approach already used in `store.py` | The upgrade path is already tested |
| Idempotency keys | Kept, stored in the same transaction as the decision | The same approval sent twice is saved once |
| Sensitive data | No customer data; alert text reviewed before it is stored | Keeps privacy exposure small |

The 156 tests already run against SQLite. The migration work is to run them against PostgreSQL and fix differences, such as row ordering, which caused a real bug in Version 3. Multi-region replication is not designed, because the assumed availability goal does not need it.

## Reliability and recovery

| What fails | What the design does |
| --- | --- |
| One app container stops | The platform starts a replacement; two copies run at all times |
| The AI service is slow or down | Retries only temporary errors, then the template summary is used |
| The AI gives a bad answer | The checker rejects it and the template is used |
| The database fails | Failover to a standby copy, or restore from backup |
| A bad release | Tests block it; if one gets through, roll back to the previous image |
| Too many requests or guessed tokens | Limits and lockouts at the gateway |
| A person approves by mistake | The decision is recorded with who made it; a later conflicting decision is refused with 409 |

Recovery targets are assumptions to be agreed with a service owner: back in service within one working day after a major failure, and at most a few minutes of decision records lost. The AI is the one dependency the service can run without.

## Monitoring and operations

| What is watched | Signal | Who acts |
| --- | --- | --- |
| Availability | Health check every minute | On-call engineer |
| Errors | Share of requests with status 500 or 503 | On-call engineer |
| Slowness | Time to answer, by route | Service owner |
| Security | Spikes in 401, 403 and 429 | Security contact |
| AI behaviour | Share of AI summaries rejected by the checker | Service owner |
| AI cost | Calls and tokens per task, from the usage log | Service owner |
| Database | Storage, connections, backup success | On-call engineer |

Alert thresholds are not set here; they must be agreed after real traffic is measured. Roles, not names: a service owner, an on-call engineer, approvers kept current through company groups, and security and privacy contacts who sign off what data reaches the AI.

## Cost

This section gives no prices on purpose. Prices change by region, contract and date. Use the official calculators: the [Azure pricing calculator](https://learn.microsoft.com/azure/cost-management-billing/costs/pricing-calculator) and the [AWS Pricing Calculator](https://aws.amazon.com/aws-cost-management/aws-pricing-calculator/faqs).

| Cost driver | What makes it grow | How to control it |
| --- | --- | --- |
| App containers | Number of copies and their size | Start with two small copies; scale on measured load |
| Database | Size, backup period, standby copy | Right-size after measuring; set backup retention |
| Gateway and firewall | Hours running and data passing through | Share one gateway across internal services if policy allows |
| Monitoring | Volume of logs kept | Log routes and counts, not bodies; set retention |
| AI calls | Tokens per incident times incidents per day | Use the single-call summary by default; keep the 4-call cap on the agent |
| Idle environments | Test copies left running | Shut down test environments after use |

AI cost, from measured numbers: one AI summary used 443 tokens in and 138 out, and one agent run used 1,804 in and 204 out. For illustration only, at an assumed 50 incidents a day, that is 22,150 tokens in and 6,900 out a day with single summaries, against 90,200 in and 10,200 out with the agent. The volume is an assumption; the per-incident numbers were measured.

## Trade-offs and alternatives

| Decision | Chosen | Rejected | What it costs |
| --- | --- | --- | --- |
| How the app runs | Containers on a managed container service | Virtual machines; Kubernetes | Less control than virtual machines |
| Database | Managed PostgreSQL | Keep SQLite; PostgreSQL on a virtual machine | A monthly cost and a migration to test |
| Sign-in | Company identity service | Keep the hand-made tokens | Dependence on the identity service |
| Cloud vendor | Either, decided by company standard | One vendor chosen up front | Two sets of names to keep current |
| AI model | Managed model service under company policy | Self-hosted model | Less control over model changes |
| AI role | Drafts only, behind a checker, with a template fallback | AI decides or acts alone | Slower, and needs an approver |
| Availability | Two app copies in one region | Multiple regions | A regional outage means downtime |
| Release | Automatic tests before each release, with rollback | Manual releases | Time to build the pipeline |

The main tension is control against effort. Managed services remove work and risk for a small team but add a recurring cost and reduce control.

## Rollout and risks

1. **Container:** package the app in a Docker image and run the 156 tests inside it.
2. **Cloud workspace:** run the container with test data only; no secret in the image.
3. **Managed database:** move to PostgreSQL and run the same tests against both.
4. **Sign-in and secrets:** replace hand-made tokens with company sign-in; keep the AI key in the vault.
5. **Monitoring and budget:** switch on logs, alerts and a spending limit.
6. **Review:** security and privacy sign-off on what reaches the AI.
7. **Limited pilot:** a few approvers, AI off at first, with an accuracy check before turning it on.

| Risk | Response |
| --- | --- |
| Sensitive data reaches the AI service | Privacy review before any real data; allow-list of fields |
| AI summaries are wrong in ways the checker misses | Accuracy test on real past incidents; keep a person approving |
| Migration changes behaviour | Run the same tests on both databases |
| Cost grows without notice | Budget alert; review of tokens per incident |
| Nobody owns it after the pilot | Name the service owner and on-call before launch |

## What is not proven

This is a design. It has not been deployed, load-tested or reviewed by a security team, and its costs are not measured. SignalBridge itself runs only on one computer with made-up data.
