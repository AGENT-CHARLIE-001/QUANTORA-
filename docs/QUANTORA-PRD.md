# QUANTORA · Product requirements

**Powered by ARGUS** · Every trade leaves evidence.  
Final 1.0 · 23 December 2026, updated 29 December 2026 · Product owner Charlie · 14-day code-a-thon

**Build baseline** — The scope and acceptance criteria below define the first build. Provider integrations and evaluation results remain to be verified.

## 1. The problem

A trader sees a ₹4,500 loss. The trade record alone cannot tell them whether the original plan exceeded their risk limit, how much the exit differed from the plan, or whether the same pattern appears across trades. A market rumour adds another question. Which parts can be checked against evidence available at that time?

QUANTORA brings the plan, simulated executions, applicable rules and market observations into one investigation. ARGUS selects the checks, retrieves permitted evidence and explains verified results. Python computes financial values and enforces rules. The user can inspect each finding and see what remains unknown.

**Success means a reviewer can reproduce the result, inspect the source of each number, and watch the system decline an unsupported conclusion.** Trading returns are outside the success criteria.

## 2. Who uses it?

| User | Job to complete | Access boundary |
|---|---|---|
| External learner | Practise a trade, check a plan, investigate past decisions | Own simulated account, rules, conversations and reports |
| Internal reviewer | Reproduce a failure and verify quality | Synthetic review account, aggregate evaluation results and sanitised traces. No automatic access to learner records |
| Developer or integration client | Run a case through REST or the CLI | Scoped API key bound to a principal. Same ownership checks as the UI |

A fresh installation includes separate learner and reviewer identities and a resettable synthetic dataset. The reviewer needs no brokerage account. Supplied credentials must be generated locally or configured during setup.

## 3. The first five minutes

1. **Open the dashboard.** A persistent “Simulated” label, account balance, replay time and data source establish what the user is seeing. Open the seeded losing trade.
2. **Ask ARGUS** “Why did I lose more than planned, and did I break my rules?” See progress, the entry and exit on the chart, a calculation and the rule version that applied at entry.
3. **Inspect the answer.** Click a finding to view the fill or rule that supports it. Ask “What if I had exited at my planned stop?” The report keeps the hypothetical outcome separate.
4. **Try a new plan.** TradeGuard explains a limit breach before submission. Change the size, recheck, and explicitly confirm the compliant paper order. A chat message alone cannot submit it.
5. **Challenge the evidence.** Submit a two-part market claim. Remove one evidence source in the test fixture. The remaining supported finding survives and the missing part becomes unverified.
6. **Review quality.** Open the trace by request ID and run the offline suite. Compare results to the approved baseline.

### Canonical demonstration case Q-001

All values are synthetic. The seeded trade was imported as a past example of a violation, so it can exist even though new violating orders are blocked.

| Observation | Reproducible result |
|---|---|
| 100 shares bought at ₹1,500 and sold at ₹1,455 | Gross P&L = (1,455 − 1,500) × 100 = −₹4,500 |
| Written stop ₹1,480 | Planned risk = (1,500 − 1,480) × 100 = ₹2,000 |
| Applicable risk ceiling ₹1,000 | The plan exceeded the ceiling by ₹1,000 |
| Hypothetical sale at ₹1,480 | Gross loss ₹2,000, which is ₹2,500 less than the actual gross loss |

The report must distinguish the two differences. A fill below the stop does not establish intent, guarantee a stop fill, or prove a market event caused the loss.

## 4. Release scope

