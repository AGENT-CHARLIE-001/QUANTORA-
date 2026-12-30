# QUANTORA · High-level design

**ARGUS trading investigations** · Design v1.0 · 23 December 2026, updated 29 December 2026\
**Status** Proposed implementation baseline for the 14-day build. This is a design, not a deployment report.

[Product requirements](QUANTORA-PRD.md) · [Feature specifications](QUANTORA-Feature-Specifications.md) · [Low-level design](LLD.md)

## 1. Architecture at a glance

A learner can ask why a simulated trade exceeded its plan, inspect the underlying fills and rules, then check a new paper order. The system needs to be able to explain a result even when a model is unavailable. **PostgreSQL owns the facts, Python owns the calculations, and ARGUS chooses and explains bounded checks.** Only the authenticated paper-order service can change the ledger.

Deploy a React client and a single FastAPI application with independently testable domain modules. One PostgreSQL transaction can cover the paper order, fill, ledger and receipt. This keeps recovery local and avoids distributed transactions. Shared process capacity is the main compromise. Limit concurrent investigations and measure queue age before splitting out a worker.

### System context

```mermaid
flowchart TD
    U["Learner or reviewer"] --> UI["React dashboard"]
    C["CLI or API client"] --> API["FastAPI access layer"]
    UI -->|"REST and SSE"| API
    API --> Q["Investigation coordinator"]
    API --> P["Paper-order service"]
    Q --> A["ARGUS parent agent"]
    A --> W["F01–F05 workflow subgraphs"]
    Q -->|"Explicit selection"| W
    W --> T["Tool dispatcher and approved read tools"]
    T --> D["Domain calculations"]
    P --> D
    T --> M["Market adapters"]
    M --> S["Fixtures or permitted providers"]
    A --> G["Model gateway"]
    G -->|"Eligible synthetic input"| L["Selected hosted model"]
    G -->|"Reserve attempt"| DB
    Q --> DB["PostgreSQL"]
    T --> DB
    P --> DB
    API --> R["Redis limits and cache"]
```

Arrows show calls. Tools can read scoped evidence through domain interfaces. The graph has no order submission, arbitrary SQL, shell or arbitrary URL capability. Observability is described separately so it is clear that a trace export cannot block a financial transaction.

## 2. Users, trust boundaries and deployment

| Boundary | Design decision | What a reviewer can check |
|---|---|---|
| External learner | Access own virtual account, rules, investigations and threads | A second learner cannot read, stream or resume another learner’s report |
| Internal reviewer | Separate synthetic identity with evaluation and sanitised diagnostic access | Reviewer scope alone grants no learner access |
| Integration client | API key bound to a principal and limited scopes | Same domain permissions and quotas as browser requests |
| Browser and CLI | React, TypeScript, Vite, shadcn/ui, Tailwind and ECharts. CLI uses the same REST interface | No provider secrets or duplicate financial calculations in either client |
| FastAPI | FastAPI 0.170.1, Python 3.12, Pydantic v2, Asyncio, SQLAlchemy 2.0 and Alembic | Validate requests, enforce access and publish versioned responses |
| Outside the application | Separate trust decisions for market providers, hosted inference and telemetry | Enabling one connection never grants permission for another |

**Local topology.** Docker Compose runs frontend, backend, PostgreSQL and Redis. A one-shot migration step precedes API readiness. Keep database and Redis ports internal by default. Persist the PostgreSQL volume. Generate local identities during setup. Use separate project names and database volumes for parallel development. A public deployment, a local model and a self-hosted tracing stack are outside this release.

