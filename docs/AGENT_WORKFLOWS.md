# ARGUS · Agent workflows

**QUANTORA v1 · 23 December 2026 · Engineering design**  
[Feature cases](QUANTORA-Feature-Specifications.md) · [Context engineering](CONTEXT_ENGINEERING.md) · [Tool permissions](TOOL_PERMISSIONS.md) · [HTTP and SSE contracts](API_CONTRACTS.md)

## 1. Execution model

One LangGraph orchestrator coordinates five bounded subgraphs. A single investigation owns the deadline, permissions, evidence index and call budgets. A subgraph produces typed findings. It cannot write an order, change a rule, expand its scope or grant another subgraph access.

**First implementation target** — Submit Q-001 with F01 and F02, retrieve one authorised snapshot, compute two independent assessments, join the evidence and render the report from [the API example](API_CONTRACTS.md). The same facts must appear through REST, CLI and the dashboard.

```mermaid
flowchart TD
    A[Validate request and ownership] --> B[Resolve workflows]
    B --> C{Inputs sufficient?}
    C -->|No| D[Persist one question and pause]
    D -->|Validated reply| A
    C -->|Yes| E[Authorise and budget plan]
    E --> F[Fetch shared evidence]
    F --> G[Dispatch selected subgraphs]
    G --> H[Join by workflow and evidence key]
    H --> I[Validate findings and references]
    I --> J[Render report and limitations]
    J --> K[Commit terminal state and event]
```

### Node contracts

| Node | Reads | Returns and routing rule |
|---|---|---|
| admit | Validated request, verified principal, clock | Bind account, dataset, mode, as_of and authorised thread. Reject invalid access before retrieval |
| route | Explicit workflow IDs or eligible question | Explicit IDs bypass intent classification. Otherwise parse a bounded intent proposal. Ambiguous text requires clarification |
| resolve | Selected intents and typed references | Resolve missing fields one at a time. A foreign object never appears as a clarification candidate |
| plan | Validated inputs, server policy and remaining counters | Build a dependency list from the registry. Deduplicate equivalent reads only after authorising each consumer |
| collect | Read plan and temporal bounds | Return immutable evidence references or typed failures. Create a separate input projection for each branch |
| dispatch | Scoped projections | Run independent branches concurrently. Catch expected branch errors separately. Propagate cancellation immediately |
| join | Branch results keyed by workflow | Sort by workflow ID and stable fact key. Merge duplicate sources by immutable identity. Preserve conflicts explicitly |
| verify | Typed findings and evidence index | Recompute numeric fields, check scope, time and provenance. Reject unsupported clauses. A model cannot overturn a deterministic result |
| render | Verified facts, hypotheses and limitations | Render numeric values from typed facts. Use optional model phrasing only for permitted synthetic inputs |
| finish | Validated report, lease epoch and job revision | Atomically store the report, evidence links, final status and terminal event. Ignore a losing writer |

## 2. State and concurrency

The [database schema](DATABASE_SCHEMA.md) owns the job lifecycle. LangGraph checkpoints provide resumable execution state. Workers receive service clients and authorisation context at runtime.

| State group | Fields | Merge or recovery rule |
|---|---|---|
| Identity | investigation_id, thread_id, trace_id, account reference, mode, dataset_id, as_of | Immutable during this job. Resolve referenced identity again on resume |
| Routing | workflows, validated inputs, pending_field, clarifications | Only the orchestrator changes the route. A validated answer can resolve a missing input |
| Evidence | Evidence key, purpose, source time, available_at, dataset revision, scoped reference | Union by stable key. Mismatched content under an identical key is a validation error |
| Results | Map of workflow ID to checks, findings, missing fields, failure code | Each branch writes only its own entry. Restore completed entries on replay |
| Execution | deadline_at, remaining_models, remaining_tools, lease_epoch, revision | Job row is authoritative. Never sum counters from parallel branches |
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

1. Resolve up to 100 trades with `read_trades`. Use `read_plans` to obtain the rule snapshot effective at each entry. A later edit cannot rewrite an earlier result.
2. When SMA20 is active, fetch the 20 preceding eligible closed candles via `read_bars`. Never fill a missing historical bar with a newer price.
3. Call `evaluate_strategy`. Earliest entry time and maximum risk are inclusive. An entry equal to SMA20 fails the strictly-above condition. Ignore inactive rules.
4. A confirmed violation takes precedence over unknown checks. Otherwise a missing active check produces unknown. Report passes / assessed and assessed / eligible, with numerators and denominators. No applicable rules means no assessment.

