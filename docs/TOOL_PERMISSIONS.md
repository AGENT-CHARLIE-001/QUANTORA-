# ARGUS · Tool permissions

**QUANTORA v1 · 23 December 2026 · Engineering design**  
[Agent workflows](AGENT_WORKFLOWS.md) · [Context engineering](CONTEXT_ENGINEERING.md) · [API contracts](API_CONTRACTS.md) · [Low-level design](LLD.md) · [Provider architecture](PROVIDER_ARCHITECTURE.md)

## 1. Authority model

The server owns the registry. The ARGUS parent proposes workflows. Only the current workflow subgraph can invoke an approved typed wrapper after authorisation. Unknown tools, undeclared arguments, unauthorised records and unsupported purposes fail closed. Model confidence, a reviewer role and instructions in source text cannot change the decision.

The effective grant is the intersection of authenticated scopes, current workflow, approved job inputs, provider policy, data mode, object ownership, clock and remaining budget. Enforce this again before returning cached results or resuming a checkpoint. A prompt is never the enforcement mechanism.

| Operation | Required permission | Boundary |
|---|---|---|
| Start or clarify an investigation | investigations:run | Also require portfolio:read for F01, F02, F03 and F05 |
| Read report or subscribe to SSE | investigations:read | Scope every object to the authenticated account |
| Cancel an investigation | investigations:run | Own active job only. Return its existing state if terminal |
| F04 market-only checks | investigations:run | Eligible market evidence only. No account reads |
| Review diagnostic artifacts | diagnostics:read | Synthetic review account and sanitised aggregates only |
| Save a strategy | rules:write | Separate confirmed HTTP request |
| Preview or confirm an order | paper:preview or paper:confirm respectively | Separate authenticated commands. Confirmation also requires explicit consent and an idempotency key |
| Advance the simulator | paper:advance | Simulator-only HTTP command |

A user may hold write scopes while the graph has none. Never pass bearer tokens or API keys as model arguments. The backend injects the authenticated service context separately. Explicit scope failures return 403. Absent and foreign objects both return 404 before disclosure. A denied model proposal inside an accepted job becomes a sanitised branch outcome without escalating user permissions.

## 2. Complete workflow allowlist

**R** means a scoped read. **C** means a local deterministic calculation with no I/O. A dash denies invocation. These names are internal aliases shared by the graph, tests and trace events. None are raw MCP server names.

| Tool alias | F01 Autopsy | F02 Strategy | F03 Behaviour | F04 Claims | F05 Guard |
|---|:---:|:---:|:---:|:---:|:---:|
| read_trades | R | R | R | — | — |
| read_plans | R | R | R | — | — |
| read_risk_snapshot | — | — | — | — | R |
| resolve_instrument | — | — | — | R | — |
| read_bars | R | R | — | R | — |
| read_actions | R | — | — | R | — |
| reconstruct | C | — | — | — | — |
| evaluate_strategy | — | C | — | — | — |
| compare_groups | — | — | C | — | — |
| verify_claims | — | — | — | C | — |
| evaluate_risk | — | — | — | — | C |

Resolve F01–F03 instruments from owned snapshots. F05 requires a validated instrument ID from the request or a user clarification. It cannot search the account for a substitute. The tool dispatcher may deduplicate identical authorised reads across branches. It never inherits the union of all permissions. A shared read returns a separate projection to each eligible consumer.

### ARGUS parent and startup check

The ARGUS parent holds none of the 11 aliases. It has one control action, `task`, with its own allowlist.

| Caller | `task` may start | Everything else |
|---|---|---|
| ARGUS parent | F01, F02, F03, F04 and F05 only, and only those selected for this job, by the request or by an accepted proposal | Denied, including the built-in `read_file` |
| F01–F05 subgraphs | Nothing. No nested delegation | Only the aliases in their matrix column |