| ID | Required user outcome | Minimum scope |
|---|---|---|
| F01 Trade Autopsy | Reconstruct one closed trade | Fills, gross P&L, risk comparison, hypothetical stop and evidence |
| F02 Strategy Drift | See where a plan was followed | Time, size/risk and one moving-average condition against versioned rules |
| F03 Trading Psychology | Examine repeatable behaviour | Holding duration, post-loss sizing and frequency with sample sizes |
| F04 Stock Claim Verifier | Check factual market assertions | Price move, relative volume and split or bonus claims |
| F05 TradeGuard | Check a proposed paper order | Rule-by-rule outcome, projected exposure and blocking reasons |
| F06 Paper trading | Practise an intraday or delivery round trip | Long-only, whole shares, simulated market fills and a ledger |
| F07 Ask ARGUS | Ask a follow-up or combine workflows | One ARGUS parent agent, five workflow subgraphs, bounded evidence gathering and clarification |
| F08 Dashboard | Navigate from holdings to an investigation | Cash, holdings, realised and unrealised gross P&L, chart, filters and evidence |
| F09–F11 Review surfaces | Review previous investigations, scores and traces | Persisted reports, JSON results and trace IDs required. Dedicated screens are stretch work |

**Out of scope** — Real order endpoints, private portfolio synchronisation, personalised buy/sell recommendations, price prediction, derivatives, shorts, leverage, broker-accurate tax or fee calculations, arbitrary strategy code, psychiatric inference and public deployment. No local LLM is planned.

**Deferred** — Embeddings, reranking, vector databases, pgvector, persistent agent memory, autonomous research, cloud deployment and real trading. Do not add them without a decision from Charlie.

## 5. Operating modes and provider boundaries

