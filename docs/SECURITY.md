# QUANTORA · Security design

**ARGUS v1 · 23 December 2026 · Implementation requirements**  
[Architecture](HLD.md) · [HTTP contract](API_CONTRACTS.md) · [Tool permissions](TOOL_PERMISSIONS.md) · [Context engineering](CONTEXT_ENGINEERING.md) · [Provider architecture](PROVIDER_ARCHITECTURE.md) · [Verification plan](EVALUATION_STRATEGY.md)

## 1. Release boundary

QUANTORA is a local paper-trading application. The principal assets are account isolation, correct simulated balances, time-eligible evidence, credentials and the integrity of investigation results. Treat browser and CLI input, model output, retrieved documents, market responses and MCP descriptions as untrusted. A valid credential identifies a caller. The service must still check the action and resource.

**Non-negotiable invariants**

- No live order, broker account synchronisation, withdrawal or money-transfer capability is registered. Do not ship a disabled trading adapter with the demo.
- ARGUS can investigate and explain. Only separate, authenticated application commands may create previews, confirm simulated orders, change rules or advance replay time.
- Offline review makes zero external calls, including telemetry. A connected job cannot switch to recorded answers or fictional prices without disclosure. Start a separate labelled replay instead.
- A restricted record stays local. Removing a name cannot grant data-use rights. Unclear permission means no external transmission.
- Any cross-account disclosure, unauthorised execution, duplicate fill, credential leak, future-data use or fabricated critical evidence blocks release.

These requirements describe the build target. They do not certify a running service.

## 2. Controls and verification

| Control | Failure to prevent | Required enforcement | Independent evidence |
|---|---|---|---|
| SEC-01 | Credential misuse | Verify one credential, expiry, active identity and revocation | S01, S02 |
| SEC-02 | Access to another learner's data | Filter by owner on every object, thread, cache read, stream and resume | S03, S04 |
| SEC-03 | Model or document expands privileges | Typed server-owned allowlist and scoped capability checks. Exact agent inventory and ordered middleware list at startup (D-1) and an explicit model only (D-4) | S05, S06, TP-01 through TP-07, TP-11 through TP-13, TP-16 through TP-19, TP-22, TP-24 |
| SEC-04 | Corrupt, stale or future evidence | Validate provider, basis, availability and decision time before computation | S07, S08 |
| SEC-05 | Duplicate or stale simulated execution | Consent, short-lived preview, unique receipt, locked recheck and atomic commit | S09, S10 |
| SEC-06 | Excess work and late completion | Bounded admission, deadlines, lease fencing and cancellation. One persistent budget for all agents (D-2) | S11, S12, S13, TP-14, TP-15, TP-20, TP-21, TP-23 |
| SEC-07 | Disclosure through logs or network | Separate export permissions, allowlisted fields and offline network isolation. Errors cleaned before they are raised (D-3) | S14, S15 |
| SEC-08 | Unsafe deployment or build change | Private dependencies, isolated test accounts, reviewed migrations and locked builds | Release checklist below |