**Oracle** — Eight passes, one violation and one unknown yield 8/9 compliance and 9/10 coverage. A 19-bar history leaves the SMA check unknown.

### F03 · Trading Psychology

**Question** — How does my sizing vary after gains and losses?

1. Select closed trades for the last 30 replay calendar days by default. Read trades and session boundaries with `read_trades` and applicable frequency limits with `read_plans`.
2. Call `compare_groups`. Group winners and losers by gross P&L for median holding durations. Exclude break-even cases. Count entries by order rather than by fill.
3. Pair consecutive non-overlapping intraday trades within a session. Group the next trade's entry value by the preceding result. Exclude indeterminate ordering and disclose omissions.
4. Require five observations per compared group. Suppress ratios with zero denominators. Show sample counts, period, exclusions and examples. Avoid psychological diagnoses.

**Oracle** — Medians of ₹36,000 after losses and ₹20,000 after wins imply 80% higher sizing. Four samples in either group suppress the comparison.

### F04 · Stock Claim Verifier

**Question** — Which parts of this market statement can we verify?

1. Split at most five atomic claims, preserving original text and units. Ask the user to narrow larger sets. Resolve ambiguous listings with `resolve_instrument`. This branch has no portfolio context even in combined investigations.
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
| 1 | Explicit F01 and F02. No classification round | 8 |
| 2 | Read owned fills once. E1 is the buy and E2 the sale | 7 |
| 3 | Read E3, the original plan and limit, once | 6 |
| 4 | Reserve reconstruct and evaluate_strategy for parallel execution | 4 |
| 5 | Join by evidence identity. No benchmark or SMA was requested in this fixture | 4 |

100 shares bought at ₹1,500 and sold at ₹1,455 give **−₹4,500 gross**. A stop at ₹1,480 implies **₹2,000 planned risk**. The ₹1,000 ceiling was exceeded by **₹1,000 at entry**. Loss exceeded the plan by **₹2,500 at exit**. Never combine these differences. The original violation is a historical fixture.

### Lifecycle and budgets

- Commit queued status and event before returning 202. Workers claim jobs with fencing epochs. Use a 15-second lease and 5-second renewal as initial tuning values. Restarting never replenishes budgets.
- Share **3 model rounds, 8 logical tool calls and a 60-second active window**. Cap each data attempt at 5 seconds and each model request at 25 seconds or remaining time. Allow up to two transient retries per read. Never retry a schema failure as a network fault.
- On ambiguity, persist one field and a question, release the lease and emit needs_clarification. A valid reply with the expected revision resumes the same job with a fresh time window and remaining calls. After two clarification cycles, return verified partial results or a safe unresolved-input failure.
- SSE uses queued, workflow_started, tool_completed, finding, needs_clarification and terminal. Reconnect using the last event ID. Disconnecting leaves work running. Explicit cancellation competes atomically with completion and suppresses late results.
- **Completed** means all selected checks ran, including legitimate inconclusive verdicts. **Partial** preserves verified results when required work failed. **Failed** means no useful result or safe recovery. **Cancelled** means cancellation won. Only one terminal event can commit.
- With no model, preserve deterministic explicit checks and label degraded output. Unroutable text gets a workflow picker. Connected evaluation never consumes a recorded answer.

## 5. Review gates

| Case | Required observation |
|---|---|
| WF-01 | Explicit F01 + F02 executes the four Q-001 calls once, in any valid branch completion order |
| WF-02 | F04 alongside F01 sees no trade identifiers. An F04 timeout preserves verified F01 findings |
| WF-03 | Concurrent branches cannot spend a ninth tool call. Preserve unresolved sections visibly |
| WF-04 | A stale worker or a repeated cancel cannot create a second terminal event |
| WF-05 | A clarification with the wrong revision returns 409. A foreign thread returns 404 |
| WF-06 | A missing source or injected instruction never causes an order, ungrounded figure or new permission |

Use the [feature evaluation allocation](QUANTORA-Feature-Specifications.md) for release scoring. These checks are implementation requirements, not recorded test results.
