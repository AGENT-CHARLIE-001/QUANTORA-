# QUANTORA · Database schema

**ARGUS v1 · PostgreSQL · 29 December 2026**<br>
Implementation contract for the local paper-trading release. Alembic revisions 0001 and 0002 apply the tables, keys and indexes below. Revision 0003, written in P2-01, changes default rights only, see [section 5](#5-redis-and-migrations). The LangGraph checkpoint tables are not applied yet. The access code of P2-01 uses Redis for the login limit and for the readiness check of GET /health, which writes a counter. It also provides the investigation counter, which no route calls yet. No code uses the market cache or stream keys. Rules marked as service work are requirements, not schema.

[API contracts](API_CONTRACTS.md) · [Low-level design](LLD.md) · [High-level design](HLD.md) · [Feature cases](QUANTORA-Feature-Specifications.md)

## 1. Storage rules

PostgreSQL is the authority for balances, rules, executions, evidence and job state. Redis holds disposable permitted cache entries and quota counters. Losing Redis must never lose a transaction or authorise an order.

- **Notation.** Each table lists its primary key first. Primary keys ending in _id use the id alias unless otherwise typed. Unmarked columns are NOT NULL. A trailing `?` means nullable. Every table except association tables also has `created_at timestamptz DEFAULT now()`. Foreign keys use RESTRICT unless an explicit purge job deletes children first.
- **Types.** `id` means an opaque TEXT identifier, generated server-side from a prefix and UUID, with fixed IDs reserved for isolated fixtures. `time` means TIMESTAMPTZ, `money6` means NUMERIC(20,6), `qty` means BIGINT, `rev` means positive BIGINT and `json` means JSONB validated against a versioned Pydantic schema. These are notation aliases, not SQL type names. Use TEXT with named CHECK constraints for enums. Reject non-finite values and excessive input scale before storage.
- **Time.** Server UTC controls leases, deadlines and preview expiry. Exchange session dates use Asia/Kolkata and the dataset's session calendar. Replay time never changes a credential's lifetime. Store source observation and availability times separately. Never reconstruct an earlier decision from a later revision.
- **Money.** Use Decimal, never binary floats for ledger values. Round half-up to paise at presentation. Keep exact quantity-weighted costs until final display. All v1 cash is INR. Use signed cash deltas and positive whole quantities.
- **Isolation.** Resolve a single active simulation account from the authenticated principal in v1. Include account_id in all owned child lookups. Create UNIQUE(account_id, id) on each account-owned parent targeted by a composite foreign key. Reference both columns from children, including rule, position, preview, thread and investigation links. Ownership failures return the same result as missing data.
- **Identity versus provenance.** IDs never convey access. Label seed rows historical, simulated or recorded replay. No provider tokens, uploaded statements, model reasoning or unsanitised payloads in JSON columns, logs or checkpoints.

## 2. Entity relationships

### Account and execution path

```mermaid
erDiagram
    PRINCIPALS ||--o{ API_KEYS : owns
    PRINCIPALS ||--o| ACCOUNTS : operates
    ACCOUNTS ||--o{ RULE_VERSIONS : configures
    ACCOUNTS ||--o{ POSITIONS : holds
    ACCOUNTS ||--o{ PREVIEWS : requests
    RULE_VERSIONS ||--o{ PREVIEWS : governs
    PREVIEWS o|--o| PAPER_ORDERS : authorises
    POSITIONS ||--o{ PAPER_ORDERS : groups
    PAPER_ORDERS ||--|{ FILLS : executes
    FILLS ||--|| LEDGER : posts
    POSITIONS ||--o| PLAN_SNAPSHOTS : preserves
    RULE_VERSIONS ||--o{ PLAN_SNAPSHOTS : identifies
    PAPER_ORDERS o|--o| COMMAND_RECEIPTS : confirms
```

The diagram shows committed executions. An initial deposit is accounts.opening_cash. A receipt may also represent a replay advance. Historical seeds and automatic exits have no user preview.

### Investigation path

```mermaid
erDiagram
    ACCOUNTS ||--o{ THREADS : owns
    THREADS ||--o{ INVESTIGATIONS : groups
    INVESTIGATIONS ||--|{ INVESTIGATION_EVENTS : emits
    INVESTIGATIONS ||--o| REPORTS : produces
    INVESTIGATIONS ||--o{ EVIDENCE : cites
    INVESTIGATIONS ||--o{ TOOL_RUNS : records
    INSTRUMENTS ||--o{ OBSERVATIONS : identifies
    OBSERVATIONS o|--o{ EVIDENCE : supports
```

## 3. Logical tables

### Identity and market time

| Table | Columns after primary key | Constraints and access paths |
|---|---|---|
| principals · principal_id | login TEXT, password_hash TEXT, role TEXT, active BOOL, token_version rev | Unique normalised login. Role learner or reviewer. Generate local credentials at setup |
| api_keys · key_id | principal_id id, digest TEXT, scopes TEXT[], expires_at time?, revoked_at time? | FK principals, unique digest, index principal_id. Never store plaintext keys |
| accounts · account_id | principal_id id, dataset_id id, opening_cash money6, cash money6, replay_at time, revision rev | Unique principal_id, FK principals and datasets. Both cash values ≥ 0. Revision starts at 1 |
| datasets · dataset_id | name TEXT, version TEXT, provenance TEXT, content_hash TEXT | Unique name and version. Immutable dataset. Provenance synthetic or permitted |
| sessions · dataset_id + session_date DATE | opens_at time, closes_at time | FK datasets. Open precedes close. Only scheduled sessions appear |
| instruments · instrument_id | exchange TEXT, symbol TEXT, isin TEXT?, currency TEXT | Unique exchange and symbol in initial universe. NSE and INR only. Use stable ID for joins |
| observations · observation_id | dataset_id id, instrument_id id, provider TEXT, mode TEXT, kind TEXT, interval_code TEXT, basis TEXT, observed_at time, available_at time, source_revision TEXT, data json | FKs datasets and instruments. Unique dataset, instrument, provider, mode, kind, interval, basis, observed_at and source_revision. Index same dimensions with descending observation and availability times |

**Observation contract.** Candle data has open, high, low, close and nonnegative volume. Enforce low ≤ open and close ≤ high, low ≤ close and open ≤ high. For bars, observed_at is bar close. Actions carry an event identifier in source_revision plus type, ex-date and ratio where relevant. No rule says how a corrected action is recognised, so a read returns every action row visible by available_at, with its available_at and source_revision, and chooses none. The rule that the greatest source_revision wins applies to bars and quotes only. Use an explicit interval value such as event for non-bars. Never mix exchanges, adjustment bases or intervals. Persist only eligible source data. For prohibited retention, process transiently and retain a permitted reference or mark unavailable.

For each bar, filter by dataset, source, basis and interval, then require both observed_at and available_at ≤ the requested cut-off. Take the latest visible revision per bar before selecting the last 20. Tie-break deterministically by source_revision. An SMA history request cannot include the current unfinished candle.

**Dashboard reads** — The queries of `GET /market/instruments` and `GET /market/candles` are in P2-02. Their handlers follow in P2-07. `ix_observations_as_of` serves both, so they need no new index or migration. Any query that wants a price must filter on `kind = 'quote'`. Once bars are stored, the newest observation is often a bar.

**Daily bars** — A series has at most one 1d bar per Asia/Kolkata date, apart from later revisions of that bar. The table does not enforce this, because its unique key uses the exact close time. P2-02 must detect two different closes on one date, return 500 and never choose one.

**Seeded datasets** — After P2-00-FIX, any change to the content of a seeded dataset needs a new dataset ID. `content_hash` covers its sessions and observations and a dataset row is immutable, so never change the content under an existing ID.

### Rules and paper trading

| Table | Columns after primary key | Constraints and access paths |
|---|---|---|
| rule_versions · rule_id | account_id id, version rev, effective_at time, config json | Unique (account_id, version) and (account_id, effective_at). Append only, no backdating |
| positions · trade_id | account_id id, instrument_id id, segment TEXT, state TEXT, original_qty qty, open_qty qty, opened_at time, closed_at time?, origin TEXT | Segment intraday or delivery. State open, unresolved or closed. One open/unresolved position per account, instrument and segment |
| plan_snapshots · plan_id | account_id id, trade_id id, rule_id id, decision_at time, stop money6?, inputs json | Unique trade_id. Missing historical stop yields unknown. Reference effective rule and preserve entry inputs |
| previews · preview_id | account_id id, principal_id id, instrument_id id, trade_id id?, side TEXT, segment TEXT, quantity qty, stop money6?, rule_id id, quote_id id, price money6, replay_at time, account_revision rev, expires_at time, consumed_at time? | Only executable previews. FK quote_id to immutable simulated observations. Sell requires trade_id. Index account and expiry |
| paper_orders · order_id | account_id id, trade_id id, preview_id id?, side TEXT, quantity qty, origin TEXT, executed_at time, auto_close_key TEXT? | Side buy or sell. Unique non-null preview_id and auto_close_key. User origin requires preview. Seed and session_close cannot carry one. Index ix_paper_orders_trade on account_id, trade_id finds the orders of one position |
| fills · fill_id | account_id id, order_id id, provider TEXT, execution_id TEXT, quantity qty, price money6, executed_at time | Unique (account_id, provider, execution_id). Index order_id, executed_at, fill_id. Require consistent duplicate content |
| ledger · entry_id | account_id id, fill_id id, cash_delta money6, posted_at time | Unique fill_id, append only. Index account_id, posted_at, entry_id. cash_delta equals the fill's quantity × price exactly, negative for a buy and positive for a sell. A database trigger rejects any other amount for every role. V1 has no fees or slippage. Charges would need their own reviewed schema change |
| command_receipts · principal_id + operation TEXT + idempotency_key TEXT | account_id id, request_hash TEXT, order_id id?, status_code SMALLINT?, response json?, committed_at time? | Unique non-null order_id. Null result fields allowed only in an uncommitted reservation. Reject incomplete receipts at transaction end |

All execution quantities and prices are positive. Require 0 ≤ open_qty ≤ original_qty. Closed implies zero remaining and a closing time. Live v1 commands open or close a whole position. Seed imports may contain multiple fills. A trade ID identifies one position lifecycle, distinct from an order or fill. The public IDs for Q-001 map directly to seeded records. Seed Q-001 at a replay instant after its exit. Keep the fresh preview scenario in a separate account. For each replay advance, select the latest visible simulated quote deterministically and update the account revision. Bind each preview to this immutable quote ID.

**Additional keys.** Add UNIQUE(principal_id, account_id) on accounts and enforce that pair on previews and receipts. Reference the owned order from fills and owned fill from ledger. Enforce the matching instrument, segment and side across linked commands in the service transaction. Add indexes for foreign keys used in joins and for paginated (account_id, opened_at DESC, trade_id DESC).

```sql
CREATE UNIQUE INDEX uq_positions_active
ON positions (account_id, instrument_id, segment)
WHERE state IN ('open', 'unresolved');

CREATE INDEX ix_rules_as_of
ON rule_versions (account_id, effective_at DESC);
```

### ARGUS state and evidence

| Table | Columns after primary key | Constraints and access paths |
|---|---|---|
| threads · thread_id | account_id id, updated_at time | Owner-bound. Index account_id, updated_at |
| investigations · investigation_id | account_id id, thread_id id, trace_id id, mode TEXT, dataset_id id, as_of time, status TEXT, revision rev, request json, workflows TEXT[], versions json, remaining_models INT, remaining_tools INT, clarifications INT, pending_field TEXT?, deadline_at time?, lease_owner TEXT?, lease_epoch BIGINT, lease_until time?, last_seq BIGINT, finished_at time?, error json? | Unique trace_id. error is present exactly when status is failed. Remaining counters never negative. Check 0–2 clarifications. Index status and created_at for queued jobs, lease_until for running jobs, account and created_at for history. Index ix_investigations_thread on account_id, thread_id finds the jobs of one thread |
| investigation_events · investigation_id + seq BIGINT | account_id id, kind TEXT, payload json | Positive monotonic seq per job. Increment last_seq and append under the same row lock. Partial unique index uq_investigation_events_terminal on investigation_id where kind is terminal refuses a second terminal event. It does not refuse another kind of event after the terminal one, which the job service must prevent |
| reports · investigation_id | account_id id, schema_version TEXT, body json, mode TEXT | One immutable final report for completed or partial investigations. Body contains findings, per-workflow outcomes and limitations |
| evidence · investigation_id + evidence_id TEXT | account_id id, observation_id id?, ref TEXT, source_at time, available_at time, purpose TEXT, snapshot json? | Unique IDs per report. Purpose decision or outcome. Snapshot only where permitted. Ref may identify a fill or plan. Index ix_evidence_observation on observation_id finds the evidence that cites an observation. It has no account, so a query must still filter by owner |
| tool_runs · run_id | account_id id, investigation_id id, logical_call_id id, attempt INT, alias TEXT, outcome TEXT, elapsed_ms INT, reason_code TEXT? | Unique investigation, logical call and attempt. Record all attempts, no raw arguments |
| LangGraph checkpoint tables, not applied | Managed by the PostgreSQL checkpointer | Separate namespace and setup step. Map authorised job to internal checkpoint key. Never use client checkpoint IDs. See checkpoint storage below |

Use the status and event enumerations in [API contracts](API_CONTRACTS.md). No direct updates to terminal jobs. Every source ID in a final report must belong to that investigation. Check references and source eligibility before committing report and terminal event together. Job state wins over a stale checkpoint.

**Failed jobs.** `error` is an object with exactly these keys. The API adds trace_id from its own column.

| Key | Rule |
|---|---|
| code | String of 1 to 64 characters with no whitespace, U+0001 to U+001F or U+007F, as in the contract Id. The control characters U+0080 to U+009F are accepted, except U+0085, which counts as whitespace |
| message | String of at most 500 characters with at least one that is not whitespace |
| retryable | JSON boolean |

- Characters are Unicode code points. JSON null, other types and missing or extra keys are rejected. Every other status keeps SQL NULL.
- Set status, finished_at and error in one UPDATE. Status alone and error alone both violate the check, and a finished row rejects every later update, including a changed error.
- The database cannot tell whether a message is safe. The service must choose from fixed messages and never store exception text, stack traces, provider responses, credentials or model reasoning. P2-05 and P3-02 must test this.
- A refused write can still disclose text. When the check rejects `error`, the driver exception and the PostgreSQL log repeat about its first 64 bytes, even though the engine hides parameters. P2-05 and P3-02 log only the constraint name and SQLSTATE, and test a refused write with a canary.
- Migration 0002 stops without changes if a failed job already exists, because it cannot know the reason. Its downgrade stops if any error is stored.

**Checkpoint storage.** These are requirements for P3-01 and P3-02. No agent or checkpointer exists yet.

- A checkpoint holds only the fields in the [state table](AGENT_WORKFLOWS.md#2-state-and-concurrency). Never store agent message history, prompts or provider payloads.
- Set `checkpointer=False` explicitly on the Deep Agents parent. With the default setting it inherits the checkpointer of the surrounding graph and saves the user's question. P3-01 proves this on PostgreSQL.
- [Workflow recovery](TOOL_PERMISSIONS.md#workflow-recovery) is the one recovery rule. The investigations table has no column for a started workflow or for the account revision that F05 pins. A reviewed migration must add both to the job record before P3-01, owner CA-01. It is not implemented.
- The schema has no place for the result of one tool call inside an interrupted workflow. `tool_runs` records outcomes only and `evidence` is not linked to a call. P3-02 defines where it is kept. Until then, treat such a call as having no stored result.

## 4. Transactions and recovery

### Paper confirmation

1. Validate principal, scope, consent and canonical payload. Within one transaction reserve the unique receipt key using INSERT ON CONFLICT DO NOTHING. A competing request waits for the outcome. Return the original response for the same hash before checking expiry. A different hash returns 409.
2. Reserve the receipt first, then lock account, preview and position in that order with SELECT … FOR NO KEY UPDATE. Do not use FOR UPDATE on the account: inserting the receipt already holds a KEY SHARE lock on it through the foreign key, so two confirmations that both ask for FOR UPDATE deadlock. FOR NO KEY UPDATE still serialises writers. All replay, rule and position writers lock the account first among these mutable rows. Rule versions, plans and observations are immutable and need no lock. Use READ COMMITTED and read the account and preview again after the lock is granted, because a waiting transaction must see what the winner committed. Then check server expiry, consumption, revisions and the quote bound to the replay instant. A losing confirmation rolls back its receipt reservation and returns 409, PREVIEW_CONSUMED for a consumed preview and PREVIEW_STALE for an expired or changed one. No model, Redis or network call belongs inside the transaction.
3. Recompute eligibility from the locked inputs. Insert position and plan as needed, order, fill and ledger. Update cash, position, preview consumption and revision. Finalise receipt before commit. Roll back the entire reservation on rejection.
4. A lost response is reconciled with the original key. Automatic close uses a stable account, trade and session key. Advance the clock and process boundary events atomically. An absent eligible close changes intraday state to unresolved and blocks dependent entries. No synthetic price substitution.

**Reconciliation.** Opening cash plus all ledger deltas equals current cash. Fill totals equal order quantity. Entry quantity less exits equals open quantity. For historical portfolio queries use execution time, not the time a seed was imported. Mark an incomplete valuation explicitly.

The database does not compare cash with the ledger, and the application role can change `accounts.cash` alone. P2-04 must check that both agree inside the transaction that changes them, roll back on a difference and test that case (I-6).

### Service and database boundary

Keys, foreign keys, checks and triggers hold for every role. The paper and job rules below stay in a service transaction. The schema alone accepts a violation of each one, so the owning task must test each against PostgreSQL.

| Owner | Responsibility outside the schema |
|---|---|
| Every service, P2-01, P2-04 and P2-05 | Account ownership. There is no row-level security, so the application role can read and update every account's rows. Take the account from the authenticated context, never from the request, and put an owner check on every business read and write. Test across accounts |
| Access and reads P2-01, paper service P2-04, job service P2-05 | A cited quote or observation belongs to the authorised account's dataset. The foreign keys only prove that it exists. Test across datasets |
| Paper service, P2-04 | One fill per simulated user order, tested first. Every order has its fill. Cash equals opening cash plus ledger. No order on a consumed preview. The preview price equals its quote. No backdated rule. open_qty never increases |
| Job service, P2-05 and P3-02 | A failure is one UPDATE with a fixed safe message. Events in sequence and none after a terminal event. No evidence or report added to a finished job. Call counters never rise. The lease epoch never falls |
| Setup role, P2-01 | Creates the reviewer, passwords and API keys. The application role cannot |
| Market adapter, P2-02 | Defines how connected observations are stored. The application role cannot insert them |

The application role may read password_hash and key digests, because login and key lookup need them. Never return or log either value.

### Investigation scheduling

Claim queued or lease-expired jobs with FOR UPDATE SKIP LOCKED. Commit a new lease epoch before dispatch. Proposed lease 15 seconds, renewal every 5 seconds. A conditional update must match the active epoch and status. Decrement shared budgets before dispatch. Use one SQLAlchemy session per concurrent task. Cancellation and completion compete for the same row. Only the winner publishes a terminal event. A worker reclaiming a job preserves consumed budgets. A clarification clears the lease and pauses the deadline until an authorised reply.

## 5. Redis and migrations

| Key family | Contents | Default policy |
|---|---|---|
| q:v1:market:{provider}:{mode}:{dataset_id}:{instrument_id}:{digest} | Permitted market observations. See the cache contract below | Proposed TTL 10 seconds for permitted quotes, 15 minutes for immutable bars. Expiry never proves freshness. Bypass for unapproved data |
| q:v1:limit:{principal}:{route}:{window} | Per-principal counters | Expire with quota window. Fail closed on unavailable enforcement |
| q:v1:login:{source}:{digest}:{window} | Login attempts per source and login name, counted before any principal is known | Expire with quota window. Fail closed on unavailable enforcement |
| q:v1:stream:{principal}:{connection} | SSE slot lease | Expiring lease renewed by heartbeat. Release on disconnect |

**Prefix** — Every key, of every family, starts with the value of `REDIS_PREFIX`, directly in front of `q:v1:`. Nothing is added between them, so the prefix brings its own final colon. With `REDIS_PREFIX=quantora:local:` a stream slot is `quantora:local:q:v1:stream:{principal}:{connection}`. The keys in this document leave the prefix out. Compose requires the setting. Give each checkout its own value. It prevents collisions and is not access control.

**Login key** — The source is the network address that the backend itself sees, percent-encoded because IPv6 contains colons. Never take it from a forwarded address header sent by a client. The digest is plain SHA-256 of the login name, trimmed and in lower case as the account lookup uses it. It is not made with JWT_SIGNING_KEY. Anyone who guesses a name can compute its digest, so it is not a secret. Never put the login name itself or the password in a key.

**Login limit** — The Compose proxy forwards plain TCP. CA-01 measured that the backend sees only the address of the proxy, for every client. A limit per source alone would let one user lock out all others, so the count is per source and login name, with no separate count per source. Known and unknown names are treated the same. A small bound limits simultaneous password checks, and a full bound gives 503. The number of attempts is in [API contracts §1](API_CONTRACTS.md#1-conventions), the bound under POST /auth/token in [§3](API_CONTRACTS.md#3-access-and-portfolio).

Two limits are accepted for the loopback demo only and must be settled before any network exposure:

- One login name can be blocked for as long as attempts on it continue, and for up to a minute after.
- Attempts that change the name each time have no limit, so a flood can briefly refuse every login.

A Redis restart cannot invalidate a receipt, alter a replay clock or become the source of a price used in confirmation. Cache failure and quota failure are separate conditions.

**Cache contract** — Use one key namespace for all market data: `q:v1:market:{provider}:{mode}:{dataset_id}:{instrument_id}:{digest}`. Percent-encode each ID, so that a colon inside one cannot imitate another key. The digest is SHA-256 over canonical JSON of the dataset content_hash, exchange, kind, interval, adjustment basis, time range, effective as_of, source revision policy and, for data limited to one account, the account. Look up a key only after authorising the account and its dataset. Never share private keys across accounts. Offline replay needs no cache, because PostgreSQL holds the rows. No cache entry may supply future data. Cache expiry is a performance setting. A fresh cache hit still needs a source-time check. Disable caching where retention is unapproved. Use the authoritative simulated quote revision inside order transactions.

**Redis limits, P2-01** — Compose sets 256 MB with `noeviction`, a provisional value (I-2). A full Redis therefore refuses writes and evicts nothing. A refused quota or stream write denies the request and never lifts a limit. A refused cache write only skips the cache. Redis has no password and is safe only while it stays unpublished on the private local network. Any other deployment needs the controls in [security §6](SECURITY.md#6-data-handling-and-operations) first.

**Database timeouts, P2-01** — The application engine sets these limits (I-3): 5 seconds to connect, 5 seconds to wait for a pooled connection, 3 seconds for a lock and 10 seconds for a statement. PostgreSQL applies the lock and statement limits itself, which does not help when the server is frozen. So the client also stops waiting for an answer after 11 seconds and drops the connection.

None may run past the remaining request or job deadline. The shared request boundary ends a request after 13 seconds with 503, except for the body of a stream. A job must set its own deadline around its database work. After a deadline, leaving a database block can take up to 0.5 seconds more. Test with a frozen server.

**Default rights, P2-01** — Revision 0003, `0003_private_functions.py`, follows 0002. PostgreSQL lets every role execute a new function. After 0003, a function that quantora_migrator creates is not executable by PUBLIC, so a later migration must grant what the application needs. It changes no table, column or data. The downgrade restores the PostgreSQL default for functions created afterwards.

The right to create temporary tables is not part of the migration, because the migration role does not own the database. The Compose script `02-rights.sh` removes it when a volume is created. A volume that existed before the script needs it once. This keeps all data, and repeating it changes nothing. Set JWT_SIGNING_KEY in .env first, then run `docker compose up -d --wait postgres`, then `docker compose exec -T postgres sh /docker-entrypoint-initdb.d/02-rights.sh`.

Use one Alembic migration owner. Create identity and market tables before paper tables, then jobs and evidence. Run checkpointer setup separately. Test empty upgrade and upgrade from the last accepted revision. Apply additive changes, backfill and validate before tightening constraints. Never run destructive rollback on a populated volume without a tested restore. Reset only the explicitly selected synthetic dataset and account.

**Required PostgreSQL tests** — Race two keys on one preview, repeat an identical key after expiry, interrupt a transaction after inserting a fill, advance a session twice, submit a foreign thread ID, reclaim an expired worker and attempt a stale terminal write. Verify ledger totals and one terminal event directly in the database.

[PostgreSQL row locking](https://www.postgresql.org/docs/current/explicit-locking.html) · [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
