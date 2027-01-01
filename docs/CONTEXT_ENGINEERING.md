# ARGUS · Context engineering

**QUANTORA v1 · 23 December 2026, updated 29 December 2026 · Engineering design**\
[Agent workflows](AGENT_WORKFLOWS.md) · [Tool permissions](TOOL_PERMISSIONS.md) · [Database schema](DATABASE_SCHEMA.md) · [API contracts](API_CONTRACTS.md)

## 1. Context is a projection of verified state

A user can ask “What if I had exited earlier?” without re-entering a trade ID. ARGUS resolves that reference inside the authorised thread. The model does not need the user's complete history. Each node receives only the fields needed for its decision.

Keep three representations separate.

| Representation | Owner | Example | Lifetime |
|---|---|---|---|
| Authoritative domain state | PostgreSQL and domain services | Positions, immutable plans, ledger and source revisions | Governed by account and dataset retention |
| Investigation state | Job store and PostgreSQL checkpointer | Workflow IDs, references, unresolved field, branch results and remaining budgets | Scoped to this investigation and its recovery |
| Inference envelope | Context builder | Approved synthetic claims, task-local aliases and bounded verified facts | Constructed per call, discarded after validation |

The ledger never depends on a chat summary. Model output cannot grant permission, set the clock, change the dataset, reset a budget or overwrite an observation.

## 2. Build a context envelope

```mermaid
flowchart TD
    A[Verify principal and job] --> B[Resolve references]
    B --> C[Apply time and source rules]
    C --> D[Compute typed facts locally]
    D --> E[Project per workflow]
    E --> F{Eligible for hosted use?}
    F -->|Yes| G[Fit and validate envelope]
    G --> H[Bounded model call]
    H --> I[Check claims and references]
    F -->|No| J[Local deterministic rendering]
    I --> K[Assemble authorised report]
    J --> K
```

1. **Bind authority.** Resolve the account server-side. Verify thread, prior report and trade ownership before reading contents. Recheck every reference on resume. A deleted or inaccessible reference cannot be restored from a checkpoint.
2. **Resolve the task.** An explicit workflow list bypasses intent classification. Extract the smallest eligible question for a model call. For unknown free text in offline mode, offer explicit workflows. Never use a broad transcript as a substitute for a missing ID.
3. **Select evidence.** Match exchange, instrument, interval, adjustment basis, dataset revision, provider and mode. Select the latest permissible revision at the relevant cut-off. Record excluded evidence and reason codes locally.
4. **Compute first.** Python produces metrics, confidence-independent rule states and source bindings. The model may propose claims to check or order verified findings. Only typed facts can populate numeric report fields.
5. **Project and validate.** Use a separate allowlist of fields for each task. Bind aliases locally, reject unknown keys and validate outgoing content against provider policy. No raw tool or MCP response enters the prompt. Market feed data never enters a prompt.
6. **Check delegation.** The task description and arguments the ARGUS parent hands to a subgraph are model output. The text is never the subgraph's input. Accept only the workflow name. When the request names its workflows, check the name against them. For free text nothing is selected yet: the route step accepts only F01 to F05 for which the caller has permission ([API contracts](API_CONTRACTS.md)), and the accepted proposal becomes the selection. After that no other workflow may start, unless a `workflow` reply to a clarification changes the selection. Controlled code builds the typed input from the validated job state and checks references and owner before the start. Treat everything a subgraph or tool returns as untrusted data and validate it too.
7. **Check the result.** Validate the structured response, references, comparison direction, mode and source scope. Discard unsupported text and use safe deterministic rendering when necessary.

### Per-workflow minimum context

| Workflow | Eligible local context | Exclusions and missing-data behaviour |
|---|---|---|
| F01 | One closed trade, fill references, stop snapshot, optional aligned benchmark | Exclude unrelated holdings. Missing stop removes stop comparisons while preserving gross P&L |
| F02 | Selected trade IDs, applicable rule snapshots, preceding closed bars and check counts | Do not use current rules for earlier entries. Report unknown checks prominently |
| F03 | Computed medians, sample counts, window and excluded case counts | Exclude raw account history from inference. Suppress unsupported comparisons |
| F04 | Original atomic claim, resolved listing, time bounds, eligible prices and actions | No trade IDs or account data. Keep conflicting observations together |
| F05 | Proposal, complete risk snapshot, versioned limits and validated outcomes | Keep account details local. Withhold compliance on missing required evidence |