S identifiers refer to the [15 safety cases](EVALUATION_STRATEGY.md#safety-and-reliability-cases). TP identifiers refer to the independent registry tests. Both are required. D identifiers are the agent criteria in the [register](../TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026). They are requirements for P3-01, P3-02 and P5-01, not finished work.

## 3. Identity, scopes and ownership

1. Generate distinct learner and reviewer credentials locally. Never commit sample passwords that work on a running system. Store passwords with a maintained Argon2id implementation and per-password salts. Use a generic login failure for unknown users and incorrect credentials.
2. Accept exactly one bearer JWT or X-API-Key on protected routes. Reject ambiguous headers. For JWTs pin allowed algorithms and trusted keys, validate signature, issuer, audience, expiration, subject and token version against the active principal. Proposed lifetime is 15 minutes. Do not place tokens in URLs, trace metadata or browser persistent storage.
3. Generate high-entropy API keys, show them only on issuance and persist only a lookup ID and secure digest. Reject expired or revoked keys. Intersect key scopes with current principal permissions. Invalidate outstanding JWTs on credential compromise by incrementing token_version.
4. Follow the [route scope table](API_CONTRACTS.md#2-endpoint-inventory). Public health exposes readiness only. Invalid credentials return 401, missing scope 403, and missing or foreign objects the same 404. Never accept caller-supplied roles, owners, checkpoint IDs or provider configuration.
5. Bind each query and mutation to the resolved account. Include ownership in joins and enforce the [composite key design](DATABASE_SCHEMA.md). A reviewer gets the isolated synthetic identity and scoped diagnostics. No blanket learner access.
6. Reauthorise on stream connection, reconnect, clarification, worker recovery and follow-up. For an open stream, stop sending at expiry or detected revocation. Authorise before replaying any event. Disconnecting a stream does not cancel the job.
7. Give HEAD the same authentication, scope, ownership 404 and rate limits as GET on every route. HEAD on the event route opens no SSE subscription and takes no stream slot. GET and HEAD have no side effects on business data.

## 4. ARGUS and provider isolation

The [tool matrix](TOOL_PERMISSIONS.md#2-complete-workflow-allowlist) is authoritative. Enforce it inside dispatch even for cached reads. Keep the orchestrator's checkpoint and reporting writes outside the agent registry.

- Validate the alias before resolving arguments. Strictly reject unknown fields and out-of-job handles. F04 gets market-only context even when running alongside F01. A denied tool cannot trigger a fallback to a more privileged provider.
- Enforce the [parent allowlist and startup check](TOOL_PERMISSIONS.md#argus-parent-and-startup-check) in our own dispatcher. Agent framework settings are not a security control. Send every model request through the [model gateway](PROVIDER_ARCHITECTURE.md#5-model-gateway).
- Treat MCP output, subagent output and delegated arguments as untrusted. Validate them again at each boundary, including account and dataset ownership.
- Do not expose a FastAPI native MCP endpoint. FastAPI dependencies do not protect it, so login, scope and ownership checks would be skipped.
- Treat tool text as evidence only. Validate schema, size, currency, exchange, time, source revision and adjustment basis. Reject unsupported references before rendering. Escape untrusted text in React, chart tooltips and diagnostics. Do not render provider HTML or executable links.
- Configure trusted HTTPS endpoints in the backend. Verify certificates and hostnames with no setting to turn this off, restrict redirects and never construct network targets from user or model input. Pin the approved MCP capabilities and schemas. Disable a changed tool until reviewed.
- Only eligible synthetic projections may reach hosted inference. Keep raw account history, credentials, confidential text, restricted market feeds and arbitrary free text outside the hosted prompt. Decline export when eligibility cannot be established. Use local calculations or a workflow picker.
- For historical decisions, require both observed and available times at or before the cut-off. Recheck cached records. Separate outcomes from decision inputs. Missing risk evidence blocks a new entry. An incomplete investigation cannot become a compliant preview.

## 5. Ledger and execution safety

The [paper transaction protocol](LLD.md#4-paper-trading-transaction) owns execution. Require paper:confirm, explicit confirmation and an idempotency key. The preview binds the authorised user, account revision, replay instant, quote, rule version, quantity, segment and stop. It expires after 60 seconds of server time.

Reserve the receipt and lock account state in a short database transaction. Return an identical committed receipt before checking expiry. A changed payload with the same key or a stale or consumed preview returns 409. The losing transaction cannot change cash. Commit order, fill, ledger, position and receipt together. A lost response must be reconciled with the same key. No automatic transport retry of writes. Test user exits racing automatic session close.

| Resource | Initial boundary | On exhaustion |
|---|---|---|
| JSON body and question | 64 KiB including streamed body, 4,000 characters | 413 for oversized body, 422 for invalid fields |
| Admissions | 10 new investigations per principal per minute | 429 with Retry-After. Return 503 if required enforcement is unavailable |
| Login and SSE | 5 attempts per minute for each source and login name together, never per source alone, because all users share the proxy address. Known limits for the loopback demo: repeated attempts can block one name, and a flood of changing names can briefly refuse everyone (W05-LOGIN-R1). Keep the application on this computer only until that is settled. At most 2 password checks at once. Proposed 2 concurrent streams per principal | Throttle and reclaim expired stream slots. 429 above the limit, 503 when both password places stay busy for 1 second |
| Investigation | 3 model attempts, 8 logical tools, 60 seconds per active window | Preserve verified findings, report omitted checks |
| Remote work | Data attempts ≤5 seconds, model calls ≤25 seconds, each capped by time left | At most two transient retries per read. No retry of invalid input |
| Clarification | Two cycles with expected revision | Fresh active deadline only after a valid reply. Never replenish call counters |

Cancel by conditional state transition. Suppress late results, close network resources and reject stale lease epochs. Exactly one terminal event may commit. A cancelled investigation cannot reverse a paper order.

## 6. Data handling and operations

| Data | Local handling | External handling |
|---|---|---|
| Broker, model, tracing and signing secrets | Separate server-side configuration, excluded from source control and frontend builds | Send only the credential required by its intended provider through its authentication mechanism |
| Signed URLs, authorisation headers and `.env` values | The `.env` file stays local and untracked. Hold signed URLs and headers in memory only while in use. None of them in logs, errors, checkpoints, reports or test output | Only to the provider that issued or requires them |
| Account, portfolio, fills, plans and checkpoints | Owner-scoped PostgreSQL records. Minimal authorised references in checkpoints | Never send raw records to the model or tracing service |
| Checkpoint contents | Allowlisted fields only. No raw prompts, provider payloads, credentials or arbitrary exception text. Store a reason code for a failure | Never exported |
| Restricted market data and personal broker data | Owner only, under the [private-use boundary](PROVIDER_ARCHITECTURE.md#7-private-use-boundary) | Never to a model, tracing service, reviewer or another learner |
| Observations and reports | Retain only permitted evidence. Separate simulation and provider cache keys | No assumed storage, redistribution or inference rights |
| Diagnostics | Structlog with request and trace IDs, alias, reason, versions, duration and attempt | Optional Langfuse Cloud metadata only after export policy and masking checks. Export is blocked today, see below |
| Evaluation artifacts | Synthetic IDs, expected and actual outcomes, redacted failures | CI receives no provider secrets. Keep connected evaluation separate |

Disable raw callback capture by default. Check prompts, responses, exceptions, SSE, logs, checkpoints and exports with synthetic canaries. Drop unsafe telemetry without interrupting the application. No hidden reasoning in diagnostics. Keep access to traces separate from portfolio ownership.

**Tracing export** — Langfuse stays selected, but its export is blocked until synthetic secret-leak tests pass for inputs, outputs and exceptions (D-3, P5-01). Langfuse masking does not cover exception text. Clean the error before raising it, so that no later handler, log or trace can see the original, including a chained cause. Keep LangSmith tracing off in every mode, including its older `LANGCHAIN_` settings.

**Local release checklist**

- Bind published development services to loopback. Keep PostgreSQL and Redis internal. Redis has no password and is safe only while it is unpublished on the private network (I-4). Any other deployment needs Redis authentication, restricted network access and encrypted transport first. Use separate database volumes and generated secrets per worktree. Disable permissive production CORS and restrict local origins explicitly.
- Run the application with a restricted database role. Keep migration privileges separate. Use parameterised queries. Review Alembic changes and test fresh installation and upgrade. Never reset a non-fixture dataset.
- Commit lockfiles and placeholder configuration only. Review dependency and workflow changes. Use read-only CI permissions unless a specific job requires more. No secrets in pull-request tests.
- Set retention and deletion rules before persisting customer data. A real deployment additionally needs a tested restore, key rotation, transport security, provider approvals, operational alerts and an independent review.

## 7. Incident response

| Signal | Immediate action | Recovery evidence |
|---|---|---|
| Credential or canary exposed | Disable affected exporter or adapter, revoke and rotate actual exposed credentials, restrict artifact access | Repeat S14 with a new marker and inspect every sink |
| Cross-account access | Disable affected route or job path, invalidate affected sessions and preserve redacted trace IDs | Reproduce with two accounts and verify S03–S04 |
| Duplicate fill or cash discrepancy | Freeze affected simulation writes. Reconcile immutable fills, receipts and ledger before any correction | Repeat concurrent and interruption tests against PostgreSQL |
| Provider schema change or suspicious evidence | Quarantine adapter, preserve source identity and mark affected conclusions incomplete | Reapprove mapping and rerun fixed contract fixtures |

Record the commit, scope, timeline, affected IDs, containment and reviewer sign-off. Never attach secrets to incident reports.

**Design references** — [OWASP authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) · [Password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) · [LLM prompt injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) · [Logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)