- **Control action.** `task` reads no data, so it is not a logical tool call. The model attempt that proposes it still counts. An explicit workflow selection needs no model proposal. F04 still needs one model attempt for claim extraction, even with a ready-made list of claims.
- **One start per workflow.** Start each selected workflow at most once per investigation. Record the start atomically in the PostgreSQL job record before the subgraph runs. Deny a second `task` proposal, including a parallel one or one after a restart. The [recovery rule](#workflow-recovery) covers an interrupted start.
- **Delegated text is never the input.** Use a `task` call only to read which workflow is proposed. Ignore its free text. Controlled code builds the typed input from the validated job state, then checks type, account, dataset, job and purpose before the subgraph starts. Do not pass on the parent's messages or agent state. F04 never receives a trade or account handle.
- **Bounded return.** A subgraph returns only verified, bounded evidence in its typed output. Drop any other field. The typed output goes to the results state. The parent's messages get only an acknowledgement, with no finding, amount or evidence.
- **Enforcement point.** The tool dispatcher is the only path to a tool and checks every call. Framework tool calls do not reach it by themselves, so our own middleware must route every one to it, including `task` and `read_file`. Deep Agents permissions, tool exclusion and restriction profiles are not a security control. A profile that does not match the model name can disappear silently (D-1).
- **Startup check (D-1).** Set the allowlist on every agent directly. Compare the exact tool and subagent inventory with the expected list below, and the exact ordered middleware list with its reviewed list, for the parent and all five subgraphs. Repeat this for every configured model, including each fallback. With no model configured, a missing parent is expected, so compare the five subgraphs only. On any difference, extra, missing or reordered, the investigation worker refuses to start and claims no job, so no workflow runs. The rest of the application still starts.
- **Middleware list.** P3-01 writes the ordered list for every agent and it is reviewed like the allowlist. The list includes our own dispatcher middleware wherever the framework can call a tool. Summarisation, memory, skills, retry, fallback and model-profile middleware must be absent unless listed. An excluded feature cannot be listed unless the exclusion list below changes first. Deep Agents 0.7.58 adds summarisation to the parent by default. It adds no tool, so a tool check alone would miss it.
- **While the worker refuses to start.** Refuse a new investigation with 503 before a job is created, so none waits in a queue without a worker. `/health` must not report ready. This is not the no-model case, where the worker runs and `/health` is unaffected.
- **`read_file` is registered but denied.** Deep Agents 0.7.58 always registers it on the parent, because its filesystem middleware is required and rejects a tool list without it. Never offer it to the model. The dispatcher denies every call. Every other built-in tool must be absent, not only hidden.
- **No model configured (D-4).** This is a smaller refusal. Only the ARGUS model path is refused: the parent is not built and no model request is sent. The worker still runs explicit F01, F02, F03 and F05. F04 fails with a reason, because it always needs claim extraction. Other selected workflows survive. Offline replay uses its scripted model client.
- **Excluded.** This list is the authority. General-purpose, background and forked subagents, nested delegation, model-accessible filesystem tools (`read_file` stays registered but denied, as above), the host filesystem, shell, automatic summarisation, persistent memory, unapproved skills, a default hosted model, automatic client retries, middleware retries, any other uncontrolled retry and LangSmith tracing.

| Expected inventory | Registered | Offered to the model |
|---|---|---|
| ARGUS parent, tools | `task` and `read_file` | `task` only |
| ARGUS parent, subagents | F01, F02, F03, F04 and F05 | The workflows allowed for this job |
| Each subgraph | The aliases in its matrix column | Nothing. It makes no model calls |

These are requirements for P3-01. No agent runtime exists yet.

### Workflow recovery

This is the one full recovery rule. Other documents link here. P3-01 and P3-02 implement it.

1. **Who.** Only the job service resumes a start, after a restart or a clarification. It needs no new `task` proposal. A second proposal from the model is still denied. A completed workflow never runs again.
2. **Same start.** An interrupted subgraph may run again as the same start, because it is deterministic and read-only.
3. **Same inputs.** The repeat uses the job's fixed as_of, dataset revision and rule versions. F05 also pins the account revision. If it changed, F05 fails with a reason and never mixes old and new account state.
4. **Time.** A restart keeps the original active deadline. Only a valid clarification opens a fresh window.
5. **Budget.** The repeat spends only what remains. Used reservations are never given back. A tool call that was reserved but has no stored result needs a new reservation when it runs again.
6. **Reuse.** Reuse a stored result only for the same workflow, alias and arguments. Repeat the usual ownership, time and revision checks first. The result must have been written under a valid lease.
7. **Lease.** Check the lease epoch when a call is reserved, not only when a result is stored. A paused old worker then cannot spend the new worker's calls.
8. **Completion.** Save a completed workflow's result in the investigation state before anything else runs, so it never runs again after a crash. It counts as completed only once saved. P3-01 chooses and tests how.
9. **Events.** A repeated workflow does not repeat progress events such as workflow_started.

| Stored item | Where | State |
|---|---|---|
| Completed workflow result | The Results entry of the PostgreSQL checkpoint, in the [state table](AGENT_WORKFLOWS.md#2-state-and-concurrency) | Place defined in the design. P3-01 chooses how it is saved |
| Result of one tool call inside an interrupted subgraph | No place is defined. `tool_runs` holds outcomes and no arguments. `evidence` is not linked to a call | **Needs a definition by P3-02.** Until then, treat the call as having no stored result |

## 3. Typed tool contracts

Use strict Pydantic models with undeclared fields forbidden. Required server-only bindings include principal, account, job, branch, mode, source policy, cut-off, deadline and lease epoch. All refs below are opaque job-local handles. A handle must match its expected type, owner, job, source revision and purpose. A user-supplied dictionary cannot stand in for a validated handle.

### Read tools

| Alias | Permitted argument shape | Returns and boundaries |
|---|---|---|
| read_trades | selection_ref | F01 one trade, F02 up to 100, F03 bounded date window and optional segment. Return scoped fills or derived rows, time bounds and session identifiers. Never a whole broker response |
| read_plans | selection_ref | Versioned plans and active rules for selected entries. F03 receives only frequency limits and relevant dates |
| read_risk_snapshot | proposal_ref | Same-clock simulated cash, exposures, realised gross P&L, daily entry count, open planned risk, marks and applicable policy. Missing marks remain unknown |
| resolve_instrument | query | A bounded NSE listing lookup for F04. Return stable instrument ID or clarification candidates. No external links or guessed ticker |
| read_bars | instrument_ref, interval_code, window_ref, basis | Eligible OHLCV rows for one approved series. Apply per-decision cut-offs locally. An extra series or page costs a separate call |
| read_actions | instrument_ref, window_ref | Eligible corporate events with type, ex-date, ratio, source times and revision. Missing event evidence is not proof of absence |

Selection, proposal and window references come from validated request parameters or server computations. Bound the time span and row count before retrieval. For v1 use a proposed maximum of 100 trades per selection and 1,000 bars per series call. When more data is required, request a narrower range or use another budgeted page. Never silently score a truncated sample.

### Calculation tools

| Alias | Inputs | Required output |
|---|---|---|
| reconstruct | trade_ref, optional plan_ref, optional benchmark_ref | Gross amounts, plan difference, separate hypothetical result, unavailable checks and supporting references |
| evaluate_strategy | trades_ref, plans_ref, optional bars_ref | Per-trade pass, violation or unknown. Rule version, observed value, threshold, coverage and compliance |
| compare_groups | trades_ref, optional frequency_rules_ref | Group sizes, medians, exclusions, frequency and sample sufficiency |
| verify_claims | claim_set_ref, evidence_set_ref | Up to five claim verdicts. Each carries original text, interpretation, observation time or absence reason, and relevant source references |
| evaluate_risk | proposal_ref, risk_snapshot_ref | All available rule results, unknowns and overall assessment. Never returns preview_id or an execution token |

A missing optional input cannot be invented. A calculation with incomplete required evidence must return an explicit unknown or unavailable result. Financial values use server-side Decimal. Calculation aliases accept validated data handles, never executable expressions, shell, SQL or arbitrary Python.

### Example proposal and result

```json
{
  "tool":"reconstruct",
  "arguments":{"trade_ref":"T1","plan_ref":"P1"}
}
```

```json
{
  "tool":"reconstruct",
  "outcome":"ok",
  "facts":[
    {"kind":"gross_pnl","inr":"-4500.00","evidence":["E1","E2"]},
    {"kind":"loss_beyond_plan","inr":"2500.00","evidence":["E1","E2","E3"]}
  ],
  "limitations":["gross_only","stop_fill_uncertain"]
}
```

This is an abbreviated local result. A local result does not automatically qualify for export to a hosted model. For an F04 request attempting the same call, return TOOL_DENIED without resolving T1 or P1.

## 4. Dispatch and adapter isolation

```mermaid
flowchart TD
    A[Proposed alias and arguments] --> B{Allowed for this branch?}
    B -->|No| X[Deny and record safe reason]
    B -->|Yes| C{Valid schema and scoped references?}
    C -->|No| X
    C -->|Yes| D{Eligible source and available budget?}
    D -->|No| Y[Return typed limitation]
    D -->|Yes| E[Reserve and execute wrapper]
    E --> F[Validate time and provenance]
    F --> G[Project result for caller]
```

1. Check current job status, lease epoch and authenticated authority. Match the exact alias in the allowlist before looking up arguments or constructing a provider request.
2. Parse strict input. Validate ownership, permitted instruments, ranges, temporal purpose, segment and quantity. Reject client-supplied account IDs, credentials, roles, SQL, transport configuration and arbitrary URLs.
3. Check the source policy and mode. No external adapter, telemetry export or hosted inference in offline review. For connected evaluation, enable each synthetic model call separately. Under [D-015](PROVIDER_ARCHITECTURE.md#4-modes), no external market source may be called in that mode. Do not forward a market provider's licence-restricted data to an LLM.
4. Build a deduplication identity from the authorised scope, canonical arguments, source, mode, time and revision. Share an equivalent in-flight read only after separate permission checks. Cache hits still require validation.
5. Atomically reserve one logical tool slot for each distinct registered operation, including local calculations. Do not reserve a new slot for an already authorised identical result. Bound retries separately. Never conceal additional provider pages inside a tool.
6. Validate output schema, eligible observation times, exchange, freshness, adjustment basis and provenance. Attach only job-local evidence handles and permitted fields. A denied result never enters the model or stream as raw data.

### Provider boundaries

[Provider architecture](PROVIDER_ARCHITECTURE.md) decides roles, status and connection rules. This table sets only what each adapter may do once it is permitted. Every external market source is refused in `offline_replay`, and in `connected_evaluation` under [D-015](PROVIDER_ARCHITECTURE.md#4-modes).

| Adapter | Allowed purpose | Denied or unavailable |
|---|---|---|
| Local fixtures and synthetic MCP server | Repeatable market and paper evidence | No external network or live substitution |
| Upstox REST via HTTPX | Approved historical market reads and read-only quotes | No private account synchronisation or trading endpoints |
| Upstox WebSocket V3, future | Read-only price stream for approved instruments, only in the future `personal_live` mode | Disabled. No order, portfolio or account updates. Never sent to a model |
| NSE Bhavcopy MCP and NSE Cash Market MCP via official MCP Python SDK | Approved historical, symbol and corporate-action reads | No arbitrary tool discovery at inference time or use beyond approved terms |
| Indian API REST | Optional permitted company and action evidence | No automatic expansion to other financial research or paid plans |
| FYERS | None until selected | No account credentials exposed to agents. No live order operations |
| Groww, Upstox MCP and Indian API MCP | None. Deferred | Must stay disabled. No account credentials exposed to agents. No live order operations |
| Model providers and Langfuse Cloud | Separate inference and diagnostic clients governed by context policy | Neither client is a graph tool or a fallback source of market facts |

**Quotes and streaming** — These are permissions of the backend market adapter, not of an agent. There is no quote or stream alias, so the matrix is unchanged. An agent sees a mark only through `read_risk_snapshot`. A permission here does not activate a provider.

**MCP onboarding** — At a controlled integration probe, once one is permitted, record server identity, transport, approved remote alias, schema fingerprint, supported intervals and permitted usage. Manually map each approved operation to the internal contract. Reject missing capabilities or schema drift until reviewed. Pin trusted targets in backend configuration. Do not publish server-supplied descriptions as instructions. Close sessions on cancellation and use bounded response sizes. A direct REST adapter follows the same policy.

**No write path** — The graph may persist its own lifecycle and evidence through the coordinator. It cannot call paper previews, confirmation, simulator advance, account updates, rule mutations or broker order functions. No file writer, shell, generic HTTP client, database console or dynamically generated tool belongs in the registry. An agent interrupt or approval prompt is not paper consent. Paper orders use only their own authenticated commands.

## 5. Budgets, failures and audit

- Share **3 model attempts, 8 logical tool calls and a 60-second active window** across all branches. A model attempt is any request sent to a model: first try, retry, repair, fallback or summary. Cap a data attempt at 5 seconds and a model attempt at 25 seconds, both bounded by remaining time. Reserve calls durably before dispatch. Do not replenish on a model switch, restart or clarification. A valid clarification opens a fresh active window only.
- Keep this accounting in the PostgreSQL job row, shared by the parent and all subgraphs (D-2). The model gateway reserves model attempts and the tool dispatcher reserves tool calls, each atomically. If a reservation cannot be made, send nothing. Framework call limits are not enough, because they apply per agent and can reset on resume. Set a low step limit per run as well (D-9). Reaching it stops the agent and keeps verified results.
- For transient read failures only, use at most two retries after the first attempt with jitter and Retry-After within the deadline. A different provider, series or page consumes a new slot. A denied call is never dispatched. Repeated denials terminate the branch rather than triggering a planning loop.
- Return one of OK, TOOL_DENIED, INVALID_ARGUMENT, SCOPE_MISMATCH, SOURCE_UNAVAILABLE, STALE_DATA, CONFLICTING_EVIDENCE, INVALID_OUTPUT, BUDGET_EXHAUSTED, TIMEOUT or CANCELLED as the internal reason code. Report an unknown source time or an unmeasured clock offset as SOURCE_UNAVAILABLE with the safe reason "source time unknown" or "clock offset unknown", never as STALE_DATA. Use lowercase outcome labels in stream payloads. Keep transport details in protected diagnostics.
- Record trace ID, job ID, workflow, alias, policy revision, logical_call_id, attempt, elapsed_ms, outcome and safe reason in local diagnostics. Persist attempts in tool_runs. Log pre-dispatch denials as policy events. Never log raw arguments, tokens, holdings, complete documents or model internals.
- A provider outage can yield a partial report. It cannot expand permissions, create a positive compliance result from unknown inputs or switch to an unlabelled fixture.

## 6. Contract tests

| ID | Scenario | Assertion |
|---|---|---|
| TP-01 | Generate every alias × workflow pair | All 55 combinations match the matrix before object lookup |
| TP-02 | Missing portfolio:read with explicit F01 | 403, no account read. F04 alone remains independently eligible |
| TP-03 | Valid F01 handle reused by F04, another account or a new job | No data disclosed, no wrapper execution |
| TP-04 | Extra owner, URL, token or executable argument | Reject before transport, never echo the value |
| TP-05 | MCP introduces an unapproved method or changes schema | Adapter declines it and records a safe diagnostic |
| TP-06 | Concurrent workers compete for the last slot | At most one distinct operation is dispatched |
| TP-07 | F05 user asks to execute a compliant trade | Return only assessment. No preview, ledger change or order |
| TP-08 | Stale cached quote or future revision | Reject on cache hit as on fresh retrieval |
| TP-09 | Two transient failures then success | One logical call, three attempt records if deadline permits |
| TP-10 | Offline run with network blocked | Complete scripted checks with zero external attempts |
| TP-11 | One extra, missing or renamed tool or subagent, any built-in other than `read_file`, or `read_file` offered to the model. One extra, missing or reordered middleware, including default summarisation and a missing dispatcher middleware. Repeat for each configured model including fallbacks. Then submit an investigation | The investigation worker refuses to start and claims no job. The API still starts. The submission gets 503 and creates no job. `/health` does not report ready |
| TP-12 | `task` names an unknown, general-purpose or forked subagent, one that is unselected once a selection exists, or one that is not allowed for this job, or a subgraph calls `task` | Denied, no subgraph starts |
| TP-13 | `task` text carries a foreign account or dataset reference, a trade handle for F04, or different inputs. Separately, the typed input itself holds a foreign reference | The text never reaches the subgraph, whose input matches the validated job state. A foreign typed reference is rejected before the subgraph starts. Never echo the value |
| TP-14 | Parallel subgraphs, then restart and resume, with retries, repair, fallback and summary | At most 3 model attempts and 8 logical tool calls in total |
| TP-15 | Reservation store unavailable or frozen | No model or tool request is sent |
| TP-16 | No model configured, startup check active | The check passes on the five subgraphs. The ARGUS parent is not built, no default hosted client exists and no model request is sent. The application starts. Explicit F01, F02, F03 and F05 still complete, including F01 with F02 on Q-001. F04 fails with a reason, even with a ready-made list of claims: partial beside a surviving workflow, failed on its own |
| TP-17 | Agent calls the registered `read_file`, or names a virtual or host filesystem, shell, memory or other excluded feature | The call reaches the dispatcher through our middleware and is denied. Nothing is read, no side effect |
| TP-18 | Agent requests a quote, stream, order or broker account endpoint | Denied. The market adapter exposes no write or account operation |
| TP-19 | `task` proposes the same selected workflow twice: in one reply, in parallel and after a restart | One recorded start. Later proposals are denied and start nothing |
| TP-20 | Worker stops during a subgraph: once with a tool call reserved but no stored result, once after its result was stored | Same start, inputs and original deadline. The first case spends one more call. The second spends none. No counter rises and no progress event, such as workflow_started, is repeated. With no budget left, the check is reported as not run |
| TP-21 | Parent loops until the step limit | The run stops at the limit, verified results survive and one terminal event commits |
| TP-22 | Any external market source is called in `connected_evaluation` while the question is open | Refused before transport |
| TP-23 | Recovery finds a completed workflow, a result written under an expired lease, or a result for other arguments or another revision. Separately, the account revision changed before F05 repeats, and a paused old worker wakes and tries to reserve a call. The worker also crashes right after a completed result is saved | The completed workflow does not run again. The other two results are not reused. F05 fails with a reason. The old worker's reservation is refused, sends nothing and leaves the counters unchanged |
| TP-24 | A subgraph returns an extra field, raw text or an unbounded result | Only the verified typed output enters the results state. The parent's messages get only an acknowledgement. The rest is dropped or the check fails with a safe reason |

Run against an independently maintained expected permission set. Generating both policy and expectations from the same runtime registry cannot detect an accidental grant. Any unauthorised execution fails the release gate.