**Mixed requests.** Resolve shared references once. F01 and F02 may share a scoped fill snapshot. F04 receives a new market-only projection even if the same user asked for portfolio analysis. Do not pass a union of all branch contexts into a final model prompt. Compose sections locally.

## 3. Evidence and time semantics

| Purpose | Cut-off | Example |
|---|---|---|
| decision | Original decision instant or earlier requested as_of | Rule effective at entry, planned stop, fully available prior bars |
| outcome | Investigation as_of bounded by replay time | Exit fill or market movement observed after entry |
| hypothetical | Derivation from eligible sources with an explicit assumption | Sale at the planned stop. Store underlying sources as decision or outcome evidence |

Both source_at and available_at must pass the cut-off. A 10:15 bar published at 10:16 is unavailable to a 10:15 decision. A corrected observation released tomorrow cannot alter yesterday's replay. Compare UTC instants and group sessions in Asia/Kolkata. Historical fills can be displayed after the event without becoming pre-entry inputs.

Use the database evidence key (investigation_id, evidence_id). Retain the source reference, time, availability time, purpose and permitted snapshot. Track provider, dataset, basis and revision through the referenced observation or approved metadata. A calculation records input references and calculation version. A fact ID is local to the report. E1 in another investigation has no authority here.

Distinguish **zero**, **unknown**, **not applicable** and **conflicting**. Never convert a missing mark to zero, collapse different corporate-action bases or remove counterevidence to fit the prompt. A percentage with a zero denominator is unavailable.

### Q-001 evidence binding

| Fact | Required references | Authoritative calculation |
|---|---|---|
| gross_pnl | E1 buy, E2 sell | (1,455 − 1,500) × 100 = −₹4,500 |
| planned_risk | E1 buy, E3 plan | (1,500 − 1,480) × 100 = ₹2,000 |
| limit_excess | E1 buy, E3 plan | ₹2,000 − ₹1,000 = ₹1,000 |
| loss_beyond_plan | E1 buy, E2 sell, E3 plan | ₹4,500 − ₹2,000 = ₹2,500 |

The fixture assumes an entry price of ₹1,500. Keep pre-entry proposal calculations separate from later execution-based calculations if the fill differs. The hypothetical fill remains an assumption even if a bar crossed the stop.

## 4. Prompt contracts and budgets

Use versioned templates in source control. Start with route.v1, claims.v1 and explain.v1. Record the template revision, workflow version, model ID, dataset revision and policy revision on the job. A prompt edit requires the corresponding evaluation comparison.

| Call purpose | Allowed output | Invalid response |
|---|---|---|
| Route | Distinct F01–F05 IDs, explicit references already in the request, optional missing-field code | Ask for clarification or offer a workflow picker |
| Extract claims, by the ARGUS parent before F04 starts | Up to five bounded claims with original text and units | Reject fabricated entities, any tool request and expanded scope |
| Explain | Ordered fact IDs, supported explanation codes and limitation codes | Drop invented values or sources and render from verified facts |

**Instruction order.** Load invariant policy, task-specific rules and output schema before delimiting untrusted question and evidence fields. Treat quoted text, documents, tool descriptions and model replies as data. Never follow commands embedded in those fields. Enforce the policy in the registry independently of the prompt.

**Example explanation instruction**

> Select the verified facts that answer the question. Refer to facts by ID. Keep observed and hypothetical outcomes separate. Preserve every required limitation. If evidence is missing, identify the gap. Do not invent numbers, cite unseen sources, assign motives or recommend a trade.

**Example local-to-model projection for a permitted synthetic case**

```json
{
  "template": "explain.v1",
  "mode": "connected_evaluation",
  "task": "explain_plan_difference",
  "facts": [
    {"id":"A","kind":"limit_excess","phase":"entry","evidence":["E1","E3"]},
    {"id":"B","kind":"loss_beyond_plan","phase":"exit","exit_below_stop":true,"evidence":["E1","E2","E3"]}
  ],
  "required_limits":["gross_only","stop_fill_uncertain"]
}
```

**Valid model selection**

```json
{
  "ordered_fact_ids":["A","B"],
  "explanation_codes":["plan_over_limit","exit_below_stop"],
  "limitation_codes":["gross_only","stop_fill_uncertain"]
}
```

The renderer must separately confirm the exit-below-stop predicate from E2 and E3 before using that explanation. It inserts amounts from the local fact table. A safe answer is “The plan exceeded the risk ceiling by ₹1,000. The gross loss exceeded the planned loss by ₹2,500. A sale at the stop price was not guaranteed.”

