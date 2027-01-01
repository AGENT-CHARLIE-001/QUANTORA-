# QUANTORA · REST, CLI and event contracts

**ARGUS v1 · FastAPI and React integration baseline · 23 December 2026**  
Design specification for the 14-day build. Examples use fictional accounts and instruments. No running service is implied.

[Database schema](DATABASE_SCHEMA.md) · [LLD](LLD.md) · [HLD](HLD.md) · [Feature specifications](QUANTORA-Feature-Specifications.md)

## 1. Conventions

All paths are relative to `/api/v1`. The exported paths and `stream_url` already include that prefix, so a client base URL such as `VITE_API_BASE_URL` holds the origin only, for example `http://127.0.0.1:8001`. Never add the prefix twice. Use JSON UTF-8 except the SSE response. Pydantic v2 models define request and response schemas. Publish the generated OpenAPI document when implemented and check examples against it in CI. Treat field removal, incompatible type changes and new required inputs as breaking changes.

- Authenticate with one header, either `Authorization: Bearer <jwt>` or `X-API-Key: <key>`. Reject both together. No secrets in URLs, event payloads or logs. Leave health and local login unauthenticated. Provision scoped keys outside the public API during local setup.
- Derive account and scopes from the verified principal. Every read and write of business data checks that owner. A quote or observation may be used only when it belongs to the dataset of the authorised account, including when a stored preview or plan refers to it. The database refuses a child row that points to another account's parent, but it does not filter reads or updates by owner and does not compare datasets. The services must do both. Cross-account and cross-dataset tests are due in P2-01 (access and reads), P2-04 (paper commands) and P2-05 (investigations). Reject unknown command fields, including owner, role, provider URL, price override on execution and arbitrary tool names. A reviewer gets only the review identity and explicitly authorised diagnostics.
- IDs are opaque strings. Dates use YYYY-MM-DD. Instants include a timezone offset. Use UTC for transport or an explicit exchange offset. Session dates use Asia/Kolkata. Money is a decimal string in INR with at most six fractional digits. Display at two decimals. Whole quantities are positive JSON integers. A missing mark is null, never zero.
- Null and absent differ. A required field that is null is known but unavailable. An optional field is omitted when it has no value, and an explicit null is rejected with 422. The generated schema marks which fields are required.
- Whole numbers stay between their documented minimum and 9007199254740991 (2^53 − 1), the largest integer a JavaScript client reads exactly. Impossible dates and times such as 2026-02-30 or T25:00:00Z are invalid.
- Every instant lies between 0001-01-01T00:00:00Z and 9999-12-31T18:29:59.999999Z, so it converts to UTC and to Asia/Kolkata within years 1 to 9999. Anything else returns 422. Offsets up to 23:59 are valid, but PostgreSQL refuses text with an offset beyond 15:59, so a service passes a parsed datetime to the database and never the string. Dates cover the same years. The start or end of an extreme date can fall outside the instant range, so compare session dates as dates.
- Text in a body or query cannot contain U+0000 or a lone surrogate, which PostgreSQL cannot store. Both return 422 without repeating the value. In a path ID the answer is the generic 404, and in a credential header 401. Tabs, line breaks and emoji are valid.
- Money holds at most 99999999999999.999999. Where a payload carries both quantity and price, their product must fit, as must the total purchases and the total proceeds of one trade. Calculate with exact decimals and never round an amount to make it fit.
- In every error, code has at most 64 and message at most 500 Unicode code points.
- Every array has a limit. 10,000 applies to cited sources, evidence references, fills and positions. 2,000 applies to findings, F03 sessions, limitations and failed_work. A trade selection or a page holds at most 100. The generated schema gives the smaller limits. These are safety limits, not page sizes. A producer that would exceed one reports failed work and never truncates.
- Limit JSON bodies to 64 KiB including streamed input. Limit each question to 4,000 characters. Enforce 10 new investigations per principal per minute. Proposed defaults for local development are two simultaneous SSE connections per principal and five login attempts per minute for one source and login name, the same for known and unknown names. [DATABASE_SCHEMA §5](DATABASE_SCHEMA.md#5-redis-and-migrations) explains the login limit and what it does not stop. Return 429 RATE_LIMITED with Retry-After in seconds on throttling.
- Return X-Request-ID on every response. A trace_id correlates an investigation or failed command with local logs. Never include private reasoning. Use Cache-Control: no-store for account data, credentials and streams.
- The server controls mode. `offline_replay` uses seeded inputs and labelled recorded steps. `connected_evaluation` uses approved model calls on eligible synthetic data. Degradation preserves mode and adds limitations. No local model or real trading route exists.

### Browser access

The browser client runs on another origin than the API, so the API answers with CORS headers. P2-01 implements and tests this in a test app. P2-07 repeats the tests on the real app and in a browser.

| Subject | Rule |
|---|---|
| Origin | Only the one origin in the server setting `ALLOWED_ORIGIN`, compared exactly with scheme, host and port. Compose sets `http://127.0.0.1:` plus UI_PORT, so `http://localhost` is another origin and is refused |
| Wildcard | None. Never send `*` for origins, methods, headers or exposed headers, and never copy an unchecked Origin into the answer |
| Methods | GET and POST |
| Request headers | Authorization, X-API-Key, Content-Type, Idempotency-Key and Last-Event-ID. Accept, Accept-Language and Content-Language need no permission, and the server may list them too |
| Exposed response headers | X-Request-ID and Retry-After |
| Cookies | None. The client sends its credential in a header and uses `credentials: 'omit'`. Never send Access-Control-Allow-Credentials |

- **Preflight.** This is an OPTIONS request with Origin and Access-Control-Request-Method. Answer it before authentication, quotas and handlers, because a browser sends no credential with it. An allowed one gets 200 with Access-Control-Allow-Origin, Access-Control-Allow-Methods and Access-Control-Allow-Headers as in the table. A refused origin, method or header gets 400. A refused origin never receives Access-Control-Allow-Origin. The body has no meaning and is not the error envelope. A preflight answer needs no X-Request-ID. Preflight is not an operation and is not in the export.
- **Other responses.** Every response to the allowed origin carries Access-Control-Allow-Origin and the exposed headers, including 401, 413, 422, 429, 500 and 503. Without them the browser hides the error, its trace_id and Retry-After from the client.
- **Caching.** Send `Vary: Origin` whenever Access-Control-Allow-Origin is sent.
- **Not access control.** A request from another origin, or without an Origin, gets no CORS permission but is otherwise handled as usual. Credentials, scopes and ownership still decide every request.

## 2. Endpoint inventory

Scope names are exact. Local login and the simulation clock serve the local demo. The proposed replay permission is separate from paper confirmation.

| Method | Path | Scope | Success |
|---|---|---|---|
| GET | /health | Public | 200 ready, 503 unavailable |
| POST | /auth/token | Local login | 200 access token |
| GET | /portfolio | portfolio:read | 200 account snapshot |
| GET | /trades | portfolio:read | 200 page of trades and fills |
| POST | /rules | rules:write | 201 immutable rule version |
| POST | /paper/previews | paper:preview | 200 check result |
| POST | /paper/orders | paper:confirm | 201 receipt, including identical retry |
| POST | /paper/advance | paper:advance | 200 clock and session outcomes |
| POST | /investigations | investigations:run | 202 accepted |
| GET | /investigations/{id} | investigations:read | 200 current state or report |
| GET | /investigations/{id}/events | investigations:read | 200 text/event-stream |
| POST | /investigations/{id}/clarify | investigations:run | 202 resumed |
| POST | /investigations/{id}/cancel | investigations:run | 200 current state |
| GET | /market/instruments | portfolio:read | 200 instruments of the account's dataset |
| GET | /market/candles | portfolio:read | 200 one series of closed bars |

Handlers exist for GET /health and POST /auth/token, and queries for the two market reads. Nothing is mounted in an application before P2-07. Section 8 describes the [two market reads](#8-market-data-for-the-dashboard), added in revision 1.0.0-draft.6. The contract is not frozen.

A workflow must also have permission for every underlying read. F01, F02, F03 and F05 require portfolio:read. F04 never receives account tools. Chat cannot use paper:confirm, paper:advance or rules:write. Review diagnostics remain local artifacts or a separately authorised trace view.

## 3. Access and portfolio

**GET /health** — Return `{"status":"ready"}` only if mandatory persistence and quota enforcement are ready. Return 503 with a generic unavailable code otherwise. This includes the time while the investigation worker refuses to start, for example because its tool list differs from the approved one. POST /investigations then also returns 503 and creates no job. A missing model does not cause this. Optional cloud adapters never block offline startup.

**POST /auth/token** — Input `{"login":"demo-learner","password":"<local-password>"}`. Verify the server-generated local credential. Return `{"access_token":"<jwt>","token_type":"Bearer","expires_in":900}`. Proposed 15-minute lifetime. Verify signature, approved algorithm, issuer, audience, expiry and subject. Login again after expiry. Return the same 401 for unknown user or bad password. A backend process runs at most two password checks at once. A further login waits up to 1 second for a place, then gets 503 with `Retry-After: 1`. An active principal without an account still gets 200, because signing in is not account access. No sign-up or refresh endpoint in v1.

**Signing key** — The backend signs and verifies these tokens with the server setting `JWT_SIGNING_KEY`. P2-01 adds it to the backend, Compose and `.env.example`.

- **Required, without a default.** It is blank in `.env.example`, and no code, Compose file or document supplies a value. The backend refuses to start when it is missing or blank, has fewer than 64 characters or has any character that is not hexadecimal. The message names the setting only.
- **Strength.** At least 32 random bytes, written as at least 64 hexadecimal characters. Generate a separate value for each checkout in the same way as the local passwords. HMAC signing with SHA-256 needs a key of at least 256 bits.
- **Secret.** Never log it or return it, and keep it out of errors, settings output, reports, test output and the frontend build. Use it for nothing else.
- **Replacing it** makes every issued token invalid, so users log in again. API keys are not affected.

**Principal without an account** — Every route in section 2 except GET /health and POST /auth/token needs an account, including an investigation that selects only F04. An authenticated principal without one gets 403 with `{"code":"FORBIDDEN","message":"This credential does not allow this request.","retryable":false,"trace_id":"tr_006"}`. This is the answer for a missing scope, and only trace_id and X-Request-ID differ. It never says which of the two is missing. It carries no fields, and Cache-Control is no-store.

**Order of answers** — The first failure decides.

| Step | Failure | Answer |
|---|---|---|
| 1 | No credential, two of them, or an invalid, expired or revoked one, or an inactive principal | 401 |
| 2 | Scope missing | 403 |
| 3 | No account | The same 403 |
| 4 | Body above 64 KiB | 413 |
| 5 | Invalid parameter, header or body, including as_of after the replay clock | 422 |
| 6 | Object missing or foreign, or a malformed path ID | 404 |
| 7 | Quota or state conflict | 429 or 409 |

- Steps 1 to 3 run before the body is read. Steps 4 to 7 keep any order that a route states for itself. POST /auth/token is public, so there 413 comes first.
- POST /investigations checks a scope twice. Step 2 needs investigations:run. A body that selects F01, F02, F03 or F05 also needs portfolio:read, which is known only after step 5. Without it the answer is the same 403 as in step 2. This check comes right after step 5, before the quota and before any object lookup, so a refusal uses no quota and creates no job.
- A caller without an account gets 403 whatever it sends. The refusal uses no quota, stream slot or idempotency key and creates no job.
- 503 replaces the answer from step 1 onward whenever a required database read fails. A credential refused without a database read, such as a bad signature, still gets 401.
- HEAD on a GET route follows the same order and returns the same status and headers without a body. On the event route it opens no stream.

**GET /portfolio** — Optional as_of defaults to current replay_at. Reject a future replay instant with 422. Reconstruct historical balances from the ledger. Include current account revision for commands. A position shows the latest mark visible at as_of with its mark_at, however old. The mark is null only when none is visible. For incomplete marks return null totals and identify missing instruments. All amounts below are before fees.

```json
{
  "account_id": "acct_demo",
  "account_revision": 7,
  "dataset_id": "simulator-v1",
  "as_of": "2026-12-15T10:00:00+05:30",
  "replay_at": "2026-12-15T10:00:00+05:30",
  "simulated": true,
  "cash": "100000.00",
  "realised_gross_pnl": "0.00",
  "unrealised_gross_pnl": "0.00",
  "equity": "100000.00",
  "positions": [],
  "missing_marks": []
}
```

Each position carries trade_id, instrument_id, symbol, segment, state, open_qty, average_entry, mark, mark_at, source and unrealised_gross_pnl. Omit no nullable fields. A closed position belongs in trade history.

**GET /trades** — Optional symbol, segment (intraday or delivery), from_date and to_date inclusive by entry session, cursor and limit (default 25, range 1–100). Sort opened_at DESC, trade_id DESC. Bind the opaque cursor to principal, filters and snapshot revision. Return 409 CURSOR_STALE if the underlying account changed. Start a fresh page on that error. Empty results are 200 with items [] and next_cursor null.

```json
{
  "items": [{
    "trade_id": "Q-001",
    "instrument_id": "sim_abc",
    "symbol": "ABC",
    "segment": "intraday",
    "state": "closed",
    "opened_at": "2026-12-15T10:15:00+05:30",
    "closed_at": "2026-12-15T11:42:00+05:30",
    "gross_pnl": "-4500.00",
    "fills": [
      {"fill_id":"f1","order_id":"o1","side":"buy","quantity":100,"price":"1500.00","executed_at":"2026-12-15T10:15:00+05:30"},
      {"fill_id":"f2","order_id":"o2","side":"sell","quantity":100,"price":"1455.00","executed_at":"2026-12-15T11:42:00+05:30"}
    ]
  }],
  "next_cursor": null
}
```

**POST /rules** — A user explicitly confirms a complete typed rule set. Natural-language proposals stay drafts until this call. expected_version is the newest stored version of the account, also when it has not taken effect yet. Any other number is stale and returns 409. effective_at must be later than the current replay clock and later than the effective_at of the newest stored version. Otherwise return 422 on effective_at, because an earlier or equal time could change a decision already made, or let an older version take over again. The command has no idempotency key. After a timeout the version may have been saved, and sending the same command again then returns 409 and stores no second version. Increment account revision. Earlier plans retain their original version.

```json
{
  "expected_version": 1,
  "effective_at": "2026-12-16T09:15:00+05:30",
  "config": {
    "max_risk": "1000.00",
    "max_projected_daily_loss": "3000.00",
    "max_entries": 5,
    "max_exposure_pct": "25.00",
    "earliest_entry_ist": "09:30",
    "require_above_sma20": false
  }
}
```

Require positive limits, exposure ≤ 100 and valid HH:mm. Return rule_id, version, effective_at and config. No arbitrary expressions or executable code.

## 4. Paper commands

The following example starts with a separate fresh simulation account and fictional ABC quoted at ₹200. Q-001 is a seeded historical example. Use a wall-clock expiry independent of the replay instant.

**POST /paper/previews** — Supply instrument_id, segment, side and quantity. A buy requires a positive stop below the current simulated price. A sell requires the matching trade_id and full remaining quantity, with no stop. Invalid field types return 422. A missing or foreign trade_id or an unknown instrument_id returns the generic 404. Domain violations return 200 with all confirmed failures. A missing required snapshot yields incomplete unless another rule is already violated. Both outcomes have null preview_id and expires_at.

```json
{"instrument_id":"sim_abc","segment":"intraday","side":"buy","quantity":100,"stop":"190.00"}
```

```json
{
  "status":"compliant",
  "preview_id":"pv_007",
  "expires_at":"2026-12-23T08:01:00Z",
  "replay_at":"2026-12-15T10:00:00+05:30",
  "quote":{"id":"q7","price":"200.00","source":"simulator-v1","at":"2026-12-15T10:00:00+05:30"},
  "rule_version":1,
  "checks":[
    {"rule":"stop_below_entry","actual":"190.00","threshold":"200.00","state":"pass"},
    {"rule":"planned_risk","actual":"1000.00","threshold":"1000.00","state":"pass"},
    {"rule":"projected_daily_loss","actual":"1000.00","threshold":"3000.00","state":"pass"},
    {"rule":"daily_entries","actual":1,"threshold":5,"state":"pass"},
    {"rule":"exposure_pct","actual":"20.00","threshold":"25.00","state":"pass"},
    {"rule":"cash_required","actual":"20000.00","threshold":"100000.00","state":"pass"}
  ],
  "evidence":["q7","rule-v1","acct_demo-rev7"]
}
```

Checks use pass, violation or unknown. A conforming exit checks ownership, quantity, session and fill price separately. Entry limits must not trap an existing position. The [freshness policy](PROVIDER_ARCHITECTURE.md#what-each-state-permits) decides when a price may be used, and what an entry, an exit and a confirmation return without one. Previews may store a short-lived snapshot but never mutate balances.

**Amounts that do not fit** — The preview command has no price, so the contract cannot judge a large quantity. Once the quote is known, the service calculates quantity × price and every other amount that the checks or the receipt would carry, using exact decimals. If one exceeds 99999999999999.999999, return 422 VALIDATION_ERROR with `fields` containing path quantity and code out_of_range. Store nothing. This comes before the domain checks, so it is never a violation or an incomplete preview. At ₹200, a quantity of 499,999,999,999 fits and 500,000,000,000 does not. P2-04 tests both.

If the mark of an open position later grows until an amount no longer fits, the service returns the generic 500 and rolls back, and never rounds, truncates, stores a partial result or reports the mark as missing. P2-04 tests this for GET /portfolio and POST /paper/advance.

**POST /paper/orders** — Require `Idempotency-Key` and `{"preview_id":"pv_007","confirmed":true}`. Return the durable receipt below. Only explicitly confirmed executable previews qualify.

```json
{
  "order_id":"ord_008",
  "trade_id":"trd_008",
  "fill_id":"fill_008",
  "status":"filled",
  "simulated":true,
  "quantity":100,
  "price":"200.00",
  "cash_after":"80000.00",
  "account_revision":8
}
```

**POST /paper/advance** — Proposed simulator-only command. Require Idempotency-Key and `{"expected_revision":8,"to":"2026-12-15T15:30:00+05:30"}`. Advance strictly forward within the seeded calendar. An instant equal to or earlier than the current replay time returns 422. A stale expected_revision returns 409. Process crossed sessions in order. Return replay_at, account_revision, auto_closed_trade_ids and unresolved_trade_ids. Do not generate a price for missing data. A repeated advance with the same key returns the stored outcome. No broker action is possible.

**Idempotency** — Use an opaque 16–128 character key per user intent. A missing or invalid key returns 422. Bind it to principal, operation and canonical request. Reuse it after an uncertain response. A matching committed receipt wins even after expiration. Changed payload with that key → 409 IDEMPOTENCY_CONFLICT. Different key on a consumed preview → 409 PREVIEW_CONSUMED. Changed quote, clock, rules, account or expiry → 409 PREVIEW_STALE. Obtain a fresh preview and explicit consent. Never silently retry writes.

## 5. Investigations and follow-ups

**POST /investigations** — Require a nonempty question or a deduplicated workflows list from F01–F05. Explicit IDs bypass model classification. Optional trade_ids (≤100), instrument_id, as_of, thread_id and typed inputs. Default as_of to the replay clock. Validate workflow inputs using a discriminated schema. A free-text ambiguity can result in needs_clarification. A structurally invalid explicit command returns 422.

| ID | Required context after resolution | Result |
|---|---|---|
| F01 | One closed trade, optional benchmark and hypothetical toggle | Fill timeline, gross P&L, planned risk, hypothetical section and limitations |
| F02 | Selection of up to 100 trades and timeframe, optional rule reference | Rule status, version, thresholds, compliance and coverage |
| F03 | Date range defaulting to 30 replay calendar days, optional segment | Group counts, exclusions, medians and sample status |
| F04 | Claim text in question or inputs, optional symbol, ≤5 atomic claims | Original and interpreted claims, observed values, verdict and source time |
| F05 | Instrument, entry, quantity, segment and stop | Read-only risk checks. No executable ID |

For multiple explicit workflows, key inputs by workflow ID. Shared trade_ids and as_of apply to all relevant workflows. Apply the F02 date range as an additional filter within the authorised selection. A completed F02 may exclude the F01 trade when its entry session falls outside that range. Count only eligible trades in F02 coverage. Name an in-scope trade whose lookup failed in F02.unassessed, or fail the whole section. Free text in failed_work does not account for a trade. Preserve surviving verified results as partial. Never fetch an unrelated trade through thread history.

When F05 is selected, the outer instrument_id belongs to F05. A nested F05 ID must agree. F04 may independently resolve a different symbol. Reject contradictory explicit references and incomplete explicit proposals with 422. Clarify ambiguous free text.

An F05 proposal whose entry × quantity exceeds the money limit in section 1 returns 422. Apply the same check after a clarification supplies the entry or the quantity. An invalid stop is still a domain violation. If an amount that also depends on account state does not fit, its check is unknown with a null actual, and limitations say why. P2-05 tests these cases.

Omitting inputs.F01.hypothetical defaults to enabled, as in F01-A. Explicit false yields `{"state":"not_requested"}` in hypothetical_sale. A requested comparison missing a stop yields `{"state":"unavailable","reason":"No recorded stop at entry."}`. Keep assumptions and execution uncertainty separate from actual fills.

```json
{
  "question":"Why did I lose more than planned? Did I break my rules?",
  "workflows":["F01","F02"],
  "trade_ids":["Q-001"],
  "as_of":"2026-12-15T12:00:00+05:30"
}
```

```json
{
  "investigation_id":"inv_001",
  "thread_id":"th_001",
  "trace_id":"tr_001",
  "status":"queued",
  "revision":1,
  "stream_url":"/api/v1/investigations/inv_001/events"
}
```

**GET /investigations/{id}** — Always return investigation_id, thread_id, trace_id, revision, status, mode, as_of and workflows. Queued or running responses can include current_stage. A paused response adds clarification with field and question. Failed responses carry a safe error. A terminal report includes findings, sources and limitations. Partial reports preserve verified findings and missing sections. The client renders hypothetical scenarios separately.

**Live response examples** — Use the canonical [completed Q-001 report](../contracts/examples/q-001-completed.json) and [missing-stop report](../contracts/examples/q-001-missing-stop.json). Every completed or partial report requires workflow_results keyed by selected workflow, with one outcome per selection. A successful inconclusive check can complete. Partial requires failed work and surviving verified results. A job with no surviving result is failed.

Further examples cover [partial](../contracts/examples/q-001-partial.json), [paused](../contracts/examples/q-001-needs-clarification.json), [failed](../contracts/examples/q-001-failed.json) and [cancelled](../contracts/examples/q-001-cancelled.json) jobs, [F02 with unassessed trades](../contracts/examples/f02-partial.json), [F03](../contracts/examples/f03-completed.json), [F04](../contracts/examples/f04-completed.json) and [F05](../contracts/examples/f05-violation.json).

**Core amounts** — A finding of kind gross_pnl, planned_risk, limit_excess or loss_beyond_plan repeats a typed amount from its section and must equal it. Without that section the finding is rejected. A finding names no trade, so a report holds at most one core finding of each kind. Amounts for each trade stay in the typed sections.

| Finding kind | Typed source |
|---|---|
| gross_pnl, loss_beyond_plan | F01 closed trade |
| planned_risk | F01 closed trade. Without one, an F02 planned_risk rule |
| limit_excess | F02 planned_risk rule, for the F01 trade when F02 assessed its risk |
| planned_risk, limit_excess in a report without F01 and F02 | F05 planned_risk check and F05.limit_excess |

A finding taken from F02 or F05 shares at least one citation with the rule or check it repeats.

**F02 accounting** — Every eligible trade has exactly one outcome. from_date and to_date on the result repeat the applied range by entry session, when there was one. Trades outside it are not eligible and are not listed. The selection limit of 100 covers both lists.

| Outcome | Where | Coverage numerator | Coverage denominator | Compliance denominator | Effect on status |
|---|---|---|---|---|---|
| pass or violation | assessments | Yes | Yes | Yes | None |
| unknown | assessments | No | Yes | No | None |
| no_applicable_rule | unassessed | No | Yes | No | None |
| lookup_failed | unassessed | No | Yes | No | Partial, or failed when nothing survives |

Coverage is assessed / eligible and compliance is passes / assessed. A zero denominator is unavailable. Use no_applicable_rule only when the lookup succeeded and no rule was active at entry. A recorded plan always carries a risk ceiling, so its trade has an applicable rule.

decision_at on an F02 assessment is the entry time of the trade, while decision_at on a stored plan is the time the plan was made, for example 10:15 and 10:10 for Q-001. P2-05 tests that the service does not swap them.

**Plan ownership** — details.trade_id on a plan source names the trade it was recorded for. It is optional, but send it whenever a report covers other trades. Neither the planned risk of the F01 trade nor an F02 rule may cite a plan named for another trade. A report with two plans named for the same trade is rejected, whether or not they are cited. An unnamed plan cannot be recognised as a duplicate, so this check does not cover it.

The plan of the F01 trade is the one its planned risk finding cites. If that finding cites none, it is the plan named for that trade. If no plan is named for it, every unnamed plan that no other F02 trade cites is treated as its plan. The report is then rejected when F02 marks the F01 trade no_applicable_rule, or assesses it without a planned_risk rule that cites such a plan. It is also rejected when F01 reports planned risk and such a plan has no stop, or when that finding cites no plan and several qualify. A lookup_failed outcome does not trigger the F02 rejection.

A report proves that the outcomes are distinct, that the counts match them and that an F01 closed trade inside the range is included. It does not carry the resolved selection, so it cannot show that a trade known only to F02 was left out. The F02 service must test that against its selection.

**F03 daily entries** — Report each session once and cite only fills executed in that session by Asia/Kolkata date. A fill at 2026-12-10T19:00:00Z belongs to 11 December. Frequency.check compares the count with an inclusive limit and carries threshold, rule_version, rule_effective_at and session_opens_at. The version effective when the session opened judges the whole session, so a change during the session applies from the next one. Omit check only when no entry limit applied. On the date a rule takes effect, an omission may be valid because the rule began after the open. The contract cannot tell that from a forgotten check, so the F03 service must test it. If the limit, count or opening time could not be determined, send check with state unknown and a reason. A pass or violation cites at least one source that was observed and available by the session open. An unknown check may cite nothing. If it does cite sources while the limit and the opening time are both known, the same condition applies. When the opening time is unknown, a known limit is accepted without evidence. The contract does not know which cited source is the rule. An earlier day summary therefore meets that test, and rule_effective_at may be earlier than the cited rule source. The F03 service must take both from the same rule version. The contract detects a superseded version only when another row of the same report cites the later one, so the F03 service must test its version selection.

F01 includes the cited timeline and comparisons. F02 records versioned assessments, compliance and coverage. Missing stop alone retains gross −4500.00, an unknown risk rule, structured unavailable limit_excess and coverage 0/1. F03 groups depend on the metric. For holding_seconds, after_win and after_loss mean winning and losing trades. For next_entry_inr they describe the preceding trade. F04 cites market evidence. Price bars give exchange, instrument_id, interval, adjustment_basis, OHLC decimal strings and volume. Source at marks close and available_at controls eligibility. For a fill, available_at is when its record became available, not when it was executed. The paper simulator records a fill as it executes it, so there available_at equals executed_at. The same holds for the seeded historical fills, such as those of Q-001. Never use the time at which a row was inserted. F05 proposal excess belongs in workflow_results.F05.limit_excess and remains separate from historical rule assessments.

**Legacy illustration for CompactReport only** — The following abbreviated projection is retained for reading older examples. Producers must use the full response above.

```json
{
  "investigation_id":"inv_001",
  "thread_id":"th_001",
  "trace_id":"tr_001",
  "revision":3,
  "status":"completed",
  "mode":"offline_replay",
  "as_of":"2026-12-15T12:00:00+05:30",
  "workflows":["F01","F02"],
  "findings":[
    {"kind":"gross_pnl","inr":"-4500.00","evidence":["E1","E2"]},
    {"kind":"planned_risk","inr":"2000.00","evidence":["E1","E3"]},
    {"kind":"limit_excess","inr":"1000.00","evidence":["E1","E3"]},
    {"kind":"loss_beyond_plan","inr":"2500.00","evidence":["E1","E2","E3"]}
  ],
  "sources":[
    {"id":"E1","ref":"fixture-v1/Q-001/buy","at":"2026-12-15T10:15:00+05:30"},
    {"id":"E2","ref":"fixture-v1/Q-001/sell","at":"2026-12-15T11:42:00+05:30"},
    {"id":"E3","ref":"fixture-v1/Q-001/plan-v1","at":"2026-12-15T10:10:00+05:30"}
  ],
  "limitations":["Gross amounts exclude charges. Exit price does not establish intent."]
}
```

For Q-001, E3 supplies the ₹1,480 stop and ₹1,000 ceiling. Include accessible evidence details in the actual source objects where permitted. Never expose filesystem paths or raw provider URLs as executable links. Each citation resolves inside its own report.

**POST /investigations/{id}/clarify** — Accept only the requested field, for example `{"expected_revision":4,"field":"trade_id","value":"Q-001"}`. Verify ownership and field schema, resume the same job and return the 202 envelope with a newer revision. Reject obsolete replies with 409. Maximum two clarification cycles. A follow-up after completion creates a new job via POST /investigations with the authorised thread_id.

**POST /investigations/{id}/cancel** — Empty body. A nonempty body returns 422. Return the investigation ID, revision and resulting status. Repeating a cancel on any terminal state preserves that state. The worker stops pending calls and ignores late results. No paper transaction is reversed.

## 6. Progress events

**GET /investigations/{id}/events** — Send Accept: text/event-stream via authenticated fetch. Return UTF-8 text/event-stream, disable buffering and omit secrets from URLs. IDs increase per investigation independently of state revision. Event data is JSON. Blank lines separate events.

```text
id: 1
event: queued
data: {"investigation_id":"inv_001"}

id: 2
event: workflow_started
data: {"workflow":"F01"}

id: 3
event: tool_completed
data: {"tool":"reconstruct","outcome":"ok","elapsed_ms":24}

id: 4
event: finding
data: {"kind":"gross_pnl","evidence":["E1","E2"]}

id: 5
event: workflow_started
data: {"workflow":"F02"}

id: 6
event: terminal
data: {"status":"completed","investigation_id":"inv_001"}

```

For a pause, emit needs_clarification with field, question and revision, then close. Terminal statuses are completed, partial, failed and cancelled. Close after one terminal event. Send comment heartbeats during inactivity. Resume with Last-Event-ID, 1 to 16 digits, and replay only later events. A malformed value returns 422. Deduplicate by investigation and sequence. If history is unavailable return 409 EVENT_WINDOW_EXPIRED before streaming. Fetch current report instead. A disconnected client does not cancel the investigation.

## 7. Errors, CLI and test gates

Only 422 VALIDATION_ERROR may include the optional fields array. See the [canonical validation error](../contracts/examples/validation-422.json). Supply 1–32 entries with an allowlisted schema path and machine code. Omit fields when absent. Map unknown keys to a safe enclosing path. On every route with query parameters, an unknown parameter is a 422 with path query and code unexpected_field, and a repeated parameter is a 422 with its own path and code duplicate, even when both values are equal. Never echo rejected values, arbitrary keys or raw exceptions. Header problems use the paths Idempotency-Key and Last-Event-ID. Missing and foreign resources retain the same generic 404. A malformed ID in the path returns that 404 too, never a 422.

```json
{"code":"PREVIEW_STALE","message":"The replay price changed. Review a new preview before confirming.","retryable":false,"trace_id":"tr_001"}
```

| HTTP | Handling |
|---|---|
| 401 / 403 | 401 for an invalid credential. 403 for a missing scope or a principal without an account, see [section 3](#3-access-and-portfolio). Reauthenticate or request appropriate access |
| 404 | Missing or foreign object. Do not expose owner information |
| 409 | State conflict. Refresh relevant data or reconcile the original key |
| 413 / 422 | Too large or invalid. Return safe field paths, never echoed secrets |
| 429 | Code RATE_LIMITED, as in the [example](../contracts/examples/error-429.json). Respect Retry-After. Bound total waiting by the investigation deadline |
| 500 / 503 | Unexpected failure or required dependency unavailable. Show trace ID. Reconcile uncertain writes before retry |

A contradiction or insufficient evidence is a valid finding. After 202, provider failures belong in job status and events. One investigation has at most 60 active seconds per execution window, three model attempts and eight logical tools across branches. Keep remaining call budgets on clarification. Retry only transient reads, at most twice.

### Example calls for the planned client

```bash
# The origin only. 8001 is the default API_PORT in .env.example. Port 8000 is internal to Compose.
ORIGIN=http://127.0.0.1:8001
curl -sS -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"workflows":["F01","F02"],"trade_ids":["Q-001"],"as_of":"2026-12-15T12:00:00+05:30"}' \
  "$ORIGIN/api/v1/investigations"
# Set ID to the returned investigation_id.
curl -N -H "Authorization: Bearer $TOKEN" "$ORIGIN/api/v1/investigations/$ID/events"
curl -sS -H "Authorization: Bearer $TOKEN" "$ORIGIN/api/v1/investigations/$ID"
quantora investigate --trade Q-001 --workflow F01,F02 --as-of 2026-12-15T12:00:00+05:30 --json
```

The CLI reads credentials from the environment. Proposed exit codes are 0 completed, 2 invalid request, 3 authentication or scope error, 4 incomplete or paused, 5 failed or cancelled. Emit machine-readable results to stdout and progress to stderr.

**Integration checks** — Test both credentials, ownership on every read and stream, strict envelope validation, SSE replay, stale confirmation, concurrent keys, missing quotes, 429, timeouts and unavailable model. Match Q-001 across REST, CLI, UI and the offline runner. Verify the dashboard displays incomplete results without interpreting null as zero. A second engineer should compare generated OpenAPI to this contract before independent frontend and backend changes merge.

## 8. Market data for the dashboard

Published in revision 1.0.0-draft.6, which has 15 operations and is not frozen. No handler exists yet. Both operations only read stored observations. No request to them ever contacts a market data provider, and neither does the browser.

**Access** — The account, its dataset and its replay clock come from the credential. There is no account, dataset, provider, mode or basis parameter. The scope is the existing portfolio:read, because the answer depends on the account's dataset and clock. F04 does not use these routes and keeps its own claim resolution. No agent tool calls them.

**Which instruments exist for an account** — An instrument is visible when the account's dataset holds at least one bar or quote for it, from the server's source for that dataset, with both observed and available times at or before replay_at. Everything else is not found: an unknown ID, an instrument that only another dataset covers, and one whose first observation is still in the replay future.

### GET /market/instruments

| Query | Rule |
|---|---|
| symbol_prefix | Optional, 1 to 32 characters without whitespace. An empty value, `symbol_prefix=`, is a 422 and does not mean no filter. Omit the parameter instead. Matches the start of the symbol literally and case-sensitively. `%` and `_` have no special meaning |

Sort by symbol, then instrument_id, in code point order. Return at most 100 and no cursor. If more than 100 match, return 422 with path symbol_prefix and code out_of_range, so the caller types more characters and never receives a shortened list. No match is 200 with items []. The example is the whole answer for the Q-001 account.

```json
{
  "dataset_id": "fixture-v1",
  "replay_at": "2026-12-15T12:00:00+05:30",
  "items": [
    {"instrument_id": "sim_abc", "exchange": "NSE", "symbol": "ABC", "currency": "INR"}
  ]
}
```

### GET /market/candles

| Query | Rule |
|---|---|
| instrument_id | Required |
| interval | Required. `1m` or `1d`, spelled as stored in interval_code |
| from_date, to_date | Required. Session dates in Asia/Kolkata, both inclusive. A bar belongs to the date on which it closes |
| as_of | Optional, defaults to replay_at. A later instant is a 422. Send `Z`, or encode the plus sign of an offset as `%2B` |

| Interval | Longest range, counting both dates | Bars in a full range |
|---|---|---|
| 1m | 2 calendar dates | 750 in two sessions of 09:15 to 15:30 |
| 1d | 366 calendar dates | At most 366 |

A longer range is a 422, never a shortened answer. No response holds more than 1,000 bars. Dates after as_of are allowed and simply add no bars.

`GET /market/candles?instrument_id=sim_abc&interval=1d&from_date=2026-12-10&to_date=2026-12-15&as_of=2026-12-15T12:00:00%2B05:30`

```json
{
  "instrument": {"instrument_id": "sim_abc", "exchange": "NSE", "symbol": "ABC", "currency": "INR"},
  "dataset_id": "fixture-v1",
  "interval": "1d",
  "from_date": "2026-12-10",
  "to_date": "2026-12-15",
  "as_of": "2026-12-15T12:00:00+05:30",
  "replay_at": "2026-12-15T12:00:00+05:30",
  "series": {
    "provider": "fixture-a",
    "mode": "offline_replay",
    "provenance": "synthetic",
    "adjustment_basis": "comparable"
  },
  "bars": [
    {"id": "b-fixture-v1-1d-20261210T1530", "at": "2026-12-10T15:30:00+05:30", "available_at": "2026-12-10T15:30:00+05:30", "open": "1474.00", "high": "1500.00", "low": "1468.00", "close": "1494.00", "volume": 419000},
    {"id": "b-fixture-v1-1d-20261211T1530", "at": "2026-12-11T15:30:00+05:30", "available_at": "2026-12-11T15:30:00+05:30", "open": "1494.00", "high": "1500.00", "low": "1472.00", "close": "1478.00", "volume": 420000},
    {"id": "b-fixture-v1-1d-20261214T1530", "at": "2026-12-14T15:30:00+05:30", "available_at": "2026-12-14T15:30:00+05:30", "open": "1478.00", "high": "1504.00", "low": "1472.00", "close": "1498.00", "volume": 421000}
  ]
}
```

There is no bar for 15 December, because at 12:00 that session has not closed.

- **Clock.** Return a bar only if its close and its available_at are both at or before as_of. When a bar has several revisions, the one with the latest available_at not after as_of wins, then the greatest source_revision in code point order. An earlier as_of therefore gives the same answer whenever it is asked.
- **Time.** `at` is the close and identifies the bar, as in Source.at. A 1m bar covers the minute up to and including `at`, so a fill at 10:15:00 belongs to the bar that closes at 10:15. A fill at the exact opening instant of a session, such as 09:15:00, belongs to the first bar. A fill without a bar has no chart marker, but its table still shows it. P2-02 must convert a source with another minute convention to this one. The open time is not stored and not sent.
- **Text of as_of.** Return it exactly as sent. When it was omitted, it equals replay_at. Compare instants, not their text.
- **Bars.** Ascending by `at`, no two alike. For 1d there is at most one bar for each Asia/Kolkata date, whatever its closing time. No rule depends on a 15:30 close. Prices use Price and volume uses Count, in shares. `id` is the stored observation and fixes the exact revision.
- **One series.** Every bar shares the provider, mode, provenance and adjustment basis in `series`. The server selects them. Bars from any other source are left out, never mixed in.
- **Labels.** mode is always offline_replay, and provenance is synthetic or permitted, meaning recorded data approved for use. **No value means live.** Show provenance beside the chart and call synthetic prices simulated. A future live source needs a new value and a new contract revision, so an older client refuses it instead of mislabelling it.

| What the user should see | Response |
|---|---|
| Candles | series set, bars filled |
| Empty: the series exists, but no bar closed in this range | 200, series set, bars [] |
| Unavailable: no bar of this interval is visible at as_of on any date | 200, series null, bars [] |
| No market data for this instrument in the dataset | 404 |
| Service failure | 500 or 503 |

**Gaps** — A missing bar is left out. Never fill, interpolate or carry a price forward. The contract cannot tell a minute without trades from missing data, so the client must not claim either. A 1d request does not build today's bar from 1m bars.

**Stale or partial** — No field says that a series is stale or partial. The server judges freshness by the [freshness policy](PROVIDER_ARCHITECTURE.md#freshness-policy), but its state names stay internal and never appear in a response. A weekend and a session whose bars are missing both give an empty range. The client shows the close of the last bar beside as_of and never calls a series current or complete.

**404 in the client** — When the user comes from a trade they own, show this 404 as no market data. The trade and its amounts stay visible. For any other ID say not found, because the cases look the same.

### Errors, headers and limits

Check in this order: credential, scope, account, parameters, as_of against the clock, then the instrument. A 422 therefore says nothing about whether an instrument exists.

| Failure | Status and code | fields |
|---|---|---|
| No credential, an invalid one or two of them | 401 | None |
| No portfolio:read, or no account | 403 | None |
| Missing parameter | 422 VALIDATION_ERROR | Its name, required |
| Malformed instrument_id or symbol_prefix, unknown interval | 422 VALIDATION_ERROR | Its name, invalid. A prefix over 32 characters is too_long |
| Malformed or impossible date or instant | 422 VALIDATION_ERROR | Its name, invalid_format |
| from_date after to_date | 422 VALIDATION_ERROR | to_date, conflict |
| Range too long for the interval | 422 VALIDATION_ERROR | to_date, out_of_range |
| as_of after replay_at | 422 VALIDATION_ERROR | as_of, out_of_range |
| More than 100 instruments match | 422 VALIDATION_ERROR | symbol_prefix, out_of_range |
| Repeated parameter, even with equal values | 422 VALIDATION_ERROR | Its name, duplicate |
| Unknown parameter, such as provider or account_id | 422 VALIDATION_ERROR | query, unexpected_field. The name is not repeated |
| Unknown instrument, or one not visible to this account | 404 NOT_FOUND, always the same body | None |
| A stored bar does not fit the wire types, two 1d bars share a date, or more than 1,000 bars are found | 500 | None. Never choose, drop, round or shorten |
| Database unavailable | 503 | None |

A malformed ID in the query is a 422, as in a command body. Only an ID in the path turns into a 404. A principal without an account never receives this 404. It gets the 403 of [section 3](#3-access-and-portfolio).

```json
{
  "code": "VALIDATION_ERROR",
  "message": "Check the indicated fields.",
  "retryable": false,
  "trace_id": "tr_005",
  "fields": [{"path": "as_of", "code": "out_of_range"}]
}
```

- **Headers.** X-Request-ID and Cache-Control: no-store, as for all account data. [Browser access](#browser-access) applies. No ETag. A server cache never changes this.
- **HEAD.** If the server answers HEAD, it runs the same checks as GET and returns the same status and headers without a body. Otherwise it returns 405. HEAD is not a separate operation and is not in the export. P2-01 tests it on the locked framework version.
- **Rate.** No quota and no 429, as for GET /portfolio and GET /trades. The work is a small fixed number of bounded queries and never spends a provider's quota. Adding a quota later is a contract change.
- **Size.** The largest answer has 1,000 bars, about 0.2 MiB with the seeded IDs, against the client's safety limit of 16 MiB. The contract sets no general limit for a response or an event frame yet.
