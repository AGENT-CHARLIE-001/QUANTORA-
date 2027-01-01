# QUANTORA · Low-level design

**ARGUS implementation contracts** · Design v1.0 · 23 December 2026  
**Status** Proposed engineering baseline. Examples specify expected behaviour. No code, benchmark or deployment is implied.

[High-level design](HLD.md) · [Product requirements](QUANTORA-PRD.md) · [Feature specifications and Q-001](QUANTORA-Feature-Specifications.md)

The feature specification governs product behaviour. This document assigns code ownership, defines transaction boundaries and closes gaps for a first implementation. Schema names, worker leases and the clarification route are proposed refinements. Preserve these contracts when generating OpenAPI and Alembic revisions.

## 1. Code boundaries

Use a single FastAPI composition root. Construct clients and pools at lifespan startup. Inject interfaces into services. Never share a mutable SQLAlchemy AsyncSession across concurrent tasks. Domain calculations take immutable inputs and have no network or clock side effects.

| Proposed path under backend/app | Public entry points | Constraint |
|---|---|---|
| core | settings, Principal, Clock, transaction factory, error mapping | No feature imports or secrets in repr |
| modules/access | authenticate, require_scope, resolve_owned | Identity comes from verified credentials |
| modules/market | resolve, instruments, candles, actions, quote, snapshot | Normalise time and basis before caching. instruments and candles serve the dashboard and read stored rows only |
| modules/analytics | reconstruct, sma, compare_groups, evaluate_rules | Pure functions with typed evidence inputs |
| modules/paper | preview, confirm, close_session, portfolio | Sole writer to paper accounts and ledger |
| modules/investigations | submit, claim, emit, finish, cancel, clarify | Owns job and report state transitions |
| agents | ARGUS parent, workflow subgraphs, state, registry, prompts | One Deep Agents parent over compiled LangGraph subgraphs. Read-only business tools, bounded calls |
| integrations | Model gateway, HTTPX, MCP, fixture and telemetry clients | Each implements a narrow port. No raw provider responses in graph state |
| cli | investigate, report, preview | Same API and authorisation as browser |
| frontend/src, from repository root | API client, investigation view, portfolio, paper ticket, chart | Use typed response contracts and an authenticated fetch stream |

**Dependency rule** — Routes call services. Services depend on domain functions and ports. Adapters implement ports. Domain modules must not import FastAPI, model clients or transport code. Validate incoming data with Pydantic v2 and reject extra fields on commands. Keep financial decisions outside prompts.

## 2. HTTP and event contracts

Prefix all routes with `/api/v1`. Accept a verified bearer JWT or scoped API key. Reject ambiguous credentials. Validate signature algorithm, issuer, audience, expiry and subject. Store only key digests and support revocation. Resolve the principal before object access. Account identity comes only from that authenticated context, never from a request field. Apply owner filters in every business read and write, including thread lookups. A reviewer accesses only the synthetic review account and authorised aggregate diagnostics.