| Mode or condition | Expected behaviour |
|---|---|
| Offline review, `offline_replay` | Seeded fictional candles, instruments, rules and executions. No external calls. Deterministic checks and labelled recorded model responses for scripted cases. Unsupported free text returns a clear limitation. |
| Connected evaluation, `connected_evaluation` | Run the actual ARGUS parent and the selected hosted model on explicitly authorised synthetic inputs. No actual private trading data. Test each external read adapter separately. External market sources are on hold in this mode until Charlie decides the [open question](PROVIDER_ARCHITECTURE.md#4-modes). Show model, source and timestamp. |
| `personal_live`, future | The owner's private market data. A design term only. It is off and is not a contract value. It needs a reviewed contract change and separate activation. |
| Degraded, a condition and not a mode | Preserve verified tool results, flag missing evidence, and show a deterministic summary if inference fails. Never silently substitute fictional prices for unavailable market data. |

For the two-week build, target one validated market adapter and one read-only MCP path where permitted. Support a local synthetic MCP fixture for repeatable tests. [Provider architecture](PROVIDER_ARCHITECTURE.md) sets the role and status of every model and market source. Standalone provider feasibility is not repository readiness. No provider adapter exists in the repository yet. See [provider validation](PROVIDER_VALIDATION.md). Do not purchase subscriptions or provision live trading access. Verify each provider’s permitted use before sending, storing or displaying data. No reviewer-facing redistribution of broker feeds is assumed.

**Launch boundary** — This is a local, production-oriented evaluation build. Serving real customers requires suitable provider agreements, deployment security review, operational monitoring and load tests. An offline replay alone cannot establish live agent quality.

## 6. Engineering commitments

| Area | Agreed design |
|---|---|
| Backend | Python 3.12, FastAPI 0.170.1 modular monolith, Pydantic v2, Asyncio, HTTPX, Tenacity, SlowAPI, SSE |
| Persistence | PostgreSQL with JSONB, SQLAlchemy 2.0, Alembic and LangGraph PostgreSQL checkpoints. Redis for permitted temporary data and rate counters |
| Intelligence | One Deep Agents 0.7.58 parent agent on the LangGraph runtime. F01–F05 are deterministic compiled LangGraph subgraphs. LangChain and the official MCP Python SDK with typed wrappers. One model gateway. See [agent workflows](AGENT_WORKFLOWS.md#1-execution-model). Evaluate each [model role](PROVIDER_ARCHITECTURE.md#2-model-roles) before relying on it |
| Agent limits | 3 model attempts, 8 logical tool calls and 60 seconds of execution per investigation. See the [budget rules](AGENT_WORKFLOWS.md#lifecycle-and-budgets) |
| Financial engine | Deterministic Python with Decimal for money, Pandas and NumPy for analytics. Server-side calculations take precedence. A model never calculates an amount |
| Client | React, Vite, TypeScript, shadcn/ui, Tailwind CSS and Apache ECharts |
| Access and traces | JWT, scoped API keys, local Structlog logs and optional Langfuse Cloud exports with masking |
| Delivery | uv, Ruff, mypy, Pytest, custom rubric runner, GitHub Actions and Docker Compose. Local-first with a ₹0 incremental cost target |

## 7. What must pass before submission?

These are prospective gates. Publish measured results and failures, including skipped or unavailable connected checks.

| Company requirement | Acceptance evidence |
|---|---|
| End-to-end bounded agent | Five feature case sets, documented input/output schemas, tool allowlist, one multi-intent demonstration |
| Another user can run it | Fresh-clone test with documented setup, seed/reset, REST example, CLI example and browser journey |
| Safe access | Tests for ownership, scopes, request size, timeout, rate limit, injection, duplicate order and unavailable dependencies |
| Context and traceability | Every completed investigation has evidence pointers, trace ID, workflow versions, source time and tool outcomes |
| Evaluation | 100 labelled cases, offline runner, scoring rubric, baseline, generated results and failure analysis. Independent live-model report |
| Regression | CI fails on critical violations, broken contracts, numerical errors or a failed quality threshold |
| Documentation | README covers permissions, data handling, setup, examples, evaluation interpretation, limitations and hardening steps |

The companion [QUANTORA-Feature-Specifications.md](./QUANTORA-Feature-Specifications.md) defines detailed scenarios, release thresholds and interfaces.

## 8. Fourteen-day delivery plan

| Days | Claude Code Session A | Claude Code Session B | Independent checkpoint |
|---|---|---|---|
| 1–2 | OpenAPI contracts, DB and CI | Offline provider probes, UI shell, fixture review and mock client | Agree on shared draft schemas and Q-001 expected values |
| 3–5 | Auth, data adapters, risk and evidence interfaces | Paper ledger, simulator and dashboard against fixtures | Confirm one paper round trip and data isolation |
| 6–8 | ARGUS parent, F01, F05, checkpointing | F02, F03, charts and report components | Run Q-001 and cross-review numerical tests |
| 9–10 | F04, SSE, provider failure paths | F07–F08 UI integration, evidence interactions | Run full journey and time-travel tests |
| 11–12 | Reliability, tracing and regression gates | Accessibility, end-to-end tests and rubric scoring | Rerun the fixed suite against integrated commit |
| 13–14 | Fix blockers, reproduce installation | Document results, record demo and limitations | Fresh reviewer verifies release commit |

Write tests with each feature. Cut dedicated history, evaluation and trace screens first if the schedule slips, followed by extra external adapters. Keep all five bounded checks, the working agent path, safety controls and evaluations.

### Contract status and freeze exception

This plan first required a frozen response contract before parallel work. [Charlie's ruling of 29 December 2026, D-009,](../TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026) supersedes that rule. Phase 1 closed as foundation complete. Contract 1.0.0-draft.5 is **not frozen**. Parallel work may use a recorded draft revision.

Any contract change needs a new draft revision, updated examples, regenerated OpenAPI and frontend types, consumer regression tests and independent review.

## 9. Coordination and approval

Charlie owns scope and release decisions. From W02, CA-00 coordinates Session A and shared status. CB-00 runs Session B. ChatGPT supports planning and technical review. Follow the [dispatch](../TASKS.md#dispatch-log) for exact assignments and [review protocol](REVIEW_PROTOCOL.md) for independent evidence. Use isolated worktrees, separate branches, scoped files and one owner per shared contract or migration sequence. Before each task, read COMMON.md, assigned feature sections and the accepted contract revision. Each task report records decisions, changed interfaces, commit, tests and unresolved issues. One integration owner consolidates approved changes into COMMON.md and links the decision history. A fresh reviewer verifies the integrated diff and reruns acceptance cases. Review work is independent of implementation.

**First milestone** — Demonstrate Q-001 through a seeded API response and matching ECharts view. Backend and UI work share one recorded draft revision, under the [freeze exception](#contract-status-and-freeze-exception). The first connected smoke test must verify schema adherence and read-only tool selection before relying on the model.
