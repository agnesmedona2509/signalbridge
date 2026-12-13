# Network and security review

SignalBridge is a practice project with made-up data. This review explains where its network boundaries are, which threats the code already reduces, and which rules I would add if it ever ran on a network. It is a written review. It is not a penetration test, and nothing here was tested on a real network beyond my own computer and a container.

## 1. What is being protected

- Incident data (made up), including approval decisions and the audit log.
- User tokens, which give access to the API.
- The AI service key, which is never stored in the project.

## 2. Network boundaries today

| Layer | Today | Why it matters |
|---|---|---|
| Address | 127.0.0.1 only | Other computers cannot reach the API. |
| Port | 8765 | One port to watch. |
| Encryption | None (plain HTTP) | Fine on one computer. Not fine across a network. |
| Sign-in | Bearer token, role viewer or approver | Every request says who is asking and what they may do. |
| Outbound | Only to the AI service, with approved text | No other outgoing connection is needed. |

## 3. Threats and what reduces them today

| Threat | What reduces it today | Gap |
|---|---|---|
| Guessing a token | Random 192-bit tokens, only a SHA-256 hash is stored, lockout after 10 wrong tokens per computer per minute | Lockouts are kept in memory and reset on restart. |
| A viewer approving an incident | Roles: a viewer who tries to approve gets 403 | No way yet to remove or rotate a token. |
| Flooding the API | 60 requests per user per minute (then 429), 10 second connection timeout | No protection at network level. |
| Tokens leaking through logs | The monitoring log records time, method, route, status and user, never tokens or request bodies; a test checks this | A person can still paste a token somewhere. |
| Prompt injection (alert text that tries to give the AI orders) | Alert text is treated as data; the answer checker rejects missing citations and invented numbers; the agent has three read-only tools and a limit of four AI calls; a person approves every result | The AI can still be wrong. |
| Bad input reaching the database | Queries use ? placeholders, never text joined into SQL | Keyword matching only; no deeper input checks. |
| Someone reading traffic | Nothing yet | HTTPS is needed before any network use. |
| The AI key leaking | The key is read from an environment variable; .gitignore and .dockerignore keep key files out | Depends on the person not pasting it into chat or screenshots. |

## 4. Rules I would use if it moved to a network

This matches the design in CLOUD_DESIGN.md. The idea is default deny: everything is blocked unless a rule allows it.

| From | To | Port | Rule | Why |
|---|---|---|---|---|
| Internet | Gateway | 443 | Allow | HTTPS only. The gateway checks sign-in. |
| Internet | App container | any | Deny | Only the gateway may talk to the app. |
| Gateway | App container | 8765 | Allow | The one path to the app. |
| App container | Managed database | database port | Allow | The app stores incidents. |
| Anything else | Database | any | Deny | The database has no public address. |
| App container | AI service | 443 | Allow, outbound only | Only approved text is sent. |
| Everything else | Everything else | any | Deny | Default deny. |

In Azure these rules are network security groups. In AWS they are security groups.

## 5. Basics used in this review

- **IP address and port:** the address finds the computer. The port finds the program on it.
- **127.0.0.1 and 0.0.0.0:** 127.0.0.1 means "this computer only". 0.0.0.0 means "every network connection". Inside a container, 127.0.0.1 means the container itself. That is why the API cannot be reached from outside a container as it is today.
- **HTTP and HTTPS:** HTTPS encrypts traffic with a certificate. The gateway would end HTTPS, so the app does not handle certificates.
- **DNS:** turns a name into an address. The public name would point only to the gateway.
- **Firewall or security group:** a list of allow rules with a default deny.
- **Authentication and authorisation:** authentication asks who you are. Authorisation asks what you may do. SignalBridge does both: a token, then a role.

## 6. Checks I would run next

- Make the address configurable, publish the container port, and show that a request without a token gets 401 from outside the container.
- Add a way to remove and rotate tokens.
- Put the API behind a gateway that ends HTTPS, and test a request through it.

## 7. What is not proven

- No penetration test and no review by a security specialist.
- No real network, firewall or certificate was set up.
- The rules in section 4 are a design, not a tested setup.
  