The 15 routes below match [API contracts §2](API_CONTRACTS.md#2-endpoint-inventory), which decides any difference.

| Method and path | Operation | Success and important errors |
|---|---|---|
| POST /auth/token | Local login | 200 with a short-lived JWT. The same 401 for an unknown user or a bad password |
| POST /investigations | Question or explicit F01–F05 list, references, as_of and optional thread_id | 202 after committing a queued row, initial event and trace ID |
| GET /investigations/{id} | Scoped status or report | 200 with status, mode and limitations. 404 for absent or foreign |
| GET /investigations/{id}/events | Authenticated SSE, optional Last-Event-ID | 200 text/event-stream. Recheck ownership on reconnect |
| POST /investigations/{id}/cancel | Cooperatively stop work | 200 with current status. Terminal results are immutable |
| POST /investigations/{id}/clarify | Proposed extension. Reply with requested field and expected state revision | 202 if resumed, 409 if obsolete. Recheck thread ownership |
| GET /portfolio | Optional replay as_of | 200 with cash, marks and open positions. Unknown marks remain null |
| GET /trades | Symbol, segment, date range and cursor | 200 ordered by opened_at then trade_id, both descending. Bind cursor to principal and filters |
| POST /rules | Confirm typed rules with effective time | 201 new version. Reject edits that retroactively change prior checks |
| POST /paper/previews | Instrument, side, quantity, segment and entry stop | 200 with rule outcomes. Only a complete eligible order receives an executable ID |
| POST /paper/orders | Confirmed preview ID plus Idempotency-Key header | 201 receipt or exact prior receipt. 409 on conflict or stale preview |
| POST /paper/advance | Move the simulation clock forward with expected revision and Idempotency-Key header | 200 with closed and unresolved trades. 409 on a stale revision |
| GET /market/instruments | Optional symbol_prefix | 200 with the instruments of the account's dataset. 422 above 100 matches |
| GET /market/candles | Instrument, interval, session dates and optional as_of | 200 with one series of closed bars. 404 for an instrument that is not visible |
| GET /health | Minimal readiness response | 200 or 503 without credentials, configuration or stack details |

**Proposed scopes** — investigations:read, investigations:run, portfolio:read, rules:write, paper:preview, paper:confirm, paper:advance and diagnostics:read. No graph tool receives write scope. API keys cannot elevate themselves. Bind the CLI to the same principal as its key.

**Limits** — Cap JSON bodies at 64 KiB, including streamed bodies, and questions at 4,000 characters. Count 10 investigation submissions per principal per minute directly in Redis, in backend/app/core/limits.py. Add no other limiter. Apply a separate bounded stream connection limit. Reject unauthorised requests before starting provider work.

**Errors** — Use 401 for invalid credentials, 403 for insufficient scope or a principal without an account, 404 for absent or foreign records, 409 for a state conflict, 413 for body size, 422 for malformed fields, 429 with Retry-After for a quota and 503 for unavailable required services. A verified contradiction is a successful domain result.

```json
{
  "code": "PREVIEW_STALE",
  "message": "The replay price changed. Review a new preview before confirming.",
  "retryable": false,
  "trace_id": "tr_001"
}
```

**SSE** — Use authenticated fetch with AbortController. Never put tokens in URLs. Emit monotonically increasing per-investigation IDs, event type and JSON data. Use queued, workflow_started, tool_completed, finding, needs_clarification and terminal. Persist events before publishing. Send only safe progress and references. A terminal event carries the actual final status. Disconnect closes the stream, not the job. Reconnect from the last ID and deduplicate by ID. If the event window expired, fetch the report. Pause streaming on clarification.

### Dashboard market reads

[API contracts §8](API_CONTRACTS.md#8-market-data-for-the-dashboard) decides the wire format. P2-02 built the queries. No handler exists before P2-07. The [seed for these reads](#synthetic-candles-for-the-dashboard--p2-00-fix) is below.

- **Ownership.** P2-02 implements both queries in modules/market. P2-07 registers the handlers. The handler passes the authorised account, never an ID from the request. These functions return stored rows only and call no adapter, so a dashboard request cannot reach a provider.
- **Source policy.** One constant in modules/market names the source: provider fixture-a, mode offline_replay, basis comparable. Both queries filter on all three. When a second source is approved, map each dataset to one source there. Never choose by whichever rows exist.
- **Clock.** Read account_id, dataset_id and replay_at once and use those values for the checks, the query and the response. A clock advance during the request then cannot mix two instants. Bind times as datetime values, not as text, because PostgreSQL refuses some offsets that the contract accepts.

```sql
SELECT DISTINCT ON (o.observed_at)
       o.observation_id, o.observed_at, o.available_at, o.data
FROM observations o
WHERE o.dataset_id = :dataset AND o.instrument_id = :instrument
  AND o.provider = :provider AND o.mode = :mode AND o.kind = 'bar'
  AND o.interval_code = :interval AND o.basis = :basis
  AND o.observed_at >= :from_start AND o.observed_at < :after_to
  AND o.observed_at <= :as_of AND o.available_at <= :as_of
ORDER BY o.observed_at DESC, o.available_at DESC, o.source_revision COLLATE "C" DESC
LIMIT 1001;
```

- from_start is 00:00 in Asia/Kolkata on from_date. after_to is 00:00 on the day after to_date. Clamp both to the instant range of the contract, because the first and last dates have no such instant in UTC.
- Reverse the rows for the response. Row 1,001, or two 1d bars on one Asia/Kolkata date, means corrupt data: log the dataset and instrument and return the generic 500. Never choose one of the two. P2-02 tests both cases.
- ix_observations_as_of already serves this query: seven equal columns, then the two times in the order requested. No new index or migration. The visible-instrument check is an EXISTS on the same index for each instrument, ordered by symbol and instrument_id with COLLATE "C", with LIMIT 101 to detect too many.
- When no bar is in range, a second lookup without the date limits decides between series set and series null.
- Any query that wants a price must filter on kind. Once bars are stored, the newest observation is often not a quote. This applies to the paper service in P2-04.

## 3. Persistence and concurrent access

Use PostgreSQL foreign keys and server-side ownership filters. The application role can read every account and dataset, so a foreign key does not prove ownership. Each service checks that the account belongs to the principal, and that a quote or observation belongs to the dataset of that account, before it reads, stores or cites the row. Cross-account and cross-dataset tests are due in P2-01, P2-04 and P2-05.

Use UTC timestamptz for instants and Asia/Kolkata for session dates. Keep the simulation clock separate from the server clock used for deadlines. Monetary JSON uses decimal strings. Store money as NUMERIC(20,6) with explicit input precision validation and round half-up only for paise display. Use integer quantities and reject non-finite values.

| Logical relation | Key or invariant | Access path |
|---|---|---|
| principals, api_keys, accounts | Unique key digest, account owner, positive revision, nonnegative cash | owner_id and account_id |
| instruments, observations | Exchange plus instrument ID. Include source, mode, dataset revision, interval, time, adjustment basis and available_at | Composite identity plus descending bar time. Filter by available_at before selecting revisions |
| rule_versions, plan_snapshots | Immutable rules by account, version and effective time. Snapshot captures stop, rule version and decision time | account_id and effective_at |
| previews | Opaque ID, principal, account revision, quote ID, clock, rule version, expiry and consumed_at | Unique preview ID, expiry index |
| paper_orders, fills, ledger, positions | Unique order per consumed preview, unique provider execution ID within account and source, one live position per account/instrument/segment | Account, time and stable ID. Append-only ledger |
| command_receipts | Unique principal, operation and idempotency key. Store canonical request hash, status and response | Exact lookup before preview revalidation |
| threads, investigations | Owner-bound thread, job revision, deadline, lease owner, epoch and expiry | Partial index on runnable status and lease expiry |
| investigation_events, reports, evidence | Unique (investigation_id, sequence), one final report per job, source IDs unique inside report | Ordered replay and report lookup |
| graph checkpoints | Separate checkpointer tables, server-generated thread namespace by principal and investigation | Resolve authorised thread first. Never trust caller-supplied checkpoint IDs |

Use JSONB for versioned rule configuration, validated findings and metadata. Store report evidence snapshots only where permitted. For restricted observations preserve permitted references and explain unavailable replay. Financial records remain separate from graph checkpoints and Redis. Run schema migrations once before API workers start. Test upgrades from an empty database and the previous accepted revision.

**Cache contract** — Use one key namespace for all market data: `q:v1:market:{provider}:{mode}:{dataset_id}:{instrument_id}:{digest}`. The value of `REDIS_PREFIX` goes directly in front of `q:v1:` in every Redis key, as in [DATABASE_SCHEMA §5](DATABASE_SCHEMA.md#5-redis-and-migrations). Percent-encode each ID, so that a colon inside one cannot imitate another key. The digest is SHA-256 over canonical JSON of the dataset content_hash, exchange, kind, interval, adjustment basis, time range, effective as_of, source revision policy and, for data limited to one account, the account. Look up a key only after authorising the account and its dataset. Never share private keys across accounts. Offline replay needs no cache, because PostgreSQL holds the rows. No cache entry may supply future data. Cache expiry is a performance setting. A fresh cache hit still needs a source-time check. Disable caching where retention is unapproved. Use the authoritative simulated quote revision inside order transactions.

## 4. Paper trading transaction

Only simulated market fills are supported. A long entry opens one position. A sell closes the whole matching position. No scaling, partial exits, leverage, shorts or live broker mutations. Multiple historical fills in a seeded trade remain valid input to F01. In v1 simulated fills exclude fees and slippage.

**Preview** — Evaluate the same pure rules used on confirmation. Bind the user, account, instrument, side, segment, quantity, stop, quoted price and revision, replay instant, account and rule revisions, and a 60-second expiry on the server clock. The caller cannot submit a fill price. A planning stop never submits an automatic order.

**Confirmation protocol**

1. Verify identity, confirmation scope and explicit consent. Hash the canonical validated payload. Begin a short transaction, serialising identical keys with a unique receipt reservation. On an existing committed key, reject a different hash with 409 or return the original receipt before expiry checks.
2. Lock the account row using SELECT … FOR NO KEY UPDATE, then the scoped preview and position the same way, in that order. Immutable rule, plan and observation rows are read without a lock. All writers, including rule updates, replay advances and session close, take the account lock before changing its state and participate in the same account revision protocol. After acquiring the locks, re-read and revalidate the account revision and the preview. A confirmation that waited and finds the preview consumed rolls back its receipt reservation and returns 409 PREVIEW_CONSUMED.
3. Reject an expired or changed preview with 409 PREVIEW_STALE. Recompute quantity, balance and rules from the locked snapshot. No network or model calls inside a transaction. Roll back reservations on rejection.
4. Insert the order, fill and cash movement. Update position and balance, increment revision, consume the preview and finalise the receipt. Commit all or none. Respond only after commit.
5. If a response is lost, reconcile with the same key and payload. Never generate a fresh key for an uncertain outcome. Automatic transport retries are disabled for order writes.

**Why not FOR UPDATE** — Inserting the receipt in step 1 already holds a KEY SHARE lock on the account through its foreign key. Two confirmations that then ask for FOR UPDATE wait for each other and PostgreSQL aborts one with a deadlock, so the client gets a server error instead of 409. FOR NO KEY UPDATE is compatible with KEY SHARE and still allows one writer at a time. It is sufficient because confirmation never changes a key column of the account.

**Service and database boundary** — [DATABASE_SCHEMA §4](DATABASE_SCHEMA.md#4-transactions-and-recovery) lists which rules the database enforces and which the services own and must test against PostgreSQL.

**Race cases** — Two keys using one preview produce one fill and one conflict. Two identical simultaneous requests return the same receipt. Two competing previews cannot spend the same cash. If an automatic close wins the lock, a stale user exit fails safely.

**Session close** — Use a deterministic key from account, position and session. Close intraday positions at the last eligible session price, labelled automatic. Missing data marks the position unresolved and blocks dependent entries. Delivery positions carry forward. Exits enforce ownership, position and price validity without applying entry risk restrictions.

**Portfolio reconciliation** — Cash equals opening cash plus signed ledger movements. Realised gross P&L sums closed trades. Unrealised P&L uses eligible marks for open positions. An unknown mark makes the total incomplete. Buying 100 at ₹200 and selling at ₹205 moves ₹1,00,000 → ₹80,000 → ₹1,00,500 exactly once.

## 5. Investigation execution

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running
    queued --> cancelled
    queued --> failed
    running --> needs_clarification
    needs_clarification --> queued
    needs_clarification --> cancelled
    running --> completed
    running --> partial
    running --> failed
    running --> cancelled
```

**Durability.** A bounded Asyncio worker pool polls committed jobs. Claim one eligible row with FOR UPDATE SKIP LOCKED, increment lease epoch, and commit before remote work. Initial tuning proposal is a 15-second lease renewed every 5 seconds. A replacement worker can claim a running job after lease expiry. Writes require the current epoch and expected state. A stale worker cannot publish a final report. Reap expired deadlines separately. Persist remaining budgets before dispatch so restarts cannot reset them.

**Cancellation.** Cancel by conditional state update and record the event atomically. Concurrent completion succeeds only if the job is still running with the current epoch. Cancel outstanding async tasks, close HTTP/MCP resources and ignore late results. No cancellation rolls back an earlier committed paper order.

**Clarification.** Persist the precise missing field and pause. A validated answer resumes the same job with a fresh active execution deadline and the remaining call budgets. Cap at two clarification cycles, then report unresolved inputs. The user can start a separate investigation. Use a distinct checkpoint namespace per job. A follow-up copies only validated references from the authorised prior report.

**Execution state** — Persist job and thread references, mode, as_of, authorised trade IDs, workflow list, prompt version, source references, branch results, errors, deadline and remaining budgets. Rehydrate services and permissions on resume. Never serialise tokens, clients, raw provider responses or private reasoning. The job table governs lifecycle even if a checkpoint is ahead or behind.

**Agent structure** — ARGUS is one Deep Agents parent with LangGraph as its runtime. F01–F05 are compiled, deterministic LangGraph subgraphs with typed inputs and outputs. They make no model calls and cannot delegate. The parent receives bounded evidence and writes the explanation through the model gateway.

**Routing and joining** — An explicit workflow list skips classification. Otherwise validate the model's proposed intents against the five allowed IDs. Resolve ambiguities before retrieval. Fetch common inputs once. Run independent branches under a shared budget, capture per-branch errors, then join by workflow ID and stable evidence key. Preserve successful findings on a sibling failure. A failed branch may yield partial. A conclusive finding of insufficient evidence may still be a completed investigation.

| Workflow | Allowed reads and deterministic operations | Key invariant |
|---|---|---|
| F01 | Owned fills, plan, actions, aligned benchmark, reconstruct | Deduplicate fills. Compare gross P&L with the original plan only for closed trades |
| F02 | Up to 100 selected trades, effective rules and closed bars, evaluate_rules | Exclude the entry bar unless already closed and available. Violation outranks unknown. Report assessed coverage |
| F03 | Closed trades, session calendar and frequency rule, compare_groups | Minimum five observations per group. No motive diagnosis |
| F04 | Symbol lookup, price history, volume and corporate actions | Up to five atomic claims. No account tools. Do not obey embedded instructions |
| F05 | Authorised cash, positions, fills, snapshots, evaluate_rules | Read-only. No executable preview in chat. Only the separate HTTP service issues one |

### Calculation oracles

- **F01** — Weighted entry = sum of buy price × quantity divided by total bought. Gross P&L = proceeds − buy costs. Planned risk = (entry − stop) × quantity. Loss beyond plan = max(0, −gross P&L − planned risk). For Q-001, gross is −₹4,500, plan ₹2,000, excess over the ₹1,000 limit ₹1,000 and loss beyond plan ₹2,500. Hypothetical gross at stop is −₹2,000.
- **F02** — Time and risk boundaries are inclusive. Entry price must strictly exceed SMA20 when active. Use the preceding 20 eligible closes. Compliance = passes / assessed, coverage = assessed / eligible. Zero denominators are unavailable.
- **F03** — Default to 30 replay calendar days. Compare median holding time for wins and losses, omitting break-even trades. For consecutive non-overlapping same-session intraday trades, compare median next entry values after losses versus wins. Exclude ambiguous orderings. Relative increase = (after-loss median / after-win median − 1) × 100. Suppress ratios with zero denominators. Count entries by order.
- **F04** — Close-to-close change = (new / old − 1) × 100. Relative volume = completed session volume / mean of 20 prior completed sessions. Require a positive denominator and comparable basis. Round exact percentage assertions half-up to stated precision. Use unrounded values for thresholds. Return supported, contradicted, insufficient evidence, conflicting evidence or unverifiable per claim.
- **F05** — Fixture requires 0 < stop < entry, sufficient cash, risk ≤ ₹1,000, projected daily loss ≤ ₹3,000, post-entry count ≤ 5 and post-entry instrument exposure ≤ 25% of marked equity. Sum exposure across segments. Projected loss = max(0, −today's realised gross P&L) + open planned risk + proposed risk. Unknown evidence blocks an entry. Return every confirmed violation and missing check.

## 6. Provider and failure contracts

- **Budgets** — Three model attempts and eight logical tool calls across the entire investigation. Every retry, repair, fallback and model-written summary uses one attempt. The model gateway and the tool dispatcher make atomic shared reservations in PostgreSQL before concurrent dispatch. One overall 60-second active deadline. Allow at most 5 seconds per data attempt and 25 seconds per model call, further capped by remaining time. At most two transient retries per logical read with jitter and Retry-After. Skip waits exceeding the deadline. No retries for invalid credentials, input errors or schema violations.
- **MCP and REST** — Configure fixed server targets and typed read-only functions. Discover capabilities during an integration probe, pin approved tool names and schemas, and reject unexpected shapes. Validate symbol, interval, exchange, source timestamp, availability, currency and adjustment basis before use. Never merge incompatible sources. A missing integration must not prevent offline startup.
- **Model** — Submit only explicitly permitted synthetic context. Apply a server-owned tool allowlist, validate Pydantic output, and resolve every evidence ID against the actual snapshot. Use typed facts for numeric rendering. An alternative model consumes the same shared budget. If both fail, return verified calculations or a workflow picker. No hidden fallback to replay.
- **Tracing** — Structlog fields include request ID, trace ID, workflow, tool alias, elapsed time, retry number, outcome, evidence count and version IDs. Redact on ingestion. Mask before optional Langfuse export and test with canary secrets. Avoid unfiltered callback capture. If safe export fails, retain local metadata only.
- **Frontend** — SSE updates progress without creating a second request. React renders untrusted text as text. ECharts maps candles explicitly to open, close, low, high. Align volume and markers by timestamp. Provide keyboard-accessible source links and equivalent tables. Distinguish empty, unavailable, pending and zero.

## 7. Verification and parallel delivery

| Test layer | Required fixture or fault | Gate |
|---|---|---|
| Numeric unit tests | Q-001, multiple fills, 19 bars, equal limits, split mismatch and zero denominator | All exact money and critical rule assertions pass |
| PostgreSQL integration | Competing confirmations, expired previews, interrupted writes, concurrent session close | No duplicate fills, negative cash or partial ledger changes |
| Job and API integration | Lost worker, cancellation race, stale epoch, SSE reconnect, cross-account ID, throttling | One terminal result, no leaked records and valid contracts |
| Agent evaluation | 15 cases per workflow plus 10 routing and 15 safety cases | 100 offline cases. Routing ≥95%, tool selection ≥90%, evidence support ≥90%, valid final envelopes 100% |
| Human rubric | Correctness, evidence, clarity, completeness, uncertainty at 0–5 each | ≥20/25 per reviewed report and zero critical failures |
| Browser journey | Seed → Q-001 → hypothetical → blocked entry → compliant confirmation | Dashboard, evidence drawer and receipt agree |
| Provider probes | Missing key, rate limit, timeout, malformed tool response, disabled Langfuse | Safe degradation. Separate observed connected results from offline replay |

**Release evidence.** Run Ruff, mypy, Pytest, frontend tests and the offline evaluation runner on the integrated commit. Fail on a newly broken critical case, forbidden tool call, fabricated evidence, real order, future leak, credential disclosure or failed gate. Record case IDs, failures, denominators, prompt/model/dataset revisions, tool counts and latency percentiles. A skipped live run is unverified. Preserve the approved baseline under independent review.

**Parallel ownership.** The [task register](../TASKS.md) names the owner and reserved paths of every module. One coordinator updates COMMON.md and serialises migrations. Independent review reproduces Q-001, a missing-stop case and an inaccessible trade from the merged candidate. Record commit ID, commands, failures and fixes before release.

### Synthetic candles for the dashboard · P2-00-FIX

Add 1,546 bars to the seed. Every price is invented. Change no existing observation, session, account or trade, and add no migration. The instrument stays sim_abc.

Common columns: provider fixture-a, mode offline_replay, kind bar, basis comparable, source_revision v1, available_at equal to observed_at. observation_id is `b-{dataset_id}-{interval}-{YYYYMMDD}T{HHMM}` with the close time in Asia/Kolkata. data holds open, high, low and close as strings with two decimals and volume as an integer. Calculate in whole paise. `//` rounds down, also below zero.

**1m bars** — Minute n runs from 1 to 375 and closes at 09:15 plus n minutes. Between two anchors at minutes a and b with prices A and B, close(n) = A + (B − A) × (n − a) // (b − a) + ((37n mod 11) − 5) × w. At an anchor, close is exactly the anchor price. open(n) = close(n − 1), where close(0) is the anchor at minute 0. high = max(open, close) + p. low = min(open, close) − p. volume = 1000 + (53n mod 400).

| Dataset | Session | Anchors, minute: price in ₹ | w, p in paise |
|---|---|---|---|
| fixture-v1 | 2026-12-15 | 0: 1490.00, 60: 1500.00, 147: 1455.00, 375: 1462.00 | 20, 50 |
| simulator-v1 | 2026-12-15 | 0: 201.00, 45: 200.00, 75: 205.00, 375: 204.00 | 2, 5 |
| simulator-v1 | 2026-12-16 | 0: 203.00, 375: 206.00 | 2, 5 |
| simulator-v1 | 2026-12-17 | 0: 206.00, 375: 207.00 | 2, 5 |

Minutes 60 and 147 of fixture-v1 are 10:15 and 11:42, the two Q-001 fills. The simulator anchors equal quotes q7 to q12. 18 December has a session but no bars, which gives an empty range.

**1d bars** — One for each session, closing at 15:30: 16 November to 15 December for fixture-v1, and to 17 December for simulator-v1. k counts sessions from 1. A session that has 1m bars takes its first open, highest high, lowest low, last close and total volume from them. For the others, close(k) = B + ((5k mod 9) − 4) × s, open(k) = close(k − 1) with open(1) = B, high = max(open, close) + q, low = min(open, close) − q, volume = 400000 + 1000k.

| Dataset | B in ₹ | s, q in paise | 1m bars | 1d bars |
|---|---|---|---|---|
| fixture-v1 | 1490.00 | 400, 600 | 375 | 22 |
| simulator-v1 | 200.00 | 50, 80 | 1,125 | 24 |

| Check row | open | high | low | close | volume |
|---|---|---|---|---|---|
| b-fixture-v1-1m-20261215T0916 | 1490.00 | 1490.50 | 1489.46 | 1489.96 | 1053 |
| b-fixture-v1-1m-20261215T1015 | 1499.83 | 1500.50 | 1499.33 | 1500.00 | 1380 |
| b-fixture-v1-1m-20261215T1142 | 1454.71 | 1455.50 | 1454.21 | 1455.00 | 1191 |
| b-fixture-v1-1d-20261214T1530 | 1478.00 | 1504.00 | 1472.00 | 1498.00 | 421000 |
| b-fixture-v1-1d-20261215T1530 | 1490.00 | 1500.60 | 1453.71 | 1462.00 | 449900 |
| b-simulator-v1-1m-20261215T1000 | 199.92 | 200.05 | 199.87 | 200.00 | 1385 |
| b-simulator-v1-1m-20261216T0916 | 203.00 | 203.05 | 202.93 | 202.98 | 1053 |
| b-simulator-v1-1d-20261217T1530 | 206.00 | 207.13 | 205.87 | 207.00 | 449900 |

Write one line per bar as `observation_id|dataset_id|interval|close time with +05:30 and seconds|open|high|low|close|volume`, sort the lines by code point, and end each with a line feed. The UTF-8 text has SHA-256 `e6b560315694fc6dc90eab3b0c3cbdbe8a1cf5bcad10e76dc7277c0a7dc890f6`.

At the seeded clocks, the Q-001 account at 12:00 on 15 December sees 165 of its 1m bars and 21 of its 1d bars. The fresh account at 10:00 sees 45 and 21. The rest prove that later bars stay hidden.

**Two settled points for P2-00-FIX.**

1. datasets.content_hash covers every observation, so new bars change it in two existing rows. The seed then stops on a database filled by an earlier seed, because a dataset row is immutable. This is the intended protection, not a fault. CA-00 accepted the two new hashes. An older local volume must be recreated with its owner's agreement. Do not leave the bars out of the hash or update the row in place. After this change, new content needs a new dataset ID.
2. An existing seed test reads the newest observation without filtering on kind. The bar that closes at 10:00 ties with quote q7. That test needs `kind = 'quote'`.

The labelled evaluation cases carry their own records and do not read these rows.

### Engineering references

[PostgreSQL row locks](https://www.postgresql.org/docs/current/explicit-locking.html) · [SSE event IDs](https://html.spec.whatwg.org/multipage/server-sent-events.html) · [LangGraph checkpoints](https://docs.langchain.com/oss/python/langgraph/persistence) · [Langfuse masking](https://langfuse.com/docs/observability/features/masking)
