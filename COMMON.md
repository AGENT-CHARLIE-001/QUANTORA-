# QUANTORA · Shared engineering context

**1 January 2027 · Wave 04 implemented and verified · contract draft.6, not frozen**

## Start here

Charlie owns product scope, external activation and release. ChatGPT helps with planning and independent technical review. Two independent Claude Code sessions implement the project. CA-00 (new Session A) owns shared status and integration. CB-00 (existing Session B) owns its delegated work and sends evidence to CA-00. No former coordinator remains active.

QUANTORA helps a user investigate a simulated Indian equity trade, see the source for each calculation and check a proposed entry. ARGUS runs five bounded, read-only workflows. Paper execution requires a separate explicit user action. Start with the [PRD](docs/QUANTORA-PRD.md), [feature cases](docs/QUANTORA-Feature-Specifications.md) and [current dispatch](TASKS.md#dispatch-log).

| Reference | What to use it for |
|---|---|
| [W04 implementation](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/3ea9de02a404436246daf5bc8a510979ac17a9c4) | Baseline after Wave 04 `3ea9de02a404436246daf5bc8a510979ac17a9c4`, part of main. Adds access and login, market reads, analytics and rule calculations, dashboard and paper screens. They are tested but not connected: no main.py, no mounted route or screen before P2-07. No agent or live connection exists |
| [W04 base](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/c27ad5b55a4b76499ef7e398b1bfe1114638b953) | Earlier base `c27ad5b55a4b76499ef7e398b1bfe1114638b953`. Contract draft.6 with 15 operations, client and types, seeded candles, revised architecture and provider documents. No handler, login, agent or live connection exists |
| [W03 main](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/11a630daf425059f0e0e05c556aec6dbdf6bfd47) | Earlier preparation base `11a630daf425059f0e0e05c556aec6dbdf6bfd47` |
| [W02 main](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/7b2cb68d83008ce3fe7e484d84f293a6429190a4) | Earlier W03 implementation base `7b2cb68d83008ce3fe7e484d84f293a6429190a4` |
| [W01 main](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/0c60ce1a538f184bdd03b663e65d67829a104cfa) | Earlier W02 implementation base `0c60ce1a538f184bdd03b663e65d67829a104cfa`. W01 delivered infrastructure, typed contracts, the UI shell and 100 labelled cases. Runtime services and evaluation scores are still pending |
| [W01 closure](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/c9eded6c1022234d9edd47393067c0f726d75e18) | Historical review and merge evidence |
| [Prior dispatch](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/ee1f9b1574ce23b71583d443d9da591914a68493) | Superseded planning snapshot. Do not start from the old writer branches |
| `docs/claude-w04-dispatch` | Authoritative coordination branch. Read its CLAUDE.md, TASKS.md, COMMON.md and review protocol even when a feature checkout holds older instructions. It replaces `docs/claude-w04-prep`, kept as history |

**D-004 · Historical. Charlie authorised the handover on 26 December.** CA-01 owns P1-05, CA-02 owns P1-06 and CB-02 owns P1-08. All three can begin together after individual checkout checks. Only CA-00 records acknowledgements. W03, merge, contract freeze and live access remain outside this dispatch. The old CX and CC labels below identify past work. Follow current assignments for any open follow-ups.

**Carry forward** — Keep historical Q-001 separate from the fresh ₹1,00,000 simulator. Preserve unknown comparisons, typed workflow outcomes and distinct read compatibility for the compact API example. Explicit conflicting F05 references fail validation. Contract draft.6 on main has 15 operations, including the two read-only market operations of D-013. Any other public endpoint needs a separate approved change. Preserve the app compiler and test generated types independently. Retain the remaining review conditions in [W01 evidence](TASKS.md#w01-authorised-merge--25-december-2026).

## Current position

| Item | Recorded state |
|---|---|
| Product | Local-first investigation and paper trading for NSE cash equities, intraday and delivery. Fourteen-day target, ₹0 incremental development target |
| Design snapshot | Eleven design documents at [8831bcb](https://github.com/AGENT-CHARLIE-001/QUANTORA-/tree/8831bcbecf5efefd06e17c7e82e917b02b7b1da4/docs). Historical reference only. Use the task's accepted base SHA for work |
| Phase | Phase 1 closed as foundation complete under D-009. Main holds contract draft.6, not frozen. Wave 04 is implemented, verified and approved by Charlie for main on 1 January 2027 |
| Implementation handoff | [Fourteen-day plan](docs/DEVELOPMENT_PLAN.md) and [task register](TASKS.md). CA-00 coordinates |
| First integration target | Q-001 through a seeded API, typed client, ECharts trade view and evidence drawer |
| Dispatch | [W04 dispatch, complete](TASKS.md#w04-dispatch-proposal--on-hold--30-december-2026) |

## Shared goal and constraints

A reviewer must be able to reproduce the calculations and see the evidence and uncertainty behind each finding. F01 reconstructs a trade, F02 checks strategy, F03 describes behaviour, F04 verifies claims and F05 checks a proposal. F06–F08 cover the simulator, chat and dashboard. F09–F11 require durable reports, evaluation artifacts and traceability even if dedicated screens are deferred.

- Keep FastAPI 0.170.1 as a modular monolith. Use Python 3.12, uv, Pydantic v2, SQLAlchemy 2.0, Alembic, PostgreSQL, Redis, Asyncio, HTTPX, Tenacity and SSE. Rate limits are counted directly in Redis, without a rate-limiting package. PostgreSQL owns financial state. Use Decimal for money.
- Use Deep Agents 0.7.58 as the ARGUS parent on the LangGraph runtime. F01–F05 are deterministic compiled LangGraph subgraphs that make no model calls of their own. Use PostgreSQL checkpoints and typed official MCP Python SDK wrappers. No local LLM fallback. LangSmith tracing stays disabled. Provider roles are in [provider architecture](docs/PROVIDER_ARCHITECTURE.md). Keep provider activation separate from building an adapter. Do not add embeddings, reranking, vector databases, persistent agent memory or cloud deployment.
- Use React, Vite, TypeScript, shadcn/ui, Tailwind and Apache ECharts. The UI displays authoritative amounts. Do not duplicate the financial engine in the browser.
- Docker Compose runs the local stack. Use Structlog locally and optional masked Langfuse Cloud telemetry. Offline review has zero external calls. Keep connected evaluation distinct from recorded replay.
- ARGUS only reads business data. No real trading, direct paper execution from chat, account synchronisation or paid provisioning. Paper commands require the documented user actions. Never upload private records, keys or raw traces.
- Allow at most 3 model attempts, 8 logical tool calls and 60 seconds of execution per investigation, shared across every branch, retry, fallback, repair and model-written summary. One model call may take 25 seconds or the remaining deadline, whichever is smaller. No counter reset on resume. Respect original availability times and ownership at every read.

## Which document decides?

| Question | Authoritative reference |
|---|---|
| Purpose and scope | [PRD](docs/QUANTORA-PRD.md) and [feature acceptance cases](docs/QUANTORA-Feature-Specifications.md) |
| Module boundaries and transactions | [HLD](docs/HLD.md) and [LLD](docs/LLD.md) |
| Tables, keys and migrations | [Database schema](docs/DATABASE_SCHEMA.md) |
| Wire format, scopes, statuses and events | [API contracts](docs/API_CONTRACTS.md) |
| Routing, state and evidence | [Agent workflows](docs/AGENT_WORKFLOWS.md) and [context engineering](docs/CONTEXT_ENGINEERING.md) |
| Provider roles, limits and validation evidence | [Provider architecture](docs/PROVIDER_ARCHITECTURE.md) and [provider validation](docs/PROVIDER_VALIDATION.md) |
| Permitted actions and data handling | [Tool permissions](docs/TOOL_PERMISSIONS.md) and [security](docs/SECURITY.md) |
| Quality thresholds and review | [Evaluation strategy](docs/EVALUATION_STRATEGY.md) and [review protocol](docs/REVIEW_PROTOCOL.md) |

A task narrows work within these contracts. A mock, generated file, chat summary or earlier branch cannot silently change them. If two accepted sources disagree, identify the conflicting sections and affected paths, notify the coordinator and continue independent work. Keep the safer behaviour pending resolution. Charlie owns changes to product scope, external data use, cost and release.

## Parallel execution

The [execution plan](docs/SUBAGENT_EXECUTION_PLAN.md) maps the [task register](TASKS.md) to 16 waves. CA-00 coordinates Session A and the register. CB-00 coordinates Session B and returns its handoffs to CA-00. Only the designated coordinator may change assignments, record decisions here or integrate authorised changes. Charlie retains scope and release authority.

Exchange exact commit IDs through the task channel. Acknowledge the accepted revision before writing. Review each row in a fresh opposite-team session, then verify the combined candidate independently. A planned slot grants no write access. Queue excess work and keep every unreserved path read-only.

## One writer per change

| Area | Default lead | Boundary |
|---|---|---|
| API schema, Q-001 service, domain validation, backend tests | Session A | Publish versioned response examples before UI integration. No edits to the typed client or charts |
| Typed client, ECharts, evidence drawer, UI and component tests | Session B | Consume the agreed examples. Report contract gaps to CA-00. Backend work requires a separate reservation |
| Other feature modules and tests | Named task owner | Assign exact directories and test paths first. Module ownership can rotate by phase |
| Shared files and integration | One designated coordinator per phase | Own COMMON.md, task status, contract publication, merge order, CI and Compose. Delegate each shared path to only one writer at a time |
| Alembic revisions | One named migration owner | Serialise revisions, check the current head and test upgrades. Do not create competing heads |
| Verification | Fresh non-author | Inspect the candidate and rerun checks. Return findings without editing the candidate |

Default leads describe responsibility, not permission to edit an entire tree. The coordinator reserves manifests and lockfiles together, combined fixtures, generated clients, shared configuration, root instructions and schema changes explicitly. If a worker needs a shared change, send a proposal to the owner. Never repair a conflict by deleting someone else's edits.

**Reservation changes** — The coordinator records a handover only after the outgoing owner supplies its latest SHA, pending edits and explicit release. The incoming owner acknowledges the new base before writing. A silent or disconnected worker does not automatically surrender its paths. If the coordinator changes, record the successor and handover commit in the shared task register.

## Task protocol

1. The coordinator publishes a task ID, owner, phase, accepted base SHA, contract revision, write paths, shared-file reservations, dependencies, acceptance IDs and reviewer. Before the task register exists, use one explicit written handoff with the same fields. A direct owner instruction can serve as the handoff for standalone work. When coordinating parallel implementation, leave unassigned areas read-only.
2. Use one branch and one isolated Git worktree per concurrent writer. Name branches `feature/<phase>-<task>-<owner>`. Check branch, HEAD and dirty files. Isolate ports, Compose project names, test databases, Redis prefixes and volumes. Never reset another workspace.
3. Acknowledge the assignment and base. Split delegated work into disjoint child tasks. A parent cannot edit a delegated path until it is handed back. Use read-only helpers or run sequentially when isolation is unavailable.
4. Record decisions, contract dependencies, changed files, checks, limitations and handoff SHA. Send task evidence to the coordinator using the [review template](docs/REVIEW_PROTOCOL.md). No simultaneous edits to the common log.
5. The coordinator integrates accepted dependencies in order. New contract versions require explicit acknowledgement and reruns by every affected consumer. Git conflicts and clean merges that change semantics both require review.

### Decision index

| ID | Decision | State | Evidence |
|---|---|---|---|
| D-001 | Paper-only local build with five bounded workflows | Accepted | PRD and feature cases |
| D-002 | Shared PostgreSQL authority, read-only graph tools and optional Langfuse Cloud | Accepted | HLD, database schema and security design |
| D-003 | First split uses the Q-001 API and a shared UI fixture | Accepted | LLD and feature handoff |
| D-004 | Session A and Session B replace the earlier coordinators. CA-00 owns the register | Accepted by Charlie, 26 December 2026 | [Register](TASKS.md#dispatch-log) |
| D-005 | API rulings W02-P1 to W02-P6: generic 404 for foreign or unknown preview references and malformed path ids, 422 for bad required headers, nonempty cancel bodies and non-forward advances, and an origin-only client base URL | Accepted by Charlie, 26 December 2026 | [Register](TASKS.md#p1-06-verdict-and-follow-ups--cb-r-06--26-december-2026) |
| D-006 | Rulings W02-P7 to W02-P16 with conditions: service-owned paper and job rules with database tests, restricted provisioning and verifier reads, mutable-row locking, complete F02 accounting, typed INR findings, session-open frequency rules, RATE_LIMITED and response safety limits | Accepted by Charlie, 26 December 2026 | [Register](TASKS.md#approved-rulings-and-conditions) |
| D-007 | W02 merged by fast-forward to 7b2cb68d83008ce3fe7e484d84f293a6429190a4 after an external review, approve with conditions | Accepted by Charlie, 26 December 2026 | [Register](TASKS.md#dispatch-log) |
| D-008 | W02-P17: a failed investigation stores a safe code, message and retryable flag, written atomically with the status by additive migration 0002. W03 decisions W03-D1 to W03-D8 apply it and set the type generator | W02-P17 accepted by Charlie. W03-D1 to D8 set by CA-00 within that authorisation | [Register](TASKS.md#dispatch-log) |
| D-009 | Phase 1 closes as foundation complete with contract 1.0.0-draft.5 unfrozen. Explicit exception to the PRD rule that the response contract is frozen before parallel work. Every contract change needs a new revision, regenerated artifacts, consumer regression tests and independent review. W03 merged by fast-forward to 11a630daf425059f0e0e05c556aec6dbdf6bfd47 | Accepted by Charlie, 29 December 2026 | [Register](TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026) |
| D-010 | FastAPI 0.170.1. Deep Agents 0.7.58 as the ARGUS parent over deterministic compiled LangGraph workflows, with the listed exclusions and startup checks. Supersedes the single LangGraph orchestrator | Accepted by Charlie, 29 December 2026 | [Register](TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026) |
| D-011 | One global budget per investigation, owned by the model gateway and tool dispatcher, reserved atomically and kept across restart and resume | Accepted by Charlie, 29 December 2026. Implemented by P3-01 and P3-02 | [Register](TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026) |
| D-012 | Provider roles and deferred technology. All activation flags stay false | Accepted by Charlie, 29 December 2026 | [Register](TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026) |
| D-013 | Read-only GET /api/v1/market/instruments and GET /api/v1/market/candles over the account's own dataset. Resolves C01-D1 and C01-D2 | Accepted by Charlie, 29 December 2026. Contract draft.6 verified, no handler or screen yet | [Register](TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026) |
| D-014 | A valid clarification opens a new 60-second active window. Used budgets stay consumed. Attempts are bounded | Accepted by Charlie, 30 December 2026 | [Register](TASKS.md#w04-dispatch-proposal--on-hold--30-december-2026) |
| D-015 | Connected evaluation is synthetic-data-only. No external market source in that mode | Accepted by Charlie, 30 December 2026 | [Register](TASKS.md#w04-dispatch-proposal--on-hold--30-december-2026) |
| D-016 | Completed with a stated limitation when only the optional AI explanation is missing | Accepted by Charlie, 30 December 2026 | [Register](TASKS.md#w04-dispatch-proposal--on-hold--30-december-2026) |
| D-017 | Strict judge repeatability: no repeated score moves by more than one point. Other calibration numbers stay proposed | Accepted by Charlie, 30 December 2026 | [Register](TASKS.md#w04-dispatch-proposal--on-hold--30-december-2026) |
| D-018 | Freshness policy revision 2 for stored data: 60 s for a quote on the replay clock, closing instant excluded, stored calendar only. Live values are design values | Accepted by Charlie for offline development on condition of an independent review, passed 30 December 2026 | [Register](TASKS.md#w04-dispatch-proposal--on-hold--30-december-2026) |
| D-019 | Upstox timeout 5 seconds and no client retries. The application owns retries | Accepted by Charlie, 30 December 2026 | [Register](TASKS.md#w04-dispatch-proposal--on-hold--30-december-2026) |
| D-020 | Cohere embed-v4.0 (1024) and rerank-v5.0-fast are a provisionally validated, disabled option. No RAG or vector database | Accepted by Charlie, 30 December 2026. One synthetic capability test only | [Register](TASKS.md#w04-dispatch-proposal--on-hold--30-december-2026) |

For each new engineering decision, the task author records ID, alternatives, chosen behaviour, reason, affected consumers, risk, review status and commit in the handoff. The coordinator adds a dated summary and evidence link here after review. Mark superseded decisions with their successor. Never treat a proposed entry as accepted.

**Q-001 agreement test** — 100 shares bought at ₹1,500 and sold at ₹1,455 yield gross P&L −₹4,500. The ₹1,480 stop implies ₹2,000 planned risk. The plan exceeded the ₹1,000 ceiling by ₹1,000. Realised loss exceeded the plan by ₹2,500. Keep these distinct and link E1, E2 and E3 to the right findings.

## Archived W01 decisions and prior dispatch

Earlier status and role instructions are historical. Preserve technical rulings and open issues until superseded.

## W02 dispatch on hold · 25 December 2026

[Planning records](TASKS.md#dispatch-log) pin all three future tasks to merged main 0c60ce1a538f184bdd03b663e65d67829a104cfa. No active W02 writer or reviewer, implementation branch, database work, probe run or provider activation. Wait for explicit user authorisation to start. Contract freeze is separate and remains undecided.

## Current authority · 25 December 2026

W01 merged at [0c60ce1a538f184bdd03b663e65d67829a104cfa](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/0c60ce1a538f184bdd03b663e65d67829a104cfa). The [register](TASKS.md#dispatch-log) records tree identity and independent evidence. Earlier W01 status entries below are historical. W02 planning only. Do not start implementation until explicitly instructed. Contract freeze remains a separate decision. No provider activation.

## W01 correction cycle 01 · 25 December 2026

[Current dispatch](TASKS.md#dispatch-log) supersedes previous status. W02 and merge blocked. Keep historical Q-001 apart from the fresh INR 100000 account. API §5 rejects contradictory explicit commands with 422. Ambiguous free text may clarify.

### Proposals pending approval

- C01-D1. (Accepted as D-013, 29 December 2026.) Prefer bounded read-only market bars and volume projections with source, basis and availability for F08 over browser provider access. A new public route requires approval.
- C01-D2. (Resolved by D-013, 29 December 2026. A bounded instrument route over the account's own dataset is approved. F04 keeps its own claim resolution.) Pass authorised instrument selections to F05. Keep market lookup limited to F04. Seek approval for any public lookup.
- C01-D3. Consider optional safe field paths and codes on 422 without echoed input or changes to generic errors.
- C01-D4. Evaluate pinned openapi-typescript with npm drift checks against future exported schemas. Preserve decimal strings. No installation here.
- C01-D5. Propose CC-01 for login and rule-editing views under future reservations, retaining backend validation.
- C01-D6. (Amended by D-005: the value is origin-only, without /api/v1.) Validate a single VITE_API_BASE_URL for HTTP and streams, loopback only locally, excluding credentials, query and fragment.

## Cycle 01 candidate handoff · 25 December 2026

[Current review register](TASKS.md#dispatch-log) supersedes historical status. P1-03 verified independently for the W01 shell only. Three Codex corrections await fresh CC-R verdicts. W02 and main merge remain blocked. No provider activation.

- **CX02-C01-D1** proposes workflow_results keyed by F01–F05 alongside existing findings. Completed reports must account for selected work. The compact API §5 F01 + F02 success projection remains readable. Typed F01 timelines require ordered fill details and separate hypothetical outcomes. Missing stop retains gross −4500.00, unavailable plan comparisons, unknown F02 excess and risk, unavailable compliance and coverage 0/1. Partial requires failed work plus useful surviving results.
- **CX02-C01-D2** adds existing_position and unresolved_position entry blocks and optional finding-event verdicts. Uncited notices are limited to non-factual outcomes. Bounded JSON arrays use minItems and maxItems. Strict consumers may reject new keys. CC-00 must acknowledge [the exact examples](https://github.com/AGENT-CHARLIE-001/QUANTORA-/tree/56a73a3a6c9ddc7d7e69cad61770c64eec81de78/contracts/examples) and the corresponding model revision before freeze. Generated client and OpenAPI checks remain pending.
- **P101-C01-D1** proposes digest-pinned HAProxy for local ingress only, leaving application and data networks internal. No connected mode is enabled. Future connected access needs separate explicit approval and configuration. CI mounts canonical examples read-only and keeps private services available through their checks. No change to dependency locks.
- **P104-C01-D1** adds paired valid-owner controls and labels-v1.1 corrections for five IDs. Keep these fixture assertions separate from observed security results.

## W01 CC-00 retest rulings

Supersedes earlier proposals where inconsistent. CX02-D1 and CX02-D2 are superseded by CX02-C01-D1 (revision requested) and CX02-C01-D2 (accepted by CC-00 at 56a73a3a6c9ddc7d7e69cad61770c64eec81de78). No freeze or new routes.

- R1. Missing stop alone yields completed with unknown risk and unavailable comparisons. A separate required failure with surviving results yields partial.
- R3. Incomplete explicit F05 commands return 422. Ambiguous free text may clarify. Never guess missing proposal fields.
- R5. With F05 selected, the outer instrument belongs to F05. Conflicting nested F05 IDs return 422. F04 retains its own symbol and listing resolution.
- R6. Require workflow_results on new completed and partial reports. Preserve the printed API §5 compact success as a separate read-compatible projection. New producers must emit typed results. Consumers must retest before freeze.
- R7. Use not_requested for an intentionally omitted hypothetical. Use unavailable with a reason for missing inputs. An unknown risk assessment has structured unavailable limit_excess, never a text amount.
- C01-D3. Permit optional fields containing safe path and code pairs for validation failures. Omit when absent. No echoed values, raw validation errors or extra data on foreign 404. P2-01 owns runtime redaction.
- C01-D4. Per CC-00 §10, both trial generators require a separate pinned TypeScript 5.9.3 package. CX-01 owns future tool isolation before P1-07. Keep app TypeScript 7.1.2 and verify generated types under strict mode. For openapi-typescript use --default-non-nullable=false. No tooling changes here.
- P101-C01-F1 is tracked in [TASKS.md](TASKS.md#dispatch-log) before P2-04. W02 and main merge remain blocked.

## W01 P1-02-C02 consumer handoff

[Latest review candidate](TASKS.md#dispatch-log) 32ab94ebf29d4ed5eefce40f59bb79b231ed1c6d awaits fresh CC-R-02 and renewed CC-02 acknowledgement. Earlier decision history below remains for traceability. W02 and main merge remain blocked.

- Revised CX02-C01-D1 requires workflow_results on completed and partial responses. Use CompactReport only to read the API §5 illustration. Missing stop preserves gross -4500.00 and 0/1 coverage. Unknown risk has a structured unavailable limit_excess with a reason. Intentional omission uses hypothetical_sale.state = not_requested. (Amended by W02-P12: F02 names each unassessed eligible trade in unassessed or fails the whole section. Free-text failed_work does not account for a trade.) A timed-out F02 may be a failed section alongside successful F01. Report proposal excess under workflow_results.F05.limit_excess separately from historical F02.
- Source.details can carry NSE OHLCV with instrument_id, interval and adjustment_basis. Source.at is close time and available_at controls eligibility. Use aligned series for benchmarks. Invalid stops require a violation and unknown risk and projected loss with null actual values.
- CX02-C01-D2 previously accepted. Optional workflow on finding events and C01-D3 allowlisted validation fields now need consumer checks. Omit fields on generic errors. See contracts/examples/validation-422.json. No change to public routes. Defer generation per the pinned TypeScript conditions below.

## W01 independent verdicts · 25 December 2026

[Current W01 register](TASKS.md#dispatch-log) supersedes earlier review states. All four component SHAs verified within scope. Only combined review is authorised. W02, contract freeze and merge to main remain blocked.

- CX02-C01-D1. For holding_seconds, after_win and after_loss mean winning and losing trades. This satisfies CC-02’s stated naming condition without changing the wire keys. For next_entry_inr the groups still refer to the preceding trade.
- CC-02 accepted CX02-C01-D2, C01-D3, typed bars, optional finding workflow, CompactReport and not_requested at 32ab94ebf29d4ed5eefce40f59bb79b231ed1c6d. CC-00 reported generation with TypeScript 5.9.3 and strict compilation with 7.1.2.
- W01-D4. [API §5](docs/API_CONTRACTS.md#5-investigations-and-follow-ups) applies the F02 timeframe within the shared selection. An excluded trade creates no assessment obligation. Failure to assess an eligible trade cannot be hidden. P102-C02-F2 tracks the implementation gap.
- W01-D5. Default hypothetical to enabled to preserve F01-A and the canonical request. Explicit false selects not_requested. Keep the compact illustration separate from the live fixture. Review these clarifications before freeze.

## W01 combined review · 25 December 2026

**Current status** supersedes prior W01 handoffs. CX-R-W01 independently verified [feature/p1-w01-combined at 0c60ce1a538f184bdd03b663e65d67829a104cfa](https://github.com/AGENT-CHARLIE-001/QUANTORA-/tree/0c60ce1a538f184bdd03b663e65d67829a104cfa) for Wave 01 only. Use that tree for the live examples and API documentation. [Results and open risks](TASKS.md#dispatch-log) include P101-C01-F1 and P102-C02-F1–F4. No main merge, W02, freeze, G1 or provider activation authorised.


## W01 coordination · 24 December 2026

Accepted documentation base 7f9f72dd2265a2eec072663882aaa27ecdceccab. CX-00 alone maintains both registers. CC-00 acknowledgement and dependency confirmation pending. Retain all reservations until explicit handover.

- API §§2–3 governs all 13 routes and opened_at / trade_id descending order. Feature §1 and LLD §2 list subsets and LLD describes execution-time sorting. Do not add routes beyond the API inventory.
- Security §5 and workflows §4 specify a fresh active window only on valid clarification. Preserve consumed call counters throughout. Confirm window semantics against the feature overall deadline before runtime work.
- Review unspecified evidence detail and workflow result fields with consumers before freezing examples. Missing stop leaves gross intact. Keep historical Q-001 separate from fresh paper cash.
- Python project lives in backend while evals lives at repository root. CI must resolve both paths. Runner, migrations, exported OpenAPI and typed client are later dependencies. No W01 claim of G1 or connected readiness.


### Candidate handoff

[W01 dispatch](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/78f3d1744fdf160492fc249b9225a098f35efa92) and [current review requests](TASKS.md#w01-review-requests--24-december-2026). P1-01, P1-02 and P1-04 are in review. P1-03 awaits CC-00 evidence. No accepted changes to D-001 through D-003. No combined gate has run.

- P1-01-D1–D3 propose digest-pinned images with mounted source, separate PostgreSQL roles and npm with shadcn-compatible primitives. The app profile depends on future migrations and entry points. Use a fresh Compose project. The author smoke volume persists without reusable test passwords.
- CX02-D1/D2 propose workflow-keyed typed inputs, optional source details, verdicts, clarification and exit-check shapes. These fill unspecified API v1 details. Consumer review is required before publishing generated types.
- P1-04-D1/D2 separate synthetic records from labels and isolate S15 connected evidence. The rubric explains the two F04 verdict spelling mappings. These cases have not been scored.