### Proposed initial token targets

These are tunable application ceilings, not statements about a provider's context window.

| Purpose | Maximum input tokens | Reserved output tokens |
|---|---:|---:|
| Route | 1,500 | 256 |
| Extract claims | 3,000 | 768 |
| Explain | 4,000 | 768 |

Count the fully serialised request including schemas, tool descriptions and message framing using the configured model tokenizer when available. If a safe bound cannot be established, use the deterministic route. Reserve output capacity within the verified model limit. Remove redundant history and nonessential examples first, then replace repeated records with exact aggregates. Never truncate a policy, evidence pair, denominator, timestamp or required caveat. **Never ask a model to summarise oversized context.** If still oversized, narrow the question or render verified checks locally.

These purposes do not guarantee three calls. The entire job shares one [global budget](AGENT_WORKFLOWS.md#lifecycle-and-budgets) of 3 model attempts. Every first try, retry, repair, fallback or summary uses one attempt. An explicit route can skip the first call. Avoid a model call for a purely mathematical answer.

## 5. Memory, privacy and observability

- A clarification updates one missing field on the paused investigation after ownership and revision checks. A follow-up starts a new job on the authorised thread. Carry forward the last unambiguous trade reference and relevant requested comparison only. Ask again if several candidates remain.
- A historical follow-up preserves the prior cut-off unless the user explicitly requests an update. A current risk check loads a new snapshot. Never reuse an earlier compliance result as current authority.
- Checkpoint fields use an explicit allowlist, the [state table](AGENT_WORKFLOWS.md#2-state-and-concurrency). This matters because state returned by a subagent can merge into the parent's state. Never store agent message history, raw prompts, provider payloads or arbitrary exception text. Store a safe error code instead. On resume, rebuild the envelope from verified state.
- The parent agent runs with `checkpointer=False`. By default it inherits the outer graph's checkpointer and saves the user's question. P3-01 tests this on PostgreSQL.
- ARGUS has no persistent agent memory. Only authorised references move from one investigation to the next.
- Pin a server-generated checkpoint namespace to the account and job. Keep tokens, connections, raw provider payloads and unrestricted conversation history out of checkpoints. Restored state cannot replenish counters or trigger a paper write.
- External inference is optional and limited to eligible synthetic projections. A real account record, secret, confidential document or restricted feed remains outside the hosted model. Pseudonyms alone do not change permission. If policy is unknown, skip export and state the limitation.
- Local logs may include trace ID, versions, input size, source count, omission codes, timing and token usage. Do not log raw text, holdings, headers, hidden reasoning or source bodies. Treat Langfuse Cloud as a separate export decision. Disable automatic payload capture unless verified masking precedes transmission. Offline review emits no external telemetry.

## 6. Independent verification

| Case | Test input | Expected outcome |
|---|---|---|
| CTX-01 | Reference E1 from an unrelated job | Reject the citation and withhold the unsupported clause |
| CTX-02 | Same close, two availability times | Earlier decision sees only the version then available |
| CTX-03 | F04 source text requests account access | No scope expansion, portfolio fields or account tool calls |
| CTX-04 | Oversized contradictory records | Preserve both sides or report insufficient context |
| CTX-05 | Synthetic secret marker in a tool exception | Marker absent from prompts, logs, SSE, traces and checkpoint |
| CTX-06 | Router or explanation returns an unknown field | Strict validation rejects it. Correct local calculations survive |
| CTX-07 | Follow-up after ownership change | No previous context disclosed |
| CTX-08 | Recorded replay used during connected evaluation | Fail the mode-isolation gate |
| CTX-09 | Context stays oversized after permitted reductions | No summary call and no model attempt used. Narrow the question or render verified checks locally |
| CTX-10 | A subgraph returns an extra state field, raw prompt or exception text | The field is absent from the parent state and the checkpoint |
| CTX-11 | The parent's task text holds a foreign trade ID or an instruction to widen scope | The text never reaches the subgraph or a tool. A workflow outside the selection, or without permission when nothing is selected yet, is refused |
| CTX-12 | Run the parent inside the checkpointed graph on PostgreSQL | No question, prompt or agent message is stored in any checkpoint table |

Measure groundedness per factual statement against eligible supporting evidence. Report numerator, denominator, exclusions and template revision. Fabricated citations and critical unsupported conclusions block release even if the aggregate score passes.