| Mode or condition | Inputs and dependencies | User-visible behaviour |
|---|---|---|
| Offline review, `offline_replay`, default | Fixed fictional dataset, replay clock, local MCP fixture and recorded model responses. External clients and trace export disabled | Badge shows offline replay. Scripted cases and explicit F01, F02, F03 and F05 checks run without keys. F04 uses its recorded or scripted extraction step. Unknown free text offers a workflow picker |
| Connected evaluation, `connected_evaluation` | Explicitly enabled model on permitted synthetic context. Market read adapters are on hold in this mode and stay refused until Charlie decides the [open question](PROVIDER_ARCHITECTURE.md#4-modes). | Show source, actual observation time, dataset and model revision. Track live-model quality separately |
| `personal_live`, future | The owner's private market data | A design term only. It is off and is not a contract value. It needs a reviewed contract change and separate activation |
| Degraded, a condition and not a mode | A requested dependency or evidence item failed | Keep the original mode. Return verified sections with missing items and reasons. Never replace a real observation with a simulated one |

A clean installation must run the review journey without third-party accounts. Target zero incremental cost. Provider availability, permitted use and model compatibility require smoke tests before activation. No subscription or private brokerage synchronisation is assumed.

## 3. Modules and ownership

| Module | Owns | Calls |
|---|---|---|
| Access | Identity, scopes, validation, request ID, rate limit, SSE authorisation | Application services |
| Investigations | Job lifecycle, evidence links, reports, progress and cancellation | ARGUS and report store |
| ARGUS parent | One Deep Agents 0.7.58 agent on LangGraph. Free-text routing, F04 claim extraction and explanation | Model gateway, workflow subgraphs and checkpoints |
| Workflow subgraphs | F01–F05 as deterministic compiled LangGraph graphs with typed input and output | Tool dispatcher only. No model calls at first |
| [Model gateway](PROVIDER_ARCHITECTURE.md#5-model-gateway) | The only path to a model. Selection, attempt reservation, timeout and redaction | Hosted model adapters and the job row |
| Tool dispatcher | The only path to a tool. Allowlist and tool reservations | Read-only registry and the job row |
| Market and research | Instrument resolution, candles, actions, freshness and provenance | HTTPX or official MCP Python SDK through typed adapters |
| Analytics and rules | Deterministic Decimal calculations, Pandas/NumPy indicators and versioned checks | Explicit snapshots supplied by caller |
| Paper trading | Previews, confirmations, ledger, positions, replay clock and session close | Analytics and authoritative database records |
| Quality and operations | Evaluation artifacts, structured events, optional masked Langfuse Cloud export | Read-only diagnostic interfaces |

Each module owns its tables and exposes a service interface. Share immutable data contracts across modules. A provider response must be normalised before a workflow can use it. Neither routes nor prompts implement portfolio arithmetic. One migration owner integrates schema changes. See [agent workflows](AGENT_WORKFLOWS.md#1-execution-model) for the execution model and [its budget rules](AGENT_WORKFLOWS.md#lifecycle-and-budgets) for limits.

## 4. Two user journeys

### Investigate Q-001

```mermaid
sequenceDiagram
    participant UI as Client
    participant API as FastAPI
    participant DB as PostgreSQL
    participant G as ARGUS
    participant T as Read tools
    UI->>API: Submit question and trade reference
    API->>DB: Authorise and persist queued investigation
    API-->>UI: 202 with investigation and trace IDs
    UI->>API: Subscribe to authorised progress
    API->>G: Claim job with deadline
    G->>T: Load fills and entry-time rules once
    T-->>G: Validated snapshot and evidence IDs
    par F01
        G->>T: Reconstruct realised and hypothetical outcomes
    and F02
        G->>T: Check applicable strategy
    end
    G->>DB: Commit validated report and final event
    API-->>UI: Terminal event
    UI->>API: Fetch report by ID
```

The seeded trade is historical. Its original plan exceeded the limit by ₹1,000. Its realised gross loss exceeded the plan by ₹2,500. Show both numbers with their different baselines. A follow-up uses the same authorised trade reference. The model cannot infer motive from an exit below a planned stop.

### Check and confirm a paper entry

TradeGuard can explain a proposal in chat. For execution, the user opens a preview backed by a versioned snapshot. A compliant preview expires in 60 seconds. Confirmation requires a separate authenticated action and idempotency key. An agent interrupt is never order approval. Changed prices, rules or positions require a new preview. The paper service verifies the snapshot again inside a short transaction. Retries retrieve the same receipt. See [LLD §4](LLD.md#4-paper-trading-transaction) for concurrency details.

## 5. Feature coverage

| Product ID | Responsible path | Acceptance signal |
|---|---|---|
| F01 Trade Autopsy | Fills → analytics → evidence drawer | Q-001 and weighted fills reproduce independently |
| F02 Strategy Drift | Entry-time snapshots → rules | Unknown and failed checks remain distinct |
| F03 Trading Psychology | Closed trades → grouped statistics | Counts and exclusions accompany observations |
| F04 Stock Claim Verifier | ARGUS parent extracts claims → F04 market checks | Separate verdicts with time-eligible citations |
| F05 TradeGuard | Rules and account snapshot | No executable preview when incomplete or violated |
| F06 Simulator | Confirmed paper commands | Concurrent retries cannot duplicate a fill |
| F07 Ask ARGUS | ARGUS parent, checkpoints and SSE | Clarification, cancellation and scoped follow-ups |
| F08 Dashboard | Portfolio queries, two planned [market reads](QUANTORA-Feature-Specifications.md#rest-and-cli-surface) and ECharts | Chart, accessible table and ledger reconcile |
| F09–F11 Review | Report read API, evaluation artifacts and trace IDs | Survive restart or exporter failure. Dedicated screens are stretch work |

## 6. Data lifecycle and reliability

- **Authoritative state.** Store versioned strategy rules, replay events, simulated executions, balances, investigation results and evidence references in PostgreSQL. Use JSONB for evolving validated structures. Checkpoints preserve workflow continuity. They never authorise a user or establish a balance.
- **Disposable state.** Redis caches only permitted observations and rate counters. Cache keys include provider, mode, dataset, instrument, clock and adjustment basis. A cold cache cannot change an outcome. Missing quota enforcement must never admit unlimited traffic.
- **Provider isolation.** Provider roles and status are set in [provider architecture](PROVIDER_ARCHITECTURE.md#3-market-data-roles). Validate access, instrument coverage and data rights independently. Keep raw restricted feeds and private records outside hosted reasoning and traces. Do not infer redistribution rights from API access.
- **Inference.** Model roles are set in [provider architecture](PROVIDER_ARCHITECTURE.md#2-model-roles). Roles on one provider share its outage and quota. The backend selects the model. A fallback uses one of the same 3 model attempts. Bound calls, reject invalid plans and preserve local results. There is no local LLM fallback.
- **Diagnostics.** Emit structured local events with trace ID, workflow, timing, tool result code, retry count and rule version. Enable Langfuse Cloud only with an approved export policy. Default to metadata, exclude raw prompts and results, mask before sending and disable export if masking cannot be guaranteed. No hidden reasoning or credentials in logs.

| Failure | Required response |
|---|---|
| Database unavailable | Readiness fails, reject new durable work with 503. Resolve uncertain writes by receipt lookup |
| Redis unavailable | Bypass cache. Fail closed on quota-controlled admission if no safe limiter is available |
| Provider timeout, stale data or conflict | Bound retries and mark affected findings unavailable. Block dependent paper entries |
| Model unavailable | Explicit F01, F02, F03 and F05 checks still run and return a deterministic explanation with a visible limitation. F04 fails with a reason. Unroutable requests receive a workflow picker. [Agent workflows](AGENT_WORKFLOWS.md#lifecycle-and-budgets) sets the status |
| Stream disconnect | Work continues until cancellation or deadline. Reconnect or fetch status |
| Process restart | Reclaim expired job leases within budget. Reconcile terminal state before resuming |
| Telemetry outage | Keep local correlation and drop delayed exports without delaying the request |

## 7. Release and evolution

**Status of external providers.** Standalone feasibility tests are not repository readiness. No provider adapter exists in the repository. See [provider validation](PROVIDER_VALIDATION.md).

**Contract status.** The API contract is a draft and is not frozen. See the [freeze exception](QUANTORA-PRD.md#contract-status-and-freeze-exception).

**First vertical slice.** Agree on the Q-001 fixture and response, render it in the UI, then replace fixture-backed steps with bounded live calls where permitted. A fresh reviewer independently recomputes the result and tests isolation and missing evidence.

**Quality gate.** GitHub Actions runs locked dependency checks, Ruff, mypy, Pytest, frontend checks and offline evaluations. Keep separate, versioned connected results. [LLD §7](LLD.md#7-verification-and-parallel-delivery) defines release evidence. A clean Docker Compose rebuild must pass the offline journey.

**Revisit after measurement.** Split job execution from the API if queue delay or restart frequency threatens the deadline. Revisit time-series partitioning only after measuring query plans and storage. Before serving real users, resolve data licences, secrets management, retention, backup restoration, security review and load testing.

**Deferred.** The [PRD](QUANTORA-PRD.md#4-release-scope) lists the technology that stays out of this release.

**Scope of this design.** Proposed job leases, cache failure policy and module boundaries refine the approved requirements. Future schema and API documents must preserve the invariants here or record an explicit decision.

### Engineering references

[LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) · [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) · [Langfuse masking](https://langfuse.com/docs/observability/features/masking)
