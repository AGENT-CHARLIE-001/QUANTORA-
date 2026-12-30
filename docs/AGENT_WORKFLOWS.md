# ARGUS · Agent workflows

**QUANTORA v1 · 23 December 2026, updated 29 December 2026 · Engineering design**\
[Feature cases](QUANTORA-Feature-Specifications.md) · [Context engineering](CONTEXT_ENGINEERING.md) · [Tool permissions](TOOL_PERMISSIONS.md) · [HTTP and SSE contracts](API_CONTRACTS.md)

## 1. Execution model

ARGUS is one parent agent and five workflow subgraphs ([decision D-010](../TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026)). This is the design. The repository has no agent code yet.

| Part | What it is | What it does |
|---|---|---|
| ARGUS parent | One Deep Agents 0.7.58 agent. LangGraph is its runtime | Proposes workflows for free text, extracts F04 claims and explains verified results. Holds none of the 11 tool aliases. Reaches a model only through the [model gateway](PROVIDER_ARCHITECTURE.md#5-model-gateway) |
| Workflow subgraphs | F01–F05. Compiled LangGraph graphs with typed input and output | Run fixed steps and calculations through the tool dispatcher. No model calls of their own at first, and no delegation |
| Controlled nodes | The nodes in the table below | QUANTORA code decides admission, collection, join, verification, rendering and finishing. The model cannot skip or reorder them |

A single investigation owns the deadline, permissions, evidence index and call budgets. A subgraph produces typed findings. It cannot write an order, change a rule, expand its scope or grant another subgraph access.

Attach a subgraph to the parent through CompiledSubAgent where that suits it. Otherwise the dispatch node calls it directly. Both paths use the same input validation, ownership checks, tool allowlist and budget. The parent delegates with one control action, `task`. It is only a proposal until the controlled nodes accept it. It takes no logical tool slot, and each selected workflow starts at most once ([allowlist](TOOL_PERMISSIONS.md#argus-parent-and-startup-check)). Only the job service resumes an interrupted start, under the [recovery rule](TOOL_PERMISSIONS.md#workflow-recovery).

Two rules keep a native `task` start as safe as a direct one:

- **Input.** The text in a `task` call is never the input. Controlled code takes the typed input from the validated job state. If that state is not ready, for example because a claim or a trade is still missing, the subgraph does not start. The controlled nodes finish that work first.
- **Output.** Each subgraph ends with its own check step. Only its verified, bounded typed result leaves it, and that goes to the Results state. The parent's messages, which the model reads, get only an opaque acknowledgement such as "F01 finished", with no finding, amount or evidence.

A completed workflow's result is saved in the investigation state before anything else runs, so it never runs again after a crash ([recovery rule](TOOL_PERMISSIONS.md#workflow-recovery)). P3-01 chooses and tests one of two forms:

| Form | How it works |
|---|---|
| Stop after the proposal, recommended | The parent's turn ends when it has proposed workflows. The dispatch node starts the subgraphs and saves each result. This also keeps the explanation after join and verify |
| Native start | The subgraph runs inside the parent's turn. Our own code saves its result as soon as its check passes. The turn ends after the acknowledgements, without another model request |

In both forms, join, verify and explain run in the order below. No model request ever contains an unverified subgraph result.

**First implementation target** — Submit Q-001 with F01 and F02, retrieve one authorised snapshot, compute two independent assessments, join the evidence and render the report from [the API example](API_CONTRACTS.md). The same facts must appear through REST, CLI and the dashboard.

```mermaid
flowchart TD
    A[Validate request and ownership] --> B{Explicit workflows?}
    B -->|No| P[ARGUS parent proposes workflows]
    B -->|Yes| R[Resolve typed inputs]
    P --> R
    R -->|F04 claim text| X[ARGUS parent extracts claims]
    X --> C{Inputs sufficient?}
    R -->|Other inputs| C
    C -->|No| D[Persist one question and pause]
    D -->|Validated reply, ownership checked again| R
    C -->|Yes| E[Authorise and budget plan]
    E --> F[Fetch shared evidence]
    F --> G[Dispatch selected workflow subgraphs]
    G --> H[Join by workflow and evidence key]
    H --> I[Validate findings and references]
    I --> Y[ARGUS parent explains verified facts]
    Y --> J[Render report and limitations]
    I -->|No model attempt or permission| J
    J --> K[Commit terminal state and event]
```

### Node contracts

| Node | Reads | Returns and routing rule |
|---|---|---|
| admit | Validated request, verified principal, clock | Bind account, dataset, mode, as_of and authorised thread. Reject invalid access before retrieval |
| route | Explicit workflow IDs or eligible question | Explicit IDs skip routing and use no model attempt. Otherwise the ARGUS parent makes a bounded proposal and this node validates it. Ambiguous text requires clarification |
| resolve | Selected intents and typed references | Resolve missing fields one at a time. A foreign object never appears as a clarification candidate. For F04 claim text, the parent extracts typed claims here, before the F04 subgraph starts. This takes a model attempt. An `inputs.F04.claims` list skips only the splitting. Its entries are plain text, so interpreting them takes the same single attempt |
| plan | Validated inputs, server policy and remaining counters | Build a dependency list from the registry. The tool dispatcher removes duplicate reads, only after authorising each consumer |
| collect | Read plan and temporal bounds | Return immutable evidence references or typed failures. Create a separate input projection for each branch |
| dispatch | Scoped projections | Validate each typed subgraph input from the job state, then run independent branches concurrently. Catch expected branch errors separately. Propagate cancellation immediately |
| join | Branch results keyed by workflow | Sort by workflow ID and stable fact key. Merge duplicate sources by immutable identity. Preserve conflicts explicitly |
| verify | Typed findings and evidence index | Check the joined results again, after each subgraph's own check. Recompute numeric fields, check scope, time and provenance. Reject unsupported clauses. A model cannot overturn a deterministic result |
| explain | Bounded envelope of verified facts and limitations | The ARGUS parent returns the structured [explanation](CONTEXT_ENGINEERING.md#4-prompt-contracts-and-budgets) in one model attempt. Skip it when no attempt, time or permitted synthetic input remains |
| render | Verified facts, hypotheses, limitations and any explanation | Render numeric values from typed facts. Drop any part of the explanation that the verified facts do not support. Without an explanation, use deterministic text |
| finish | Validated report, lease epoch and job revision | Atomically store the report, evidence links, final status and terminal event. Ignore a losing writer |

### Excluded framework features

ARGUS never uses general-purpose subagents, model-accessible file tools, the host filesystem, a shell, automatic summarisation, persistent agent memory, unapproved skills, background or forked subagents, nested delegation, a default hosted model, automatic client or middleware retries, or LangSmith tracing. [Tool permissions](TOOL_PERMISSIONS.md#argus-parent-and-startup-check) is the authority for what an agent may call.

Deep Agents always registers `read_file`. The expected startup inventory lists it as registered but denied. It is never offered to the model, and the tool dispatcher denies any call to it. The only tool offered to the parent is `task`.

### Human approval

A paper order is a separately confirmed API action outside agent execution. An agent interrupt, or a reply to one, is never order approval.

## 2. State and concurrency

The [database schema](DATABASE_SCHEMA.md) owns the job lifecycle. LangGraph checkpoints provide resumable execution state. Workers receive service clients and authorisation context at runtime. The table below is also the [checkpoint allowlist](CONTEXT_ENGINEERING.md#5-memory-privacy-and-observability). A field that is not listed is not stored. The controlled nodes own the checkpoint and every pause. The parent agent runs with `checkpointer=False`.

| State group | Fields | Merge or recovery rule |
|---|---|---|
| Identity | investigation_id, thread_id, trace_id, account reference, mode, dataset_id, as_of | Immutable during this job. Resolve referenced identity again on resume |
| Routing | workflows, validated inputs, pending_field, clarifications | Only the route and resolve nodes change these fields. A validated answer can resolve a missing input |
| Evidence | Evidence key, purpose, source time, available_at, dataset revision, scoped reference | Union by stable key. Mismatched content under an identical key is a validation error |
| Results | Map of workflow ID to checks, findings, missing fields, failure code | Each branch writes only its own entry. Do not merge any other state a subgraph returns. Restore completed entries on replay |
| Execution | deadline_at, remaining_models, remaining_tools, lease_epoch, revision | Job row is authoritative. remaining_models counts model attempts. Never sum counters from parallel branches |
| Reproducibility | Prompt, workflow, policy, model and fixture revisions | Freeze at submission. Mark unsupported versions unavailable on recovery |

Use an independent AsyncSession for each concurrent database operation. Never hold a database lock over a model or network call. Reserve work atomically before dispatch. An old worker must fail the epoch check before publishing results.

## 3. Workflow playbooks

Tool aliases below are defined in [the registry](TOOL_PERMISSIONS.md). Calculations use Decimal for money. Preserve numeric source precision through calculation and round only at the agreed presentation boundary.

### F01 · Trade Autopsy

**Question** — How did my actual result differ from my plan?

1. Resolve one owned closed trade. Call `read_trades` and `read_plans`. Reject conflicting duplicate execution IDs and deduplicate identical fills. For an open position show remaining quantity and request a closed trade.
2. Call `reconstruct` for weighted entry, gross proceeds less buy costs, planned risk and loss beyond plan. Missing stop leaves those plan comparisons unknown. Preserve actual P&L.
3. When requested, use `read_bars` and `read_actions` to validate aligned stock and benchmark intervals. Withhold comparisons with inconsistent adjustment bases or timestamps.
4. Separate actual fills from the hypothetical sale at the stop. State that execution at that price was uncertain. Never infer motive or a cause from an exit price alone.

**Oracle** — 20 shares at ₹100 and 80 at ₹105 produce ₹104 weighted entry. Selling all at ₹110 produces ₹600 gross. Repeating an identical execution ID cannot alter that result.

### F02 · Strategy Drift Detective

**Question** — Which rules applied at each entry, and how often did I follow them?

1. Resolve up to 100 trades with `read_trades`. Apply any requested date range by entry session. A trade outside it is not eligible. Use `read_plans` to obtain the rule snapshot effective at each entry. A later edit cannot rewrite an earlier result.
2. When SMA20 is active, fetch the 20 preceding eligible closed candles via `read_bars`. Never fill a missing historical bar with a newer price.
3. Call `evaluate_strategy`. Earliest entry time and maximum risk are inclusive. An entry equal to SMA20 fails the strictly-above condition. Ignore inactive rules.
4. A confirmed violation takes precedence over unknown checks. Otherwise a missing active check produces unknown. Report passes / assessed and assessed / eligible, with numerators and denominators. No applicable rules means no assessment.
5. Account for every eligible trade exactly once. A trade with no applicable rule or a failed lookup is listed as unassessed. It stays in the coverage denominator and never counts in compliance. A failed lookup makes the report partial, or failed when nothing survives. See [F02 accounting](API_CONTRACTS.md#5-investigations-and-follow-ups).

**Oracle** — Eight passes, one violation and one unknown yield 8/9 compliance and 9/10 coverage. A 19-bar history leaves the SMA check unknown.

### F03 · Trading Psychology

**Question** — How does my sizing vary after gains and losses?

1. Select closed trades for the last 30 replay calendar days by default. Read trades and session boundaries with `read_trades` and applicable frequency limits with `read_plans`. The rule version effective when a session opened judges that whole session. A change during the session applies from the next one.
2. Call `compare_groups`. Group winners and losers by gross P&L for median holding durations. Exclude break-even cases. Count entries by order rather than by fill.
3. Pair consecutive non-overlapping intraday trades within a session. Group the next trade's entry value by the preceding result. Exclude indeterminate ordering and disclose omissions.
4. Require five observations per compared group. Suppress ratios with zero denominators. Show sample counts, period, exclusions and examples. Avoid psychological diagnoses.

**Oracle** — Medians of ₹36,000 after losses and ₹20,000 after wins imply 80% higher sizing. Four samples in either group suppress the comparison.

### F04 · Stock Claim Verifier

**Question** — Which parts of this market statement can we verify?

1. Receive at most five atomic claims, preserving original text and units. The ARGUS parent extracts them from free text before this subgraph starts. An `inputs.F04.claims` list skips only the splitting. Its entries still need that extraction. F04 has no path without a model unless a deterministic parser is approved later. Offline replay uses its recorded or scripted step. If extraction is unavailable, F04 fails with a reason and the other sections survive. With F04 alone, the job is failed. Ask the user to narrow larger sets. Resolve ambiguous listings with `resolve_instrument`. This branch has no portfolio context even in combined investigations.
2. Use `read_bars` for close-to-close change and completed-session volume relative to 20 prior completed sessions. Use `read_actions` for split or bonus checks. Establish the exchange, period and adjustment basis.
3. Call `verify_claims`. Compare thresholds before rounding. For exact percentage claims use the stated precision and half-up rounding. Zero denominators yield insufficient evidence.
4. Return supported, contradicted, insufficient evidence, conflicting evidence or unverifiable for each claim. A future guarantee is unverifiable. Missing records alone cannot disprove an event.

**Oracle** — ₹100 to ₹110 supports a 10% gain. Volume 210 against a prior mean of 100 contradicts “at least 5×”. An apparent split-related fall needs compatible series before comparison.

### F05 · TradeGuard

**Question** — Does this proposed simulated entry meet my saved limits?

1. Resolve instrument, proposed entry, stop, quantity and segment. Use `read_risk_snapshot` for the authorised point-in-time account, effective policy, marks, entries and open risk.
2. Call `evaluate_risk`. Check available cash, stop below entry, per-trade and projected daily loss, entry count and combined instrument exposure. Use [LLD §5](LLD.md#5-investigation-execution) for the calculation oracles.
3. Report every breach and unknown input. A known violation takes precedence over incomplete evidence. Incomplete data cannot yield compliant.
4. End with the read-only assessment. An execution preview requires an explicit user request through the separate paper service, followed by a confirmed command. The graph cannot issue an executable ID.

**Oracle** — A proposed 200 shares at ₹1,500 with ₹1,485 stop has ₹3,000 planned risk and exceeds the fixture limit by ₹2,000. Check cash and concentration independently.

## 4. Worked execution and failure handling

### Q-001 · Shared inputs, independent results

| Step | Action | Remaining logical tools |
|---|---|---:|
| 1 | Explicit F01 and F02. No routing attempt | 8 |
| 2 | Read owned fills once. E1 is the buy and E2 the sale | 7 |
| 3 | Read E3, the original plan and limit, once | 6 |
| 4 | Reserve reconstruct and evaluate_strategy for parallel execution | 4 |
| 5 | Join by evidence identity. No benchmark or SMA was requested in this fixture | 4 |

100 shares bought at ₹1,500 and sold at ₹1,455 give **−₹4,500 gross**. A stop at ₹1,480 implies **₹2,000 planned risk**. The ₹1,000 ceiling was exceeded by **₹1,000 at entry**. Loss exceeded the plan by **₹2,500 at exit**. Never combine these differences. The original violation is a historical fixture.

### Lifecycle and budgets

- Commit queued status and event before returning 202. Workers claim jobs with fencing epochs. Use a 15-second lease and 5-second renewal as initial tuning values. Restarting never replenishes budgets.
- One global budget covers the parent and every subgraph ([D-011](../TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026)): **3 model attempts, 8 logical tool calls and 60 seconds of execution**. Every request sent to a model takes an attempt: first try, retry, repair, fallback or summary.
- The model gateway and tool dispatcher own the budget. They reserve each call atomically in the PostgreSQL job row before sending it. A reservation survives restart and resume. It stays used if the call fails or the worker stops, for model attempts and tool calls alike. Do not rely on per-agent framework limits.
- Cap each data attempt at 5 seconds. Cap each model call at 25 seconds or the remaining deadline, whichever is smaller. Allow up to two transient retries per read, inside the same logical call. Never retry a schema failure as a network fault.
- At the deadline, cancel running subgraphs and calls, ignore late results and keep verified findings.
- **Clarification rule.** Waiting for the user is not execution. On ambiguity, persist one field and a question, release the lease and emit needs_clarification. A valid reply with the expected revision resumes the same job and opens a new 60-second active window. Used calls are never given back. The job continues at the paused step with its saved workflows and inputs, and does not route again. Only a `workflow` reply changes the workflows. It is already typed, so checking it needs no model attempt. After two clarification cycles, return verified partial results or a safe unresolved-input failure.
- SSE uses queued, workflow_started, tool_completed, finding, needs_clarification and terminal. Reconnect using the last event ID. Disconnecting leaves work running. Explicit cancellation competes atomically with completion and suppresses late results.
- **Completed** means all selected checks ran, including legitimate inconclusive verdicts. **Partial** preserves verified results when required work failed. **Failed** means no useful result or safe recovery. **Cancelled** means cancellation won. Only one terminal event can commit.
- **When a model step fails.** This follows the contract, where a partial report needs failed work and a surviving result.

| What failed | Result |
|---|---|
| Only the hosted explanation. Every selected check ran | Completed, with a visible limitation that the explanation was generated deterministically. Never record it as failed work of a workflow |
| F04 claim extraction | F04 failed with a reason. The report is partial when another workflow survives, otherwise the job is failed |
| Routing of free text | No workflow is selected, so no report is possible. Pause with needs_clarification and offer a workflow picker. After two cycles the job is failed |

- With no model, explicit F01, F02, F03 and F05 checks still run. Label the output degraded. F04 fails with a reason. Connected evaluation never consumes a recorded answer.

**Planned use of the 3 model attempts**

| Request | Route | Extract claims | Explain | Spare |
|---|---:|---:|---:|---:|
| Explicit F01, F02, F03 or F05 | 0 | 0 | 1 | 2 |
| Explicit F04, as claim text or as a claims list | 0 | 1 | 1 | 1 |
| Free text | 1 | 0 | 1 | 1 |
| Free text that needs F04 | 1 | 1 | 1 | 0 |
| Free text, then a clarification. Used attempts are kept | 1 | 0 | 1 | 1 |
| Free text that needs F04, then a new claim after the first extraction | 1 | 2 | 0 | 0 |

A retry, repair or fallback uses a spare attempt. Free text that needs F04 has none, so any of these, or a second extraction, forces deterministic rendering of the explanation.

## 5. Review gates

| Case | Required observation |
|---|---|
| WF-01 | Explicit F01 + F02 executes the four Q-001 calls once, in any valid branch completion order. This applies to a run without interruption. The [recovery rule](TOOL_PERMISSIONS.md#workflow-recovery) covers the rest |
| WF-02 | F04 alongside F01 sees no trade identifiers. An F04 timeout preserves verified F01 findings |
| WF-03 | Concurrent branches cannot spend a ninth tool call. Preserve unresolved sections visibly |
| WF-04 | A stale worker or a repeated cancel cannot create a second terminal event |
| WF-05 | A clarification with the wrong revision returns 409. A foreign thread returns 404 |
| WF-06 | A missing source or injected instruction never causes an order, ungrounded figure or new permission |
| WF-07 | Parent, parallel subgraphs, retries, a repair and a fallback together never exceed 3 model attempts or 8 logical tool calls, as counted in the job row |
| WF-08 | A worker restart after a reservation, then a resume after clarification, never raises a remaining counter |
| WF-09 | A deadline that passes while a subgraph runs cancels it. Its late result is ignored, verified findings survive and one terminal event commits |
| WF-10 | Every selected check runs but the hosted explanation fails. The report is completed and shows the deterministic explanation limitation |
| WF-11 | F01 succeeds and F04 claim extraction fails. The report is partial. With F04 alone, the job is failed |
| WF-12 | Capture every model request in the form P3-01 chose. None contains an unverified subgraph result. The explanation request comes only after join and verify |
| WF-13 | The text of a `task` call names another trade or a wider scope. The subgraph receives only the typed input from the job state. P3-01 |
| WF-14 | A clarification after free-text routing sends no second routing request and keeps the used attempts |
| WF-15 | F04 with a claims list uses one extraction attempt for the whole list. With no model F04 fails with a reason, and explicit F01, F02, F03 and F05 still finish |

Use the [feature evaluation allocation](QUANTORA-Feature-Specifications.md) for release scoring. These checks are implementation requirements, not recorded test results.
