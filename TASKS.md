# QUANTORA · Implementation register

**1 January 2027 · 12 of 35 tasks done · W04 merged into main · W05 dispatched · contract draft.6, not frozen**

## Dispatch log

### W05 dispatch · approved by Charlie · 1 January 2027

**State: ACTIVE from the moment CA-00 announces START.** CB-00 accepted the dispatch at 049dbf11b357fabf26ef317cb13f05bbf640b744. START follows the Session B check of main and of this commit. Charlie approved P2-04, P2-05 and P2-08 within the scope below. They run in parallel. CA-00 may build a combined review candidate from verified commits. **Merging Wave 05 into main and starting P2-07 need separate decisions.** Not authorised: live providers, model, MCP or Cohere calls, tracing, real trading, a contract freeze, dependency changes.

**Base of all three:** main 6ef6efde8fb33466009ef760e9495757995c9681, tree 3d88f28849478af77cc28f064b25ea5e164e11b6, pushed on 1 January 2027. The rules for every row, the handoff and the review rules of the W04 dispatch below apply unchanged, with the prefix W05-.

| Task | Writer | Reviewer | Branch | After | State |
|---|---|---|---|---|---|
| P2-04 | CB-02 | CA-R-04, fresh | feature/p2-04-paper-cb02 | Dispatch. Final candidate needs the verified first commit of P2-05 | Ready |
| P2-05 | CA-01 | CB-R, fresh | feature/p2-05-investigations-ca01 | Dispatch | Ready |
| P2-08 | CB-01 | CA-R-08, fresh | feature/p2-08-screens-cb01 | Dispatch | Ready |
| P2-W05-COMB | CA-00 | CB-R with no part in these tasks | feature/p2-w05-combined | All three verified | Waits |

```yaml
- task: "P2-04"
  write_paths: ["backend/app/modules/paper/","backend/app/modules/rules/service.py","backend/tests/paper/","backend/tests/integration/paper/"]
- task: "P2-05"
  write_paths: ["backend/app/modules/investigations/","backend/tests/investigations/","backend/tests/integration/investigations/"]
  first_commit_only: ["backend/app/core/http.py","backend/tests/access/","backend/tests/integration/access/"]
- task: "P2-08"
  write_paths: ["frontend/src/access/","frontend/src/rules/","frontend/src/paper/","frontend/tests/access/","frontend/tests/rules/","frontend/tests/paper/"]
- task: "P2-W05-COMB"
  write_paths: []
```

No path appears twice. Everything else is read-only, in particular contracts, backend/app/contracts/, backend/app/db/, migrations, frontend/src/api/, src/dashboard/, src/shell/, main.tsx and all package and lock files. Test files are named test_paper_… and test_investigations_…, because test folders have no \_\_init\_\_.py. A needed migration, contract change or package stops that part and goes to CA-00.

| Task | Compose project | Database | Redis prefix | API / UI port |
|---|---|---|---|---|
| P2-05 | quantora-w05-ca01 | quantora_w05_ca01 | w05:ca01: | 18021 / 15181 |
| P2-04 | quantora-w05-cb02 | quantora_w05_cb02 | w05:cb02: | 18022 / 15182 |
| P2-08 | None needed | None | None | UI 15184 |
| Reviewers, Session B | quantora-w05-cbr | quantora_w05_cbr | w05:cbr: | 18023 |
| Reviewers, Session A | quantora-w05-car | quantora_w05_car | w05:car: | 18024 / 15183 |
| P2-W05-COMB | quantora-w05-comb | quantora_w05_comb | w05:comb: | 18029 / 15189 |

At most two small stacks per session at once. Every handoff states the expected integration count.

**P2-04 · Paper trading and rule service.** W04D-F3, I-6, FRP-F14, P202-F8, P202-N1, P203-L5, P203-N3, P203-N5, P2-04 shares of GAP-M6 and GAP-M8, service tests of W02-COMB-F1, W02-COMB-F4 and P105-F1.
- *Accept:* GET /portfolio, GET /trades, POST /rules, POST /paper/previews, /paper/orders and /paper/advance as API_CONTRACTS sections 3 and 4 describe, as unmounted async handlers in paper/router.py on contract_router(). Cash and ledger are reconciled in one transaction. Cash goes 100000, 80000, 100500 in the documented example.
- *Order of work in a confirmation:* look up a stored receipt before any 409. A 503 or timeout never proves that nothing was saved.
- *Market data:* only a FRESH quote permits an order, at 60 s and refused at 61 s. The automatic close reads the latest quote at closes_at and checks itself that it belongs to that session and is at most 60 s old. A quote at exactly the closing instant stays usable. The last sale and closed_at carry the same instant.
- *Required tests:* S09, racing keys on one preview give one effect, rollback, expiry, intraday close and delivery carry, crossed sessions in order, strictly forward clock, stale revision 409, amounts beyond Money give 422 on a preview and the generic 500 with rollback on a mark (W03-D10), every ledger violation that the schema accepts.
- *Negative tests:* foreign account and dataset, missing scope, future quote, missing calendar date, unread position never sent as "none", RecordError caught and the entry refused, a stale rule version 409, a rule time equal to or before the clock or the newest stored version 422, the same rule command sent twice stores one version and gives 409, one key with different contents 409 IDEMPOTENCY_CONFLICT, insufficient funds, invalid quantity, market data that changed after the preview.
- *Rule versions, a CA-00 ruling on Session B's question:* expected_version is the newest stored version. effective_at is later than the clock and than the newest stored version. API_CONTRACTS section 3 says so.

**P2-05 · Seeded investigation service.** P201-S3-F1 and P201-D-F1 first, then DD-F1, DOC-F5, P203-L13 and L14 duties, P203-N3, W02-COMB-F3, P102-C05-F1, P105-C02-F1, service tests of W02-COMB-F1 and F4.
- *First commit, reviewed on its own:* start-up refuses a synchronous dependency, also a nested one and one with yield, except named ones that only read memory, such as _account. A test notices a login counter that expires too early. P2-04 merges this verified commit unedited.
- *Scope:* POST /investigations and GET /investigations/{id} as unmounted async handlers in investigations/router.py, for explicit F01 and F02, from stored rows and with the functions of P2-03. It has its own rule queries and does not depend on P2-04. No model, graph, MCP or provider. This is the seeded path that P3-07 removes.
- *Not in scope, and never silent:* F03, F04, F05 and a free-text question without workflows. Next to F01 or F02 they give a partial report that names them as failed work. Alone they give a failed job with a stored safe error. Never an empty or "no trades" answer. Clarify, cancel, events, leases, resume and the worker stay with P3-02 and P4-02, including the scope rules 2 to 4 below.
- *Lifecycle:* store the job and answer 202 with queued, then run it. Transitions are conditional and atomic. Report or error, status and finished_at go in one transaction (W03-D2). Terminal rows never change. No job stays queued or running for ever: after its deadline the next read turns it into a failed job with a safe error, also after a restart. The table refuses running without lease_owner and lease_until, and the state diagram allows no completion straight from queued. So P2-05 writes one minimal lease together with running, without renewal or takeover, which stay with P3-02. CA-01 proposes the smallest design, this lease included, to CA-00 and CB-00 before coding it.
- *Access:* portfolio:read is checked right after 422, before the quota and any object lookup, with the same 403. The investigation quota comes after validation and before a job is stored. Every query filters by account and dataset. Foreign and unknown IDs give the same 404.
- *Evidence:* every amount cites stored sources that exist in the report and were known at as_of. Send each plan with its details and its trade_id, and never cite the plan of another trade. Leave out a trade without a fill by as_of. An empty fills list means that they could not be read. decision_at of an F02 assessment is the entry time. F02 counts every eligible trade of its own selection exactly once, as assessed, unknown, no applicable rule or failed lookup, and never uses no_applicable_rule for a trade whose plan is named (W02-P12). Tests cover both. If F02 is the only section and every trade failed, the job is failed, as API_CONTRACTS says for "nothing survives" (answers P203-N4).
- *Required tests:* Q-001 gives −4500.00, 2000.00, 1000.00 and 2500.00 from the database to the response and matches the canonical example where fields are defined, missing stop keeps gross and gives coverage 0/1, seeded fills use executed_at, a later fill or plan changes nothing, two racing transitions, a canary in a database error that reaches no log or answer, only constraint and SQLSTATE logged.
- *Negative tests:* second account, second dataset, future as_of, missing scope, no account, a plan named for the wrong trade, near-identical trade IDs, an unnamed second plan, an F05 amount beyond Money gives 422, extreme calculated percentages and average_entry (P102-C05-F3).

**P2-08 · Login, rules and paper corrections.** W04D-F4, P206-F6, F11, F12.
- *Accept:* login and rule-editing screens, and a control that moves the replay clock through POST /paper/advance, in frontend/src/paper/. The token stays in memory only. Expiry or a 401 returns to login. The server validates every rule, and its field errors are shown at the field. The screens are not mounted: that is P2-07.
- *Replay clock:* an idempotency key and expected_revision, explicit confirmation, and the same care as an order when the answer is uncertain. Retry only by the user and with the same key.
- *Stored rules cannot be read in draft.6.* The screen says so plainly. It never guesses a version or takes it from a preview. expected_version is an empty, labelled number field that the user fills in, next to a sentence that stored rules cannot be shown yet. After a 201 the form may use the version from that answer, for the same account and in memory only. A 409 says that the number does not match and suggests no other. After an unclear answer the screen says that the version may have been saved and never sends again by itself. A read operation needs Charlie's decision and a contract revision.
- *Rules that do not block an order (W05-RULES-R1).* A note at both fields, earliest entry time and above SMA20, says that the rule counts in the strategy review only and does not stop a paper order. A test covers both notes.
- *Evidence:* desktop and mobile browser runs and screenshots with synthetic data, of these screens and of the existing dashboard, chart, trades, drawer and paper screens, from CB-01's harness in its own test folders. CB-00 puts a sanitized folder for Charlie outside the repository.
- *Required tests:* loading and 403 states, wrong password, 429 with the wait, 503, expiry during work, keyboard use, P206-F11 (a kept answer survives a screen that is open for two frames), P206-F12 (a shown receipt is final), rule conflict 409 and field errors 422.
- *Negative tests:* no token in a URL, storage, console, analytics or error, hostile text shown as text, repeated clicks on every write send one command, no new package, all existing tests of P2-06 kept, except two assertions that describe the fault P206-F11: the one after `third = open()` in "a result is shown once" and the last one in "an answer between drawing the screen and showing it is not lost". The hand-off shows the old and new text of both.

**Review assignments.** Each reviewer saves hashed expectations before opening a candidate. CA-R-04 and CA-R-08 are new agents of Session A that wrote no W05 code. CB-00 names its own.

**Moved due points, a CA-00 proposal for the dispatch review.** P102-C04R2-F2 and F3, P102-C04R3-F1 and F2 and P102-C02-F4 were due before P2-05. They change contract validators or contract text, which is outside the three approved tasks. All are Low. The producer rules under *Evidence* avoid each case in P2-05. New due point: the next contract revision, at latest before P3-01, owner CA-02. Only the validator part of W02-P12 moves with them. Its behaviour is tested in P2-05. P102-C05-F3 stays due before the freeze, with its P2-05 test.

**Decision needed from Charlie.** draft.6 has POST /rules but no operation that returns stored rules. A viewer needs a new read, for example GET /rules, and a contract draft.7. The same proposal covers W05-RULES-R1 and W05-RULES-R2. CA-02 may write it outside the repository. Nothing changes before Charlie decides.

### W04 dispatch proposal · ON HOLD · 30 December 2026

**DISPATCHED on 30 December 2026. The heading keeps its old text so that links stay valid.** Charlie gave two separate approvals: merge c27ad5b55a4b76499ef7e398b1bfe1114638b953, then start Wave 04 after independent verification of main. CA-00 fast-forwarded main from fe70c7f to c27ad5b55a4b76499ef7e398b1bfe1114638b953, tree 9d4c3d92ae2a42c6ccffd30c8200381475d32b87. [Main CI run 52783661568](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/52783661568) succeeded with 1,447 tests. CB-00 verified it in W04-MERGE-CB-verdict.md, and the dispatch took effect at 21:16 IST.

HOLD is lifted for P2-00-CI, P2-02-DOC, P2-01, P2-02, P2-03 and P2-06 only. **Base for all six: c27ad5b55a4b76499ef7e398b1bfe1114638b953.** CA-00 may build the combined review candidate from verified commits. Merging it into main needs a separate decision by Charlie. Still not authorised: W05, live providers, model inference, MCP, Cohere, tracing, real trading and a contract freeze. Charlie also permits CA-00 to add one new JWT_SIGNING_KEY to the owner's local .env when the approved local login needs it and no valid one exists. It is generated locally, never shown and never reused.

**Record of the proposal.** Task P2-00-DISPATCH, owner CA-00, reviewer a fresh CB-R, branch `docs/claude-w04-dispatch`, base fe70c7f89d560b2b41dd668925e9b1150e0e521a. It replaces `docs/claude-w04-prep` as the coordination branch and changes documents only. Paths: COMMON.md, TASKS.md, CLAUDE.md, AGENTS.md, docs/DEVELOPMENT_PLAN.md, docs/SUBAGENT_EXECUTION_PLAN.md, docs/EVALUATION_STRATEGY.md. CB-00 also released QUANTORA-PRD, QUANTORA-Feature-Specifications, HLD, PROVIDER_ARCHITECTURE, PROVIDER_VALIDATION and TOOL_PERMISSIONS for the sentences of W04P-COMB-F1 and Q-2 only.

**Preparation merge evidence.** Charlie approved the exact candidate. CA-00 fast-forwarded main from 11a630daf425059f0e0e05c556aec6dbdf6bfd47 to fe70c7f89d560b2b41dd668925e9b1150e0e521a, tree 7115b3098ba7f9c14252c264f4fa5af03f9f5099, with no squash, merge commit or edit. [Main CI run 52775086068](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/52775086068) succeeded on that commit: 727 non-database, 385 database, 7 generator and 328 frontend tests, none skipped. Its two warnings are expected: backend/tests/integration and evals/run.py do not exist yet. CB-00 verified main independently in W04P-MAIN-CB-verdict.md. All P2-00 tasks are done within their verified scope. The contract is 1.0.0-draft.6 with 15 operations and is **not frozen**.

**Repeated reviews.** Three first reviews had not saved their expectations before looking at the work. Fresh reviewers repeated them on fe70c7f, each with a hashed list of expectations written first.

| Repeat | Replaces the evidence of | Verdict | New findings |
|---|---|---|---|
| CB-RV-ENV | CB-R-ENV | Verified | RVE-F1 to F5, Low |
| CB-RV-DEPS | CB-R-DEPS | Verified | RVD-F1 and F2, Low |
| CB-RV-COMB | CB-R-PREP-COMB | Verified within scope | None. Its RVC-F1 is W04P-COMB-F1 |

#### Charlie's decisions · 30 December 2026

| ID | Decision | State |
|---|---|---|
| D-014 | Q-1. A valid clarification begins a new 60-second active execution window. Used model and tool budgets remain consumed. Clarification attempts are bounded, today at two cycles (API_CONTRACTS section 5) | Accepted. The documents already say this. P3-01 and P3-02 implement and test it |
| D-015 | Q-2. Connected evaluation remains synthetic-data-only. External market sources remain disabled in that mode | Accepted. Replaces the holding rule. The six documents that called it open are corrected here |
| D-016 | Q-3. When every selected deterministic workflow completes and only the optional AI explanation is unavailable, return completed with an explicit limitation | Accepted. Already the contract text. P3-01 and P3-02 test it |
| D-017 | Q-4. Strict judge repeatability: no repeated score may move by more than one point. The looser rule, which let 2 of 50 repeated scores move by two points, is rejected | Accepted. The other calibration numbers in EVALUATION_STRATEGY section 7 stay proposed until reviewed. Judge scores are informational until then |
| D-018 | Q-5. The independently reviewed freshness policy, revision 2, for offline development | Accepted. Charlie's condition was met on 30 December. Rules below. Live values are design values only |
| D-019 | Q-6. UPSTOX_TIMEOUT_SECONDS=5 and UPSTOX_MAX_RETRIES=0. Provider clients do not retry by themselves where the application owns retries | Accepted. |
| D-020 | Cohere is a provisionally validated, **disabled**, optional retrieval provider: embed-v4.0 with 1024 dimensions and rerank-v5.0-fast | Accepted. One synthetic capability test of three requests passed on 30 December. This shows no quality or production readiness. No RAG, vector database, activation, adapter or evaluation use is authorised. Trial keys may not be used for production or commercial purposes, and Cohere's terms restrict benchmarking, so settle that before any wider evaluation |

These close open questions Q-1 to Q-6, Q-5 for offline development only. D-011 and D-012 stay in force. Embeddings and reranking stay deferred.

#### Q-5 · Freshness policy for offline development

**How the condition was met.** CB-00 wrote the proposal. CA-R-FRESH, a fresh Session A reviewer, returned *changes required* on revision 1: no number was wrong, but five offline rules contradicted the contract or schema or left them open. CB-00 wrote revision 2 and the same reviewer passed it. No limit changed. Revision 2 has 118 cases, against 62 before. The evidence is in QUANTORA-worktrees:

| File | SHA-256 |
|---|---|
| READY-CB00-freshness-proposal-r2.md | 237fc169514c9e51aed782c158ba17dbd63524119d84ab310ab8b7409c1e5e93 |
| READY-freshness-cases-r2.py | 332236162996647bd9c86aed0a0bdc782e9f4009c3c926a8ca68273547497fe0 |
| READY-CA-R-FRESH-r2-verdict.md | a0b3530a07f1526c07a67e984c615a4f7672c9a78d76270e4f4a305f7edef228 |

**In force for stored data in offline development.** The reviewed policy uses the same rules for the synthetic data of connected_evaluation. They apply there only once that mode is separately authorised.

- **Clock.** Only the simulated clock counts. Select the rows whose observation and `available_at` are at or before it, then judge the newest. Nothing ahead of the clock is tolerated.
- **Quote.** FRESH up to and including 60 s. Older is STALE. Check in this order: UNAVAILABLE, FUTURE_DATA, MARKET_CLOSED, STALE, FRESH.
- **Trading hours.** They include the opening instant and exclude the closing instant, both from the stored session. A new entry or exit at 15:30:00 in the seed is refused.
- **Calendar.** Inside the stored range, a date without a session row is closed. Outside it, UNAVAILABLE. Never assume Monday to Friday.
- **Bars.** A stored bar is due at its close. A series is FRESH if its last due bar is present, at any hour, otherwise STALE. Never fill a gap.
- **Orders.** Entry without a FRESH price is incomplete, or a violation if another rule is already broken. Exit outside trading hours is a violation. Exit during trading with an old or missing price, or on a date outside the calendar, is incomplete. Confirmation answers a committed receipt, a changed request and a consumed preview first, then checks freshness again inside the transaction and returns 409 PREVIEW_STALE.
- **Automatic session close.** Uses the last quote of that session that was visible at the session close, at most 60 s old (FRP-F14).
- **Portfolio.** Shows the latest visible mark with its `mark_at`, however old, and null only when none is visible. Such a mark never permits an order.
- **Names.** The state names stay internal. No route, field or contract revision is needed for Wave 04.

**Recorded as design values only, for a live mode that does not exist and is not authorised:** last trade and full quote 15 s, message delay 5 s, disconnected after 20 s without a frame, whole-stream silence 30 s, one-minute bar due 90 s after its close, daily bar due at 20:00 IST, 2 s clock tolerance. Before any live use: measure them over a full session, verify the exchange times again, close FRP-F8, F12 and F15, and decide how a confirmation works when prices change every few seconds.

**Healthy or disconnected.** A healthy feed without a recent trade is NO_RECENT_TRADE only when a current full quote confirms the same last trade. Without that confirmation it is STALE. A dead connection is detected after 20 s.

#### Findings closed

A row is closed only for the part named. Runtime parts keep their owner and due point.

| Finding | Closed by | What stays open |
|---|---|---|
| I-5, GAP-L4, P105-C02-F3 | P2-00-ENV, 321cec77c1e0cf06e2a44401f60361c7a1a8d1b7 | Nothing |
| P105-C02-F1, document part | P2-00-ENV, same commit | Logging: P2-05 and P3-02 log only the constraint and SQLSTATE and test a canary |
| GAP-L1 | P2-00-API, aa8597f9a3afeda6b3dd93957c40d0fca60a0983, for LLD. P2-00-ARCH, 58f8c0e62de9c47cf3e5c53136060f4a2a59c9d5, for the feature specification | Nothing |
| GAP-L5 | P2-00-ARCH, same commit | Nothing |
| P102-C05-F4, W03-G5 | P2-00-API, same commit | Nothing |
| P102-C05-F1, text | P2-00-API, same commit | P2-01 and P2-05 test that a parsed datetime, never the string, reaches PostgreSQL |
| P102-C05-F2, model part | P2-00-API, same commit | Logging part, CA-01, P2-01 |
| P107-F3, P107-F5, W03-COMB-F1, returned ID check of P107-F1 | P2-00-CLIENT, 3b562b82ae561f997ae8dd8fd7e646972eab24f3 | Stream part of P107-F1, Medium, CB-01, P4-03 |
| P105-C02-F4 | P2-00-FIX, 097cc6b1c65e9e2aa6a698d82be4dfdb62c8e397 | Nothing |
| P200T-F1 | Retested on the combined candidate fe70c7f | Nothing |
| GAP-H2, contract part | P2-00-API, same commit | High stays open: service CA-02 in P2-02, route CA-00 in P2-07 |
| W04P-COMB-F1, RVC-F1 | This branch | Nothing |
| W04P-COMB-F2 | This table | Nothing |
| W04P-COMB-F3 and four further gaps | The reservations below | Nothing |
| COORD-F19 | P3-00-MIG has its own row and P3-01 lists it under After | Nothing |
| COORD-F20 | D-017 states both rules | Nothing |
| RVD-F1 | Low, owner CA-00, due and closed in this update. Correction: importing deepagents makes no connection and no DNS lookup. It does make one local bind to ::1, through urllib3, as main did before. A network guard blocks connections and DNS, not every bind | Nothing |
| RVD-F2 | Low, owner CA-00, due and closed in this update. P200D-F4 below is corrected | Nothing |

#### New and changed findings

| ID | Severity | Finding | Owner | Due |
|---|---|---|---|---|
| RVE-F1 | Low | Compose requires REDIS_PREFIX, but no document says how it combines with the `q:v1:` keys | CA-01 confirms, CA-02 writes it: the prefix goes in front of `q:v1:` | Text in P2-02-DOC, use in P2-01 |
| RVE-F2 | Low | The planned job columns and checkpoint setup do not name the grants they need. The app role updates investigations column by column and cannot create objects | CA-01 | P3-00-MIG. Its test updates the new columns as quantora_app |
| RVE-F3 | Low | No Redis key exists for the login limit, which counts by source because no principal is known yet | CA-01 confirms, CA-02 writes it | Text in P2-02-DOC, before the P2-01 login limit |
| RVE-F4 | Low | .env.example offers OPENROUTER_ALLOW_PAID_FALLBACK, although a paid fallback is never allowed | CA-01 | P3-01 refuses any value but false, and OPENROUTER_FREE_ONLY any value but true, at startup |
| RVE-F5 | Low | Four indexes are undescribed: ix_paper_orders_trade, ix_investigations_thread, ix_evidence_observation and uq_investigation_events_terminal, which refuses a second terminal event | CA-02 | P2-02-DOC |
| W04D-F1 | Low | No setting exists for the key that signs login tokens. Compose, .env.example and CI all need it, or P2-01 cannot sign in. Found by CA-00 | CA-01. CI part CA-03 | P2-00-CI and P2-01, name JWT_SIGNING_KEY |
| W04D-F3 | Low | POST /rules had no service owner. Reported by CB-R | CB-02 | P2-04, with account locking and database tests |
| W04D-F4 | Low | No task owned the login and rule-editing screens (C01-D5). Reported by CB-R | CB-01 | P2-08, new row, before P2-07 |
| W04D-F2 | Low | Two test files with one name in different folders stop pytest collection, for example a second test_market.py. Reproduced by CB-00 | CA-03 | P2-00-CI, with the naming rule below |
| P101-C01-F1 | Medium | Moved earlier, from before P2-04. CI runs database tests only in tests/db. A test elsewhere has no database, or could skip unseen | CA-03, was CA-01 | P2-00-CI |
| P107-T01-F3 | Low | Unchanged. Deleting frontend/src/api would only warn | CA-03 | P2-00-CI |
| P200F-F1, P200F-F2 | Low | The reseed check treats 5 and 5.0, or false and 0, as equal. A fixed seed password would pass the tests | CA-01, was CA-03, because P2-01 reserves both files | P2-01 |
| P200D-F4 | Low | Corrected. FastAPI 0.170.2 to 0.170.6 are newer than the pin. They fix annotation and alias cases, 0.170.4 for dependencies and 0.170.6 for streaming return types. None is described as a security fix. Repeat the advisory check. Propose a reviewed pin change only if our code uses those forms | CA-00 for the check. CA-02 for streaming | Before release. P4-02 |
| GAP-M6 | Medium | Split. Replay needs only the stored opening and closing time. Dated auction and special-session phases need new columns | Replay reading: CA-02, P2-02. Use: CB-02, P2-04. Columns: CA-01 | Phases before any live data, in a future authorised migration |
| GAP-M8 | Medium | The values are settled by D-018, but no document or code applies them yet | CA-02 | Text in P2-02-DOC, function and tests in P2-02, order checks in P2-04 by CB-02 |
| FRP-F1 to F7, F9 to F11, F13 | Medium and Low | Freshness wording and test gaps in revision 1 | CB-00 | Closed in revision 2, retested by CA-R-FRESH |
| FRP-F8 | Medium | One share that silently loses its subscription could look quiet. Revision 2 requires a confirming full quote | Future streaming task | Before live use |
| FRP-F12 | Low | The Preview model refuses a quote even slightly ahead of its clock, so the 2 s live tolerance needs a contract change | CA-02 | Before live use |
| FRP-F14 | Low | The automatic close did not say when its quote must be visible | CA-02 for the text, CB-02 for the test | P2-02-DOC, P2-04 |
| FRP-F15 | Low | No case has a confirming quote older than 15 s beside a streamed price | Future streaming task | Before live use |

**Coordination review.** CB-R-W04-COORD reviewed cfb56b6d89527155c03796481ab010fc585f1e24 in W04-DISPATCH-CB-R-COORD-verdict.md and requested changes. All eight findings are corrected in c27ad5b55a4b76499ef7e398b1bfe1114638b953, which the same reviewer passed in W04-DISPATCH-CB-R-COORD-r2-verdict.md. That review added DISP-R2-F1, Low, owner CA-00: one older line implied that the owner's local file matches the example. Corrected in this update.

| ID | Severity | Finding | Owner | State |
|---|---|---|---|---|
| DISP-F1 | Medium | P2-02 had no permitted way to create the rows its tests need | CA-00 | Text corrected. P2-00-CI builds the fixture |
| DISP-F2 | Low | AGENTS.md named the old coordination branch | CA-00 | Corrected |
| DISP-F3 | Low | Three older lines contradicted D-014 and the move of D-8 | CA-00 | Corrected |
| DISP-F4 | Low | RVD-F1 and F2 had no owner or due point | CA-00 | Corrected |
| DISP-F5 | Low | The TEMP part of P105-F6 cannot be done in a migration, and the text for the new revision had no owner | CA-00 | Text corrected. The work stays open as P105-F6, P2-01 |
| DISP-F6 | Low | Behind the Compose proxy the login limit could treat all users as one source | CA-00 | Text corrected. P2-01 checks it, with RVE-F3 |
| DISP-F7 | Low | D-018 read as in force beyond offline development | CA-00 | Corrected |
| DISP-F8 | Low | P2-02 waited for a P2-01 answer without saying so | CA-00 | Corrected |

**Open before W04 implementation:** 0 Critical, 6 High, 20 Medium and 67 Low, plus three accepted limits (GAP-H6, GAP-M4, GAP-M15 with D-6). Equal items count once. The start is the count in W04-PREP-CB-R-PREP-COMB-verdict.md: 6 High, 19 Medium, 57 Low.

- *High, none new:* GAP-H1 (future streaming task), GAP-H2 service and route (P2-02, P2-07), GAP-H4 (P3-01, P5-03), D-1 with GAP-H7 (P3-01), D-2 with GAP-H5 (P3-01, P3-02), D-3 (P5-01). All describe work that does not exist yet.
- *Medium:* FRP-F8 added. GAP-M8 stays, because nothing implements it yet.
- *Low:* COORD-F19 and F20 closed. Added: RVE-F1 to F5, W04D-F1 to F4, FRP-F12, F14 and F15.

#### Proposed tasks

Base for every row: main fe70c7f89d560b2b41dd668925e9b1150e0e521a. If Charlie merges this document branch first, which CB-00 and CA-00 recommend, the base becomes that exact merge result, which CA-00 names in the dispatch message. P2-02-DOC needs that later base, because both edit PROVIDER_ARCHITECTURE.md. Create a branch and worktree only after dispatch.

| Task | Owner | Reviewer | Branch | After | State |
|---|---|---|---|---|---|
| P2-00-CI | CA-03 | CB-R, fresh | feature/p2-00-ci-ca03 | Dispatch | VERIFIED |
| P2-02-DOC | CA-02 | CB-R, fresh, not the freshness author | docs/p2-02-contract-text-ca02 | Merge of this branch | VERIFIED |
| P2-01 | CA-01 | CB-R, fresh | feature/p2-01-access-ca01 | Dispatch. Review needs P2-00-CI and the W03-G2 text | VERIFIED |
| P2-02 | CA-02 | CB-R, fresh | feature/p2-02-market-ca02 | Freshness and W03-G2 text of P2-02-DOC committed. The no-account answer and the new revision may follow and do not hold it. Review needs P2-00-CI | VERIFIED |
| P2-03 | CA-03 | CB-R, fresh | feature/p2-03-analytics-ca03 | P2-00-CI submitted, same writer | VERIFIED |
| P2-06 | CB-01 | CA-R, fresh | feature/p2-06-dashboard-cb01 | Dispatch | VERIFIED |
| P2-W04-COMB | CA-00 | CB-R with no part in these tasks | feature/p2-w04-combined | All six verified | VERIFIED, merged on 1 January 2027 in main 6ef6efde8fb33466009ef760e9495757995c9681 |

```yaml
- task: "P2-00-CI"
  write_paths: [".github/workflows/offline.yml","tools/client-types/","backend/tests/integration/conftest.py","backend/tests/integration/test_integration_gate.py"]
- task: "P2-02-DOC"
  write_paths: ["docs/API_CONTRACTS.md","docs/PROVIDER_ARCHITECTURE.md","docs/DATABASE_SCHEMA.md","docs/LLD.md for the Redis key and the no-account answer only"]
- task: "P2-01"
  write_paths: ["backend/app/core/","backend/app/modules/access/","backend/app/db/","backend/alembic/","backend/tests/access/","backend/tests/db/","backend/tests/integration/access/","compose.yaml",".env.example"]
- task: "P2-02"
  write_paths: ["backend/app/modules/market/","backend/app/integrations/market/","backend/tests/market/","backend/tests/integration/market/","backend/tests/contracts/test_market.py"]
- task: "P2-03"
  write_paths: ["backend/app/modules/analytics/","backend/app/modules/rules/","backend/tests/analytics/"]
- task: "P2-06"
  write_paths: ["frontend/src/dashboard/","frontend/src/paper/","frontend/tests/dashboard/","frontend/tests/paper/"]
- task: "P2-W04-COMB"
  write_paths: []
```

No path appears twice. These lists replace the Paths column of the P2 table for W04. P2-07 reserves backend/tests/integration/ later. The access/ and market/ folders and the two P2-00-CI files are released before it starts.

**Rules for every row**

- **Read-only.** Everything not listed, in particular backend/app/contracts/, contracts/, frontend/src/api/, both frontend package files, backend/pyproject.toml and uv.lock. No new package. A needed contract change stops the task and goes to CA-00.
- **Packages.** Nobody creates backend/app/\_\_init\_\_.py, backend/app/modules/\_\_init\_\_.py or backend/app/integrations/\_\_init\_\_.py. Python and strict mypy work without them, and two tasks would otherwise add the same file.
- **Test names.** `test_<area>_<topic>.py`, unique across backend/tests, for example test_market_freshness.py.
- **Where tests run.** tests/access, tests/market and tests/analytics run without network or database. Database tests for the app role go to tests/integration/access/ or tests/integration/market/. Tests of the schema, migrations and grants go to tests/db, which belongs to P2-01. Other tests get extra rows only through the P2-00-CI fixture.
- **Independence.** A branch may use only code on its base, plus the verified P2-00-CI commit merged unedited. P2-02 takes the session, the clock value and all limits as arguments. create_engine() and session_factory() keep their signatures in P2-01, so neither waits for the other.
- **Isolation.** Own worktree and volumes, plus the names in the table below. Never the owner's .env. Never recreate an existing volume. The new seed refuses databases filled by the older one.
- **Reviewers.** CB-00 wrote the freshness proposal and CA-R-FRESH reviewed it, so neither reviews P2-02 or P2-02-DOC. CA-02 reviewed neither.
- **Checks before handoff.** Ruff, format, strict mypy, all Python, database, generator and frontend suites, the export check, and CI green on the exact commit. No test skipped or loosened.
- **Handoff.** The record in [review protocol](docs/REVIEW_PROTOCOL.md) section 3, as W04-<task>-handoff.md in QUANTORA-worktrees: base and candidate SHA, paths, finding IDs with the test that closes each, commands and exit codes, skipped checks, risks, rollback. Then stop editing.
- **Review.** The reviewer saves hashed expectations before opening the candidate and tests at least one positive and one negative case for each boundary.
- **Stop and report** when a path outside the list, a contract or schema change, a new package, a provider call, a credential, a Critical finding or a disagreement between two accepted documents appears. At most three writers per session at once.

| Task | Compose project | Database | Redis prefix | API / UI port |
|---|---|---|---|---|
| P2-00-CI | quantora-w04-ci | quantora_w04_ci | w04:ci: | 18020 / 15180 |
| P2-01 | quantora-w04-ca01 | quantora_w04_ca01 | w04:ca01: | 18021 / 15181 |
| P2-02 | quantora-w04-ca02 | quantora_w04_ca02 | w04:ca02: | 18022 / 15182 |
| P2-03 | None needed | None | None | None |
| P2-06 | None needed | None | None | UI 15186 |
| P2-W04-COMB | quantora-w04-comb2 | quantora_w04_comb2 | w04:comb2: | 18029 / 15189 |

**P2-00-CI · Database test home.** Findings P101-C01-F1, P107-T01-F3, W04D-F2 and the CI part of W04D-F1.
- *Accept:* after the db suite, which drops its own database, CI recreates the schema and seeds it as quantora_migrator, because quantora_app cannot insert observations. It then runs tests/integration as quantora_app. tests/integration/conftest.py also offers a separate quantora_migrator connection, used only to insert and remove tagged test rows in the disposable database. The code under test always connects as quantora_app. CI passes both passwords to this suite and hides them from its output. Strict mode fails on a skip, an expected failure or an empty selection. A live check proves the server, the role and the seeded dataset. CI generates JWT_SIGNING_KEY like the other passwords. A deleted frontend/src/api fails.
- *Negative tests:* a skipped test, an unreachable database, the wrong role, a duplicate test file name and a removed client folder each turn CI red. Show each once in a scratch copy, not in a pushed commit.
- *Integration:* P2-01 and P2-02 merge the verified commit unedited. It is the only holder of the workflow file.

**P2-02-DOC · Contract and policy text.** W03-G2 text, RVE-F1, RVE-F3, RVE-F5, Q-5 text (GAP-M8), FRP-F14. P102-C04R3-F1 is not included and stays with its own task.
- *First commit, W03-G2:* expose X-Request-ID and Retry-After. Allow Authorization, X-API-Key, Content-Type, Idempotency-Key and Last-Event-ID, for ALLOWED_ORIGIN only. State the preflight answer, that no wildcard is used, and that no cookie or credential mode is needed.
- *Then:* Redis prefix and login key, the four indexes, the new P2-01 revision once CA-01 names it, the freshness policy of D-018 in PROVIDER_ARCHITECTURE section 6, from revision 2 with the FRP-F14 wording and live values marked as design values, and the answer for a principal without an account once CA-01 proposes it and CB-00 agrees.
- *Accept:* no wire change, draft.6 stays, export check byte-identical, all links resolve. If any text needs a new field, code or route, stop.
- *Negative check:* a reader can find no second value for any limit in another document.

**P2-01 · Access.** I-2, I-3, P105-C01R2-F1 to F3, P105-F6, P200F-F1 and F2, W03-G2, D-7 with P200D-F1 and GAP-L6, D-8 with P200D-F2, D-10, P102-C05-F1 test, P102-C05-F2 logging, GAP-M7, RVE-F1, RVE-F3, W04D-F1.
- *First commit, before anything else:* the overdue database, Redis and Compose corrections. Connection 5 s, pool 5 s, lock 3 s, statement 10 s, never past the remaining request deadline, tested with a frozen server. Redis 256 MB with noeviction. Password handling P105-C01R2-F1 to F3. P105-F6 in two parts: default function rights through a new additive migration, never by editing 0001 or 0002, and the database TEMP right through the Compose role setup, because quantora_migrator does not own the database. Document a step for existing volumes, which that setup does not reach. A test signs in as quantora_app and is refused a temporary table. CB-R may review this commit first.
- *First action:* propose the answer for a principal without an account, before writing code, so that P2-02-DOC can record it.
- *Login source:* check which source address the backend sees behind the Compose proxy and record it before building the login limit. Never trust a forwarded address header from a client. One user must not be able to lock out all others.
- *Accept:* login, bearer token and API key, scopes, revocation, ownership and dataset checks, 64 KiB body limit, rate limits, X-Request-ID, no-store, CORS, /health. A local setup step creates the learner and reviewer credentials with the migration role, because the app role can only read them and the seed's passwords are random. One defined answer for a principal without an account, using only a status and code the contract already exports for every account route, for example 403. Anything else needs draft.7 and stops the task. One shared check refuses repeated query parameters with 422 duplicate. JWT_SIGNING_KEY is blank in .env.example, has no default anywhere, and a missing or short value stops the backend. Merge P2-00-CI before making it a required Compose variable, or CI breaks.
- *Required tests:* S01, S02, S03 for reads, S11, S14 for logs. Real handlers in a test app, HEAD on protected and limited routes, two accounts and two datasets, migration from empty and from 0002.
- *Negative tests:* expired, wrong audience, wrong algorithm and unsigned tokens, revoked key, both credentials at once, missing scope, foreign and unknown object with the same 404, sixth login in a minute, Redis full or down gives 503 and never lifts a limit, unknown origin, a canary in a refused body that must not appear in any log.
- *Integration:* exports the principal, clock, error mapping and query check for P2-02, P2-04, P2-05 and P2-07. The login and health routers stay in modules/access and are tested in a test-only app. main.py and routes/ belong to P2-07, which mounts them and repeats the CORS, size-limit and duplicate-parameter tests. The owner's local .env needs a JWT_SIGNING_KEY for local login. Only CA-00 may add it, as permitted above.

**P2-02 · Market data.** GAP-H2 service part, Q-5 with GAP-M8, GAP-M6 replay part, GAP-M7, P200A-S1, P200A-S2, P200D-F3 if Tenacity is used. Its share of D-8 and P200D-F2 moves to P2-01 and P2-07, because it has no handler.
- *Accept:* services for the two market reads exactly as API_CONTRACTS section 8, from stored rows only, built through the contract models. One freshness function with the stored-data rules of D-018 and an injected clock. Inactive read ports for Upstox and the NSE servers that are refused in every mode.
- *Required tests:* the seeded Q-001 candles, S07, S08, F04 and F05 inputs, all stored-data quote, bar and calendar cases of READY-freshness-cases-r2.py including two states at once, revisions by available_at, prefix with `%` and `_`, 100 and 101 instruments, India dates, two 1m bars with one close (P200A-S1). Correct the comment of P200A-S2.
- *Negative tests:* foreign dataset, future as_of, bar closed but not yet available, missing calendar date, two 1d bars on one date gives an error, over-long range, a source time in the future, a missing time, a network attempt from any port fails the test.
- *Integration:* gives P2-03 and P2-04 the bar, session and freshness types. P2-07 registers the routes and repeats the CORS and duplicate-parameter tests on the real app.

**P2-03 · Analytics and rules.** F01, F02, F03 and F05 calculations. No service and no storage. POST /rules goes to P2-04.
- *Accept:* pure functions on contract types with Decimal, an explicit time and no database, model or network. Q-001 gives gross -4500.00, planned risk 2000, 1000 above the ceiling and 2500 beyond the plan. Exact limits as in F02-A to D, F03-A and B and F05.
- *Required tests:* F01-A to D, partial fills, equality at each limit, 19 and 20 prior bars, four and five observations, rule versions by effective time, results that match the contract models. Expected values worked out by hand from the specification, not from the code.
- *Negative tests:* missing stop leaves gross intact, repeated fill ID, open trade, future bar, amount beyond Money, float input refused, no motive or causal wording.
- *Integration:* P2-04 and P2-05 import these functions. Until P2-02 is merged, use contract types only.

**P2-06 · Dashboard and paper screens.** F06, F08.
- *Accept:* simulation banner, clock, source, cash, holdings, gross P&L, filters, candles, volume and evidence drawer from the typed client only. Table equivalent for each chart. Explicit confirmation of the exact preview. Server amounts are shown, never recalculated. ECharts candle order is open, close, low, high.
- *Required tests:* loading, empty, unavailable, denied, stale preview, error with trace ID, keyboard use, chart values equal to the table, Q-001 entry, exit and stop markers, series null checked before bars, symbol_prefix omitted when empty, labels synthetic and simulated.
- *Negative tests:* 409 PREVIEW_STALE asks for a new preview and sends nothing by itself, a double click sends one key, an uncertain answer is retried with the same key only by the user, hostile text is shown as text, an unknown value is never zero, no provider address in the bundle.
- *Limits:* no new package, so a dialog uses the native element. No use of openEvents before P107-F1 is closed. The screens appear in the app only when P2-07 connects them through frontend/src/shell.
- *Integration:* P2-07 mounts the screens and repeats Q-001 and the CORS check in a real browser.

**P2-W04-COMB.** CA-00 merges only the exact verified commits: P2-00-CI, P2-02-DOC, P2-01, P2-02, P2-03, P2-06. Every gate and a fresh combined review follow. Charlie approved main on 1 January 2027.

### W04 implementation · results · 31 December 2026

All candidates start at main c27ad5b55a4b76499ef7e398b1bfe1114638b953. Every verdict comes from a reviewer of the other session who wrote none of the code. Verified means verified on the exact commit. **All of it is in main 6ef6efde8fb33466009ef760e9495757995c9681 since 1 January 2027.**

| Task | Verified commit | CI run | Verdict record |
|---|---|---|---|
| P2-00-CI | 857210cbb8c5751eec5bb5708f20bc5f732f3225 | 52914429761 | W04-P2-00-CI-CB-R-final-verdict.md |
| P2-02-DOC | 105f437989fa2013e9b82c00edd9ca96c0ccd55c | 52990815041 | W04-P2-02-DOC-CB-R-delta-verdict.md |
| P2-01 | 28604dca0b8c920437a48c6cb45768e11c6fffc9 | 52999121723 | W04-P2-01-CB-R-verdict.md and its delta |
| P2-02 | 83dca2d6fd3ba988f3a230fe60394905ec3bc5d9 | 52995128391 | W04-P2-02-CB-R-delta-verdict.md |
| P2-03 | 69ddfda2bee1519d6166826262ce6838c19f73dc | 52989567768 | W04-P2-03-CB-R-redesign-verdict.md |
| P2-06 | d96eed7183e5e50d6ae0205072eff55f2880bd4b | 52922859261 | W04-P2-06-CA-R-delta2-verdict.md |

**Combined review candidate:** feature/p2-w04-combined at 3ea9de02a404436246daf5bc8a510979ac17a9c4, tree c15a3301521757b10808f26bd98b716e263b4aa7. Six merge commits in the order of the table, no conflict, no edit, 89 files. Protected contract, client, lock and migration files 0001 and 0002 are unchanged. [CI run 53000394830](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/53000394830) succeeded with 2,239 tests: 1,208 offline, 426 database, 88 integration, 9 generator and 508 frontend. **VERIFIED:** CB-R-COMB, W04-COMBINED-CB-R-verdict.md, no Critical, High or Medium finding from the combination. Nothing is connected yet: without main.py the backend cannot start before P2-07. Merged into main on 1 January 2027.

**Serious findings, all closed on the commits above:** P203-C1 Critical (a sale after as_of could change a result). High: P201-S1-F1 (caller deadline ignored on a frozen server), CBRCI-F1 (a failing assert could print local passwords), P203-H1 to H4 and M4, P206-F1. The full history is in W04-01-dispatch.md in QUANTORA-worktrees.

#### Rulings by CA-00, agreed with CB-00

- **Account.** A principal without an account gets 403. Order of checks: 401, scope 403, account 403, 413, 422, 404, then 429 or 409. POST /investigations checks portfolio:read right after 422, before the quota and any object lookup, with the same 403 (DOC-F5, code CA-01 in P2-05). A failed database read gives 503 from the first step onward.
- **Login limit.** The backend sees only the proxy address, so attempts are counted per source and login name together. Accepted for the loopback demo only: one name can be blocked while attempts continue, and rotating names can briefly keep everyone out. Settle this before any network exposure.
- **Deadline.** 13 seconds per request, stream bodies exempt, because the client gives up at 15. A timeout or 503 never proves that nothing was saved. The stored receipt decides.
- **Age of data, a clarification of D-018 by CA-00, not Charlie's wording.** An investigation, F05 included, judges age at its as_of. Previews and confirmations use the current replay clock. An automatic close judges the quote at that session's close.
- **Known at as_of.** Every record is cut at as_of once, before any other check. The state field is ignored. A trade sold out but not recorded as closed is failed work, not silently left out.

#### Findings closed by W04

This table decides where an older row differs. Closed on the verified commits, in main since 1 January 2027. The first five rows hold 4 Medium and 18 Low.

| Closed | By | What stays open |
|---|---|---|
| I-2, I-3, P105-C01R2-F1 to F3, P105-F6, P102-C05-F2, D-10, P200F-F1 and F2, RVE-F1, RVE-F3, W04D-F1 | P2-01 | Older volumes need the 02-rights.sh step |
| W03-G2 | P2-02-DOC and P2-01 | P2-07 repeats the CORS tests on the real app |
| P101-C01-F1, P107-T01-F1 to F3, W04D-F2 | P2-00-CI | Nothing |
| P200A-S1, P200A-S2 | P2-02 | Nothing |
| RVE-F5 | P2-02-DOC | Nothing |
| GAP-H2, service part | P2-02 | **High stays open:** route, CA-00, P2-07 |
| GAP-M8, text and function | P2-02-DOC, P2-02 | **Medium stays open:** order checks, CB-02, P2-04 |
| GAP-M6, replay reading | P2-02 | **Medium stays open:** use, CB-02, P2-04. Columns, CA-01, before live data |
| GAP-M7, shares of P2-01 and P2-02 | P2-01, P2-02 | **Medium stays open:** future streaming task |
| GAP-M11, share of P2-01 | P2-01 | **Medium stays open:** future live task |
| FRP-F14, text | P2-02-DOC | **Low stays open:** test, CB-02, P2-04 |
| P200D-F1 with D-7 and GAP-L6 | P2-01 | **Low stays open:** streams, CA-02, P4-02 |
| P200D-F2 with D-8 | P2-01 | **Low stays open:** real routes, CA-00, P2-07 |

#### Open findings and duties from W04

| ID | Severity | What is left | Owner and target |
|---|---|---|---|
| CBRCI-F3 with F9 | Low | A dropped or misnamed test file leaves CI green. Until then each hand-off states its expected integration count | CA-03, before P2-07 |
| CBRCI-F4, rest | Low | The offline suite accepts an unexpected pass | CA-03, before P2-07 |
| CBRCI-F5 | Low | The seed check trusts the stored hash, local databases only | CA-01, before P2-07 |
| CBRCI-F7 | Accepted | The setup password stays in the environment of the test process | None |
| P201-S3-F1 | Low | Start-up accepts a synchronous dependency, which could write after the 503. Refuse it, except named ones that only read memory | CA-01, before P2-04 mounts a writing route |
| P201-D-F1 | Low | No test notices a login counter that expires too early. The code is right | CA-01, with P201-S3-F1 |
| P203-L5 | Low | F05 receives no quote time, so the caller refuses a stale price | CB-02, P2-04 |
| P203-N1 | Low | The published example shows one F02 rule, Q-001 has two | CA-02, next contract revision |
| P203-N2 | Low | F02 label fixtures 01 to 11 and 13 to 15 carry only some rule fields, F02-07 is labelled pass at risk 1100.00 | CA-03, own task before the P3 evaluation |
| P203-N3 | Low | "No active position" may be sent only when it was read. Callers catch RecordError | CB-02 P2-04, CA-01 P2-05 |
| P203-N4 | Low | If F02 is the only section and every trade failed, the report is neither partial nor completed. Answer: the job is failed, as API_CONTRACTS says | CA-01, test in P2-05 |
| P203-N5 | Low | The last sale and closed_at carry the same instant, also for an automatic close | CB-02, P2-04 or P3-04 |
| P206-F4 with W04-CANDLE-Q1 | Low | Should candles carry the opening time of the session | CA-02, next contract revision |
| P206-F6, F11, F12 | Low | No control for the replay clock; a kept answer can be used up by a screen open for two frames; no test that a receipt is final | CB-01, P2-08, approved by Charlie on 1 January 2027 with both paper folders |
| P206-F8, rest | Low | Two paper screens open at once are not kept apart. A client replaced inside an open screen keeps the old order, unless each client has its own React key | CA-00, P2-07, see the acceptance item below |
| W04D-F4 | Low | No login or rule-editing screen | CB-01, P2-08, approved by Charlie on 1 January 2027 |
| P200D-F3 | Low | P2-02 uses no Tenacity, so its target has passed. Text as before | Writer of the first task that uses Tenacity, at latest P3-01 |
| W04-NOACC-F1 | Low | Exported 403 text and optional Retry-After on the 503 of login | CA-02, next contract revision |
| W04-F03-G1, W04-F02-G1 | Low | F03: the service must supply open trades and all segments for the daily entry count and the overlap check. F02: when purchases fall on two India dates and a range ends between them, the contract judges the range by the first fill in one place and by decision_at in another | CB-02, P3-04. F02 may also be settled at the next contract revision |
| W04-F04-G1 | Low | How a second stored provider is read | CA-01, P4-01 |
| DD-F1 | Low | Text done: seeded fills use executed_at as available_at. Left: the Q-001 test | CA-01, P2-05 |
| W04D-F5 | Low | Mostly closed: the outdated sentences in API_CONTRACTS, DATABASE_SCHEMA, PROVIDER_ARCHITECTURE and LLD are corrected. Left: the comment in offline.yml:52 says that Compose does not read the key yet | CA-03, with CBRCI-F3, before P2-07 |
| W04D-F6 | Closed | The stack lists named SlowAPI. Charlie approved removing it on 1 January 2027. COMMON, PRD and LLD now say that limits are counted directly in Redis | – |
| W05-DEP-N1 | Low | backend/pyproject.toml and uv.lock still contain the unused package slowapi. Removing it changes the lock file | CA-01, after Charlie approves the dependency change, before P6-01 |
| W05-RULES-R1 | Medium | The rules earliest_entry_ist and require_above_sma20 are stored, but a compliant paper preview accepts exactly six other checks (ENTRY_RULES in contracts/paper.py), and F05 uses the same set. An order that breaks them still passes. They act only in the F02 review. P2-04 does not enforce them, and the P2-08 form says so at both fields | CA-02, proposal for draft.7, then Charlie |
| W05-RULES-R2 | Low | expected_version starts at 1, so an account without any rule version can never save its first one. The seeded account is not affected | CA-02, same proposal |
| W05-LOGIN-R1 | Accepted risk | All users share the proxy address, so repeated attempts can block one login name and a flood of changing names can briefly refuse everyone. Local use only | CA-01, before any access from outside this computer, rechecked at the latest in P5-01 |

**Acceptance items for later tasks**

- **P2-04, CB-02:** look up a stored receipt before any 409. An automatic close itself checks that the quote belongs to that session and is at most 60 seconds old, because the freshness function answers MARKET_CLOSED at the close (P202-F8). A quote at exactly the closing instant stays usable, with a test (P202-N1, Low). Every dependency that waits or writes is async.
- **P2-05, CA-01:** leave out a trade that has no fill by as_of. An empty list means that fills could not be read. Pass only copies known at as_of. portfolio:read is checked whenever F01, F02, F03 or F05 becomes selected, always before a portfolio read. By body: 403, no quota, no job. By clarification: 403, nothing stored. By free text: the workflow does not start and the outcome says so. The scopes in force at each read count, also on resume. CA-02 first checks whether draft.6 has a state for the free-text case.
- **P2-07, CA-00:** one paper screen, one React key per client, and the case of an idle second screen that overwrites the kept answer of a closed first one. An unknown instrument becomes 404 and a future as_of 422 with the field. Today both give a safe 500 (COMB-N1, an acceptance item, not counted as a finding).

**Merging and existing local databases.** Charlie approved the merge on 1 January 2027. main moves in one step to a merge of 3ea9de02a404436246daf5bc8a510979ac17a9c4 with the coordination candidate 1ee014e925056fa331b27137375217b52dead5af and one reviewed documentation commit, never to a commit in between. That final commit needs its own CI run and a fresh Session B verification first. After the merge `docker compose up` and `run` need JWT_SIGNING_KEY. `ps`, `exec` and `down` do not. A database volume made before the merge needs these steps once, in this order. CB-R-COMB tested them. Steps 1 to 5 leave all data rows unchanged. Step 6 replaces the stored password of demo-learner on purpose:

1. Set JWT_SIGNING_KEY in .env to 64 new hexadecimal characters. Only CA-00 or Charlie does this. Never show or reuse the value.
2. `docker compose up -d --wait postgres`
3. `docker compose exec -T postgres sh /docker-entrypoint-initdb.d/02-rights.sh`. **Skipping this step gives no message, and the application role keeps its old right.** Check, with the name from POSTGRES_DB, that the answer is `f`: `docker compose exec -T postgres psql -U postgres -d <database> -Atc "SELECT has_database_privilege('quantora_app', current_database(), 'TEMP')"`
4. `docker compose run --rm migrate`
5. `docker compose run --rm migrate python -m app.db.seed`
6. `docker compose run --rm migrate python -m app.modules.access.setup password demo-learner`. It shows the new password once.

Never delete a volume, neither for these steps nor when the seed refuses it: keep it, change nothing and ask Charlie (COMB-P2). A volume from before P2-00-FIX stops at step 5 with "seeded datasets row differs from this seed revision". It keeps its rows, but has 6 market observations instead of 1,552, so its charts have no candles. Rollback: `alembic downgrade 0002` first, then revert the six merges, newest first.

**Open after W04,** 71 Low counted by CB-R-COMB plus P201-D-F1 and P202-N1, and recounted independently in W04-REGISTER-CB-R-verdict.md: 0 Critical, 6 High (all older, for work that does not exist yet), 16 Medium (before 20), 73 Low (before 67, 18 closed, 24 new) and 3 accepted limits from before this wave (GAP-H6, GAP-M4, GAP-M15 with D-6). Two small limits accepted in this wave, CBRCI-F7 and P203-L6, are not counted. Where records grade one finding differently, the latest counts: P203-H4 and P203-M4 High, both closed, and P202-F6 Low. P203-N1 counts as open.

### W04 preparation · authorised by Charlie · 29 December 2026

Charlie accepted the external technical review and authorised, in this order: the fast-forward merge of the exact W03 candidate, the G1 ruling, this coordination baseline, the dependency change, documentation revisions, the dashboard contract prerequisites, and a combined preparation candidate. **Only the W03 candidate may enter main.** Everything below stayed on reviewed branches until Charlie approved the merge of fe70c7f on 30 December, recorded above. Not authorised: W04 product work, W05 or later, contract freeze, live providers, connected inference, Upstox streaming, broker operations, spending, force-push, removal of existing user resources, unrelated technology.

`docs/claude-w04-prep` replaces `docs/claude-w02-handoff` as the coordination branch. It starts at main 11a630d and merges c6dd8c0abd0360640ab15fcacbe6ce993ee10395 unedited, without conflict. The old branch stays as history.

**W03 merge evidence.** CB-00 confirmed the baseline independently (W03-CLOSE-02-cb00-confirmation.md) before the merge. CA-00 fast-forwarded main from 7b2cb68d83008ce3fe7e484d84f293a6429190a4 to 11a630daf425059f0e0e05c556aec6dbdf6bfd47, tree c8be083f5b0da212d5308ae833c4e12cd497f288. No merge commit, squash or edit. [Main CI run 52483782739](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/52483782739): succeeded on that commit with 650 non-database, 381 database, 7 generator and 287 frontend tests. Phase 1 tasks through W03 are done within their verified scopes.

**G1 ruling, Charlie, 29 December 2026. G1 closed. This supersedes the pending G1 record of 27 December below, which stays as evidence.**

> Phase 1 closes as foundation complete.
>
> The public API contract remains at version 1.0.0-draft.5 and is not frozen.
>
> Wave 04 preparation and subsequently authorized implementation may use an explicitly recorded draft contract revision.
>
> Any contract modification requires a new revision, regenerated artifacts, consumer regression testing and independent review.
>
> Standalone external provider feasibility has been established. Repository-level provider adapters remain unverified until their implementation and testing.

**What "regenerated artifacts" covers:** a new draft revision, updated examples, the exported OpenAPI file, the generated frontend types, consumer regression tests and an independent review of the exact commit.

This is an explicit exception to the PRD requirement for a frozen response contract before parallel work. The contract is **not** frozen. Earlier findings keep their owners and due points. Standalone feasibility means one-off checks outside the repository. It verifies no adapter, handler or agent.

**Bases.** Code branches start at main 11a630daf425059f0e0e05c556aec6dbdf6bfd47. Documentation branches start at the coordination commit that publishes this section, named in W04-PREP-01.

| Task | Owner | Reviewer | Branch | Depends on | State |
|---|---|---|---|---|---|
| P2-00-COORD | CA-00 | CB-R, fresh | docs/claude-w04-prep | W03 merge | done. Verified at 734b63b, merged at fe70c7f |
| P2-00-DEPS | CA-01 | CB-R, fresh | feature/p2-00-deps-ca01 | W03 merge | verified at 20124614c8a04017565be2737cbc59ddea69d0b2 and 99f90f8cf529dbbbe3892e2ca58e44b7621ed4a0 |
| P2-00-PROV | CB-02 | CA-R, fresh | docs/p2-00-providers-cb02 | — | verified at 9b838351bdc5c7f35c60ab2614ac78d09c0a4588 |
| P2-00-ARCH | CB-01 | CA-R, fresh | docs/p2-00-architecture-cb01 | P2-00-PROV terminology | verified at 58f8c0e62de9c47cf3e5c53136060f4a2a59c9d5 |
| P2-00-API | CA-02 | CB-R, fresh, design before code | feature/p2-00-contract-ca02 | — | verified at aa8597f9a3afeda6b3dd93957c40d0fca60a0983. Contract 1.0.0-draft.6, 15 operations, not frozen |
| P2-00-ENV | CA-01 | CB-R, fresh | docs/p2-00-schema-env-ca01 | P2-00-DEPS submitted, P2-00-PROV terminology | verified at 321cec77c1e0cf06e2a44401f60361c7a1a8d1b7 |
| P2-00-EVAL | CA-03 | CB-R, fresh | docs/p2-00-evaluation-ca03 | P2-00-PROV and P2-00-ARCH terminology | verified at 017ec1f62e44d1b3a62d5b90d606bc6a97516b27 |
| P2-00-FIX | CA-03 | CB-R, fresh | feature/p2-00-fixtures-ca03 | Approved P2-00-API design | verified at 097cc6b1c65e9e2aa6a698d82be4dfdb62c8e397 |
| P2-00-TYPES | CA-00, reassigned from CA-03 on 30 December, generator output only | CB-R, fresh | feature/p2-00-types-ca00 | P2-00-API at aa8597f. Regenerate if its review changes the export | verified at 019f48b5a40e5be08f8056d48c05600dd779e813 |
| P2-00-CLIENT | CB-01 | CA-R, fresh | feature/p2-00-client-cb01 | P2-00-TYPES | verified at 3b562b82ae561f997ae8dd8fd7e646972eab24f3 |
| P2-W04-PREP-COMB | CA-00 | CB-R with no earlier part in these tasks | feature/p2-w04-prep-combined | All of the above verified | done. fe70c7f89d560b2b41dd668925e9b1150e0e521a verified, merged to main on 30 December |

```yaml
- task: "P2-00-COORD"
  write_paths: ["COMMON.md","TASKS.md","CLAUDE.md","AGENTS.md","docs/DEVELOPMENT_PLAN.md","docs/SUBAGENT_EXECUTION_PLAN.md","docs/REVIEW_PROTOCOL.md"]
  acceptance: "G1 quoted exactly. D-009 to D-013 and every D, I and GAP finding has an owner and due point. No earlier finding lost. No path reserved twice."
- task: "P2-00-DEPS"
  write_paths: ["backend/pyproject.toml","backend/uv.lock"]
  acceptance: "Two commits: fastapi==0.170.1, then deepagents==0.7.58. OpenAPI byte-identical. 650, 381, 287 and 7 tests, none skipped. Clean image rebuild. CI green."
- task: "P2-00-PROV"
  write_paths: ["docs/PROVIDER_ARCHITECTURE.md","docs/PROVIDER_VALIDATION.md","docs/TOOL_PERMISSIONS.md","docs/SECURITY.md"]
  acceptance: "D-010 to D-012 applied. D-1 to D-4 written as testable requirements. Standalone feasibility kept apart from repository readiness. F01-F05, S15, 55 permission pairs unchanged."
- task: "P2-00-ARCH"
  write_paths: ["docs/QUANTORA-PRD.md","docs/HLD.md","docs/QUANTORA-Feature-Specifications.md","docs/AGENT_WORKFLOWS.md","docs/CONTEXT_ENGINEERING.md"]
  acceptance: "D-5, GAP-L1 and GAP-L5 fixed. F01-F11 acceptance cases and Q-001 amounts kept. Statuses match the contract."
- task: "P2-00-API"
  write_paths: ["docs/API_CONTRACTS.md","docs/LLD.md","backend/app/contracts/","backend/tests/contracts/","backend/scripts/export_openapi.py","contracts/openapi.json","contracts/examples/"]
  acceptance: "Design published and approved by Session B before any file outside docs/ changes. New draft revision, 15 operations, not frozen. P102-C05-F2 model part and GAP-L1 fixed. No handler."
- task: "P2-00-ENV"
  write_paths: ["docs/DATABASE_SCHEMA.md",".env.example"]
  acceptance: "I-5 and GAP-L4 fixed. Names match the provider documents. No secret value. Every activation flag false."
- task: "P2-00-EVAL"
  write_paths: ["docs/EVALUATION_STRATEGY.md","evals/rubric.md"]
  acceptance: "F10. 100 cases, 55 pairs and all thresholds unchanged. D-1 to D-4 and D-9 testable. Judge informational until calibrated."
- task: "P2-00-FIX"
  write_paths: ["backend/app/db/seed.py","backend/tests/db/test_seed.py","backend/tests/db/test_live.py for P105-C02-F4 only"]
  acceptance: "Additive synthetic rows only. Existing rows, Q-001 and the reseed check unchanged, except the two dataset content hashes, which must change with the content. No existing volume is reseeded or deleted. No migration. P105-C02-F4 fixed with the same assertions."
- task: "P2-00-TYPES"
  write_paths: ["frontend/src/api/generated/"]
  acceptance: "P1-07 drift check passes. Generator output only, no hand edit."
- task: "P2-00-CLIENT"
  write_paths: ["frontend/src/api/ except generated/","frontend/tests/api/"]
  acceptance: "F08, Q-001. Both operations typed and tested. P107-F3, P107-F5, W03-COMB-F1 and the returned investigation ID check fixed with tests. A candles answer whose instrument, interval or dates differ from the request is refused. No screen."
- task: "P2-W04-PREP-COMB"
  write_paths: []
  acceptance: "Merge verified commits only, no other edit. Every gate passes on the combined tree. Fresh combined review. Not merged to main."
```

The verdict files in the shared QUANTORA-worktrees folder hold the evidence. A verified branch is read-only. Verdicts given after this commit are recorded there and in the combined review.

**Owner's local configuration, 30 December.** After P2-00-ENV was verified, CA-00 changed seven OpenRouter model lines in the Git-ignored .env. Charlie had permitted this for CA-00 only and for this one task. It is not a standing permission, and no other session or agent may edit or read that file. Every other line is byte-identical and every activation flag is false. The Upstox limits there were discussed as Q-6, which Charlie settled on 30 December in D-019. This register does not verify that file. The documented cap for a data attempt is 5 seconds. Policy allows two transient read retries through the dispatcher, and 0 is only the template value for a client's own retries.

No path appears twice. compose.yaml, CI, migrations, probes and frontend manifests are unreserved and read-only. At most three writers per session at once, each in its own worktree.

**Expected red CI, stated in advance.** A contract change makes the drift step fail until the types are regenerated, and new operations make the client fail to compile until it lists them. So P2-00-TYPES builds on the P2-00-API commit and P2-00-CLIENT on the P2-00-TYPES commit. Only P2-00-CLIENT must be fully green. Reviewers of the first two confirm that nothing else fails.

**Decisions**

| ID | Decision | State |
|---|---|---|
| D-009 | G1 ruling and freeze exception, quoted above | Accepted by Charlie |
| D-010 | FastAPI 0.170.1. Deep Agents 0.7.58 is the ARGUS parent, on LangGraph. F01–F05 are deterministic compiled LangGraph subgraphs with typed inputs and outputs, attached through CompiledSubAgent where suitable, and make no model calls of their own at first. The parent receives bounded evidence and writes the explanation through the model gateway. Explicit workflow selections skip routing. No nested delegation | Accepted by Charlie |
| D-011 | Global budget per investigation: three model attempts, eight logical tool calls, 60 seconds execution. Each model call times out at 25 seconds or the remaining deadline, whichever is smaller. Every retry, fallback, repair and model-written summary takes a model reservation. Reservations are atomic and survive restart and resume. The model gateway and tool dispatcher own them | Accepted by Charlie |
| D-012 | Provider roles as set in docs/PROVIDER_ARCHITECTURE.md. All activation flags stay false. Mistral disabled. Deferred: embeddings, reranking, vector databases, pgvector, persistent agent memory, autonomous research, cloud deployment, real trading | Accepted by Charlie |
| D-013 | Two read-only dashboard operations: GET /api/v1/market/instruments and GET /api/v1/market/candles. Resolves C01-D1 (server-provided bars, never browser access to a provider) and C01-D2 (instrument selection through a bounded route over the account's own dataset. F04 keeps its own claim resolution) | Accepted by Charlie. Design approved at d1fb84f, contract verified at aa8597f. No handler or screen exists |

D-011 does not change the clarification rule in SECURITY section 5: waiting for the user is not execution, a valid clarification opens a new active window, and used calls are never given back. CB-01 states this once in AGENT_WORKFLOWS. His ruling says 60 seconds total, so this was open question Q-1. Charlie settled it in D-014.

**Mandatory acceptance criteria for ARGUS runtime tasks (P3-01, P3-02, P5-01). Recorded now, not implemented now.**

| ID | Severity | Source | Criterion | Owner |
|---|---|---|---|---|
| D-1 | High | Tested: a tool restriction profile that does not match the model name disappears silently, and a subagent wrote a virtual file | Set the tool allowlist on every agent directly. Compare the exact tool inventory at startup and refuse to start on any difference. Deny unknown tools and subagents | P3-01 |
| D-2 | High | Tested: a limit of 3 on parent and subagent allowed 12 model calls, summaries are not counted and a run limit resets on resume | Implement D-011 in the gateway and dispatcher, stored in PostgreSQL. Test parallel subagents, restart and resume | P3-01, P3-02 |
| D-3 | High | Tested: Langfuse masking does not cover exception text | Clean errors before they are raised. Canary test for inputs, outputs and exceptions before any export | P5-01 |
| D-4 | Medium | Tested: with no model given, a hosted Anthropic model is built | Explicit model injection only. Test that a missing model is refused | P3-01 |
| D-6 | Medium | Deep Agents is pre-1.0 | Exact pin. Review each upgrade against D-1 to D-4 | CA-00 |
| D-7 | Low | Tested: HEAD runs login checks and handlers and uses rate limit | Test HEAD on protected, limited and stream routes. GET has no side effects | P2-01 |
| D-8 | Low | Tested: strict single parameters now accept 1.0 and 1_000 | Bind query and path input through the contract models | P2-01, P2-07 |
| D-9 | Low | Default step limit is 9,999 | Set a low limit per run | P3-01 |
| D-10 | Low | Tested: header models refuse ordinary headers such as Host | Pass only the credential headers to the model | P2-01 |

Also excluded for ARGUS: general-purpose subagents, model-accessible filesystem tools, shell, automatic summarisation, persistent memory, unapproved skills, background subagents, uncontrolled retries and LangSmith tracing. Validate delegated arguments, enforce account and dataset ownership, treat tool and subagent output as untrusted, and make no unsupported causal or psychological claim. D-5, the design documents describing a different orchestrator, is fixed by P2-00-ARCH.

**Infrastructure findings from the 29 December validation.** On 11a630d with isolated PostgreSQL 16.16 and Redis 7.4.12: 381 database tests passed, migrations and seed repeat exactly, and Q-001 was reproduced from stored rows.

| ID | Severity | Finding | Requirement | Owner | Due |
|---|---|---|---|---|---|
| I-1 | Medium | The PC clock was 20.6 s fast and was corrected at 12:27 IST on 29 December. The Windows time service is stopped, so it can drift again | Check the offset before any test that depends on quote time, and record it. No agent changes Windows settings | CA-00 checks, Charlie decides | Before each live-data test |
| I-2 | Medium | Redis has no memory limit | 256 MB provisional with noeviction. A refused write must fail closed, never lift a rate limit | Compose change needs a reservation. P2-01 tests the refusal | P2-01 |
| I-3 | Medium | The database engine has no timeouts. A frozen server held a call for 9.3 s past a 6 s cap | Connection 5 s, pool 5 s, lock 3 s, statement 10 s, and never past the remaining request deadline. Test with a frozen server | P2-01, with a reservation for backend/app/db/engine.py | P2-01 acceptance |
| I-4 | Low | Redis has no password and is reachable only inside the private network | Keep it unpublished. Document authentication for any other deployment | CB-02 | P2-00-PROV |
| I-5 | Low | Closed 30 December. Two cache key schemes were proposed | One namespace with provider, mode, dataset and instrument. Expiry never proves freshness | CA-01 | P2-00-ENV |
| I-6 | Low | The app login can set cash without a matching ledger entry | Reconcile cash and ledger in the same transaction, with a test | P2-04 | P2-04 acceptance |
| I-7 | Low | protobuf is absent and websockets is only indirect | Declare them only in the authorised streaming task | Future streaming task | Then |
| I-8 | Low | 13 of Docker's large network ranges are in use | No global cleanup or pruning. Name each project and remove only your own | Everyone | Standing |

**Session B gap findings, 29 December.** From W04-PREP-CB00-gap-findings.md. An item handled by a preparation task stays open until that task is verified. A documented design does not close a runtime item.

| ID | Severity | Finding | State | Owner and due point |
|---|---|---|---|---|
| GAP-H1 | High | No live mode, route, network access or insert right exists for market data | Deferred. Blocks personal_live | CA-02 contract and CA-01 schema, in a future authorised streaming task |
| GAP-H2 | High | No candle or instrument route for P2-06 | Contract part closed. Service and route open | Contract: CA-02, P2-00-API. Service: CA-02, P2-02. Route: CA-00, P2-07 |
| GAP-H3 | High | The PRD required a frozen contract before parallel work | Resolved by D-009 | Charlie |
| GAP-H4 | High | No document permitted OpenRouter or Groq, and no task names a real provider client | Open. Blocks activation | Documents: CB-02, P2-00-PROV. Inactive OpenRouter, NVIDIA and Groq clients: CA-01, P3-01. Judge client: CA-03, P5-03, needs an added path |
| GAP-H5 | High | No framework limit covers the whole agent tree | Open, same as D-2 | P3-01, P3-02 |
| GAP-H6 | High | Three attempts cannot feed several model-driven subagents | Accepted limitation. D-010 uses model-free workflows. Free-text F04 has no spare attempt | P3-01 |
| GAP-H7 | High | Default Deep Agents tools break the tool rules | Open, same as D-1 | P3-01 |
| GAP-M1 | Medium | CLAUDE.md named stale roles | Fixed here | CA-00, P2-00-COORD |
| GAP-M2 | Medium | Findings due in W04 lay outside the W04 paths | Fixed here by the due-point changes below | CA-00, P2-00-COORD |
| GAP-M3 | Medium | The G1 record said no connected call was made | Resolved by D-009 | CA-00 |
| GAP-M4 | Medium | Free model quotas are too small for one full connected evaluation | Accepted limitation. Blocks a connected score | Rule: CA-03, P2-00-EVAL. Run: CA-00, P5-04 |
| GAP-M5 | Medium | The judge is uncalibrated and its independence unproven | Open. Blocks use of its scores | Rule: CA-03, P2-00-EVAL. Calibration: CA-03, P5-03, needs an added path |
| GAP-M6 | Medium | One fixed 15:30 close ignores the exchange closing auction | Open | Source: CA-02, P2-02. Use: CB-02, P2-04 |
| GAP-M7 | Medium | Elapsed time must use a monotonic clock, apart from the clock offset in I-1 | Open | CA-01, P2-01. CA-02, P2-02. Future streaming task |
| GAP-M8 | Medium | No numeric staleness limits exist | Open. Values need approval before use | CB-02 proposes, CA-02 applies, before P2-02 |
| GAP-M9 | Medium | Rules for WebSocket reconnect, order, backpressure and TLS are missing | Open. Blocks streaming | Text: CB-02, P2-00-PROV. Code: future streaming task |
| GAP-M10 | Medium | The probe gate expects UPSTOX_ACCESS_TOKEN, has one nse_mcp entry for two planned NSE servers and has no OpenRouter or Groq entry | Open. Blocks connected probes | CB-02, needs a reservation for backend/scripts/probes/ and backend/tests/probes/ before any connected probe |
| GAP-M11 | Medium | Private-use market data must not reach learner or reviewer accounts | Open. Blocks personal_live | Text: CB-02, P2-00-PROV. Enforcement: CA-01, P2-01 and the future live task |
| GAP-M12 | Medium | Built-in summarisation makes extra calls and saves history | Excluded by D-010. Enforcement open | P3-01 |
| GAP-M13 | Medium | Default saved agent state conflicts with checkpoint privacy | Open | CA-02, P3-02 |
| GAP-M14 | Medium | Built-in model profiles change behaviour per model, including added retries. Wider than D-1 | Open. Test the effective profile of each approved model | P3-01 |
| GAP-M15 | Medium | Deep Agents is pre-1.0 | Accepted limitation, D-6 | CA-00 |
| GAP-M16 | Medium | P3-01 reserves no dependency files | Pin: P2-00-DEPS. Any provider client package needs a further reservation | CA-01, before P3-01 |
| GAP-L1 | Low | Codex named as owner in LLD §7 and the feature specification | Closed, see the table above | CA-02, P2-00-API. CB-01, P2-00-ARCH |
| GAP-L2 | Low | D-004 absent from the COMMON.md decision table | Fixed here | CA-00, P2-00-COORD |
| GAP-L3 | Low | README is a placeholder | Deferred | CB-01, P6-01 |
| GAP-L4 | Low | W01 names in .env.example | Closed, see the table above | CA-01, P2-00-ENV |
| GAP-L5 | Low | F02 and F03 wording in AGENT_WORKFLOWS. This replaces "unreserved" in W03-D8 | Closed, see the table above | CB-01, P2-00-ARCH |
| GAP-L6 | Low | HEAD behaviour undocumented | Open | Text: CB-02, P2-00-PROV. Tests: CA-01, P2-01, D-7 |

**Due points changed on 29 December.** The rows below keep their text. This table decides where they differ. No due point moved later, with one exception. P105-C01R2-F1 to F3 and P105-F6 were due before P2-01 and are now due in its first commit, because P2-01 is the first task that may edit those files.

| Findings | Now due in | Reason |
|---|---|---|
| P105-C02-F4 | P2-00-FIX, CA-03 | It is the next change to backend/tests/db. test_live.py is now reserved there |
| P107-F3, P107-F5, W03-COMB-F1 and the returned investigation ID check of P107-F1 | P2-00-CLIENT, CB-01 | Same files. P2-06 does not reserve the client. The stream part of P107-F1 stays with P4-03 |
| P102-C05-F2, model part | P2-00-API, CA-02 | The contract models are reserved there. The logging part stays with CA-01 in P2-01 |
| P105-C01R2-F1 to F3, P105-F6, I-2, I-3 | P2-01, CA-01, as its first commit | The P2-01 row now lists the database, migration and Compose paths. They take effect only when Charlie dispatches P2-01 |

**New findings from the preparation reviews that stay open.** EVAL-F10 and F11 are closed at 017ec1f. P200D-F1 to F4 are P200-CBR-F1 to F4 in the dependency verdict.

| ID | Severity | Finding | Owner | Due |
|---|---|---|---|---|
| PROV-F13 | Closed (was Low) | TP-24 and the "Bounded return" bullet say output "reaches the parent". They must say that the typed output enters the results state and that the parent's messages get only an acknowledgement | CB-02 | Before P3-01 |
| ARCH-F9 | Low | "Saved before anything else runs" cannot be literal, because workflows run in parallel. Say "as soon as its check passes, and before any later step". TOOL_PERMISSIONS recovery item 8 has the same wording | CB-01, CB-02 | Before P3-01 |
| ARCH-F10 | Low | The state table, which is also the checkpoint allowlist, omits the pinned F05 account revision | CB-01 | Before P3-01 |
| ARCH-F11 | Low | CTX-12 says no question is ever stored, but F04 keeps the original claim text, which can be the whole question | CB-01 | Before P3-01 |
| ARCH-F12 | Low, corrected in two steps, closes with the review of the second | A proposal is checked against the selected workflows, but free text has none until the route step accepts it | CB-01 | Before P3-01 |
| PROV-F14 | Low | SECURITY line 47 still says orchestrator | CB-02 | Before P3-01 |
| P200D-F1 | Low | FastAPI 0.170.1 answers HEAD on every GET route by running its dependencies and handler. It answered 405 before. A HEAD must run the same access checks and change nothing. On a stream route the handler runs but the generator does not, so anything only the generator releases would leak. Extends D-7 | CA-01. CA-02 for streams | P2-01, P4-02 |
| P200D-F2 | Low | Single strict query parameters now accept more text forms. Current query models are unaffected. Extends D-8 | CA-01, CA-00 | P2-01, P2-07 |
| P200D-F3 | Low | google-genai holds Tenacity at 9.1.4, so 9.2 features are unavailable. Write against 9.1.4 and test Retry-After, jitter and cancellation | Writer of the first task that uses Tenacity | That task, at latest P2-02 |
| P200D-F4 | Low | Corrected above. Some locked releases were only hours or days old. Repeat the advisory check. FastAPI 0.170.2 to 0.170.4 fix streaming annotations, so propose a reviewed pin change if streaming code meets those bugs | CA-00 for the check. CA-02 for streaming | Before release. P4-02 |
| P200T-F1 | Low | Closed 30 December. The types drift check does not notice a changed contract example. The export check should. Tested on the combined candidate | CA-00 | P2-W04-PREP-COMB |
| P200A-S2 | Low | The comment at backend/tests/contracts/test_market.py:101 says a repeated parameter can never pass silently. By default it does | CA-02, with P200A-S1 | P2-02 |
| P200A-S1 | Low | No test covers two 1m bars with the same close, or a bar date taken in India time. The code is correct in both cases | CA-02 | P2-02 |
| P200C-N1 | Low | Accepted.stream_url could name a different investigation from investigation_id | CB-01, with P107-F1 | P4-03 |
| P200E-F4 | Low | The Groq SDK reads GROQ_BASE_URL itself and would add /openai/v1 twice. Nothing reads it today | CA-01 | Before Groq is activated |
| ENV-N1 | Low | NVIDIA, the NSE servers and Indian API have no enable flag, and NVIDIA has no timeout or retry name. Nothing reads them today | CA-01 with CB-02 | Before any of them is activated |

**Questions put to Charlie. Answered on 30 December in D-014 to D-019 above, Q-5 for offline development only.** The table keeps the original wording.

| ID | Question | Text in force until he rules | Needed before |
|---|---|---|---|
| Q-1 | When the user answers a clarification, does a new 60-second window start, or is 60 seconds the total for the whole investigation? | A new window starts. Used model attempts and tool calls are never given back. This is the looser answer | P3-01 |
| Q-2 | connected_evaluation is a test mode that sends made-up inputs to real, separately enabled providers. May it also read Upstox REST or another external market source? | Not permitted for any external market source | Any connected probe |
| Q-3 | All selected checks ran, but the written AI explanation is missing. Is the investigation completed with a stated limitation, or partial? | Completed with a limitation. The contract and the revised documents already apply it. Partial needs a workflow that failed or is incomplete | P3-01 |
| Q-4 | Are the judge calibration numbers in docs/EVALUATION_STRATEGY.md section 7 accepted, and is the strict or the looser repeat rule used? | Judge scores are informational only. The strict rule is proposed | Any judge result |
| Q-5 | Which age makes a price stale? CB-02 proposes values first (GAP-M8) | No value is assumed | P2-02 |
| Q-6 | Should the Upstox timeout and retry settings in the owner's local file be aligned with the example? | They stay as the owner set them. Nothing reads them | Upstox activation |

Charlie dispatched W04 on 30 December, see the top of this file.

### W02 dispatch · 26 December 2026 · historical

Charlie authorised P1-05, P1-06 and P1-08 in parallel. This replaces the [held dispatch](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/ee1f9b1574ce23b71583d443d9da591914a68493). W01 reservations are released. CA-00 succeeds CX-00 as sole register writer on `docs/claude-w02-handoff`. CB-00 reports acknowledgements and evidence to CA-00. Keep all earlier authors and decisions attributed. See [session instructions](CLAUDE.md) and [wave schedule](docs/SUBAGENT_EXECUTION_PLAN.md).

The three rows below reserve eight non-overlapping paths. Ready means assigned, with execution still awaiting the local worker's acknowledgement. The feature branches start at the W01 code SHA. Record the separate handoff SHA from this branch. Do not import coordination commits into feature branches. No new manifests, model edits, example edits, extra endpoints, W03 work, merge, contract freeze or connected calls.

CA-00 appends each transition here with task, owner, acknowledged base, coordination SHA, branch, state, candidate SHA, reviewer evidence and released paths. No starts reported at publication. Return evidence through Charlie if sessions have no direct channel.

```yaml
- task: "P1-05"
  owner: "CA-01"
  reviewer: "CB-R-05"
  base_sha: "0c60ce1a538f184bdd03b663e65d67829a104cfa"
  contract_ref: "API v1 and design documents at 0c60ce1a538f184bdd03b663e65d67829a104cfa, freeze pending"
  branch: "feature/p1-05-ca01"
  write_paths: ["backend/alembic.ini","backend/alembic/","backend/app/db/","backend/tests/db/"]
  shared_reservations: ["backend/alembic.ini","backend/alembic/"]
  depends_on: ["P1-01"]
  acceptance_ids: ["F06","F09"]
  integration_order: 1
  state: "verified"
- task: "P1-06"
  owner: "CA-02"
  reviewer: "CB-R-06"
  base_sha: "0c60ce1a538f184bdd03b663e65d67829a104cfa"
  contract_ref: "API v1 and design documents at 0c60ce1a538f184bdd03b663e65d67829a104cfa, freeze pending"
  branch: "feature/p1-06-ca02"
  write_paths: ["contracts/openapi.json","backend/scripts/export_openapi.py"]
  shared_reservations: ["contracts/openapi.json"]
  depends_on: ["P1-01","P1-02"]
  acceptance_ids: ["G1"]
  integration_order: 2
  state: "verified"
- task: "P1-08"
  owner: "CB-02"
  reviewer: "CA-R-08"
  base_sha: "0c60ce1a538f184bdd03b663e65d67829a104cfa"
  contract_ref: "API v1 and design documents at 0c60ce1a538f184bdd03b663e65d67829a104cfa, freeze pending"
  branch: "feature/p1-08-cb02"
  write_paths: ["backend/scripts/probes/","backend/tests/probes/"]
  shared_reservations: []
  depends_on: ["P1-01"]
  acceptance_ids: ["G1"]
  integration_order: 3
  state: "verified"
```

### W03 dispatch · authorised by Charlie · 26 December 2026

**Historical. Closed by the W03 merge of 29 December 2026.** Status words below describe that time. Open findings below still apply, with the due-point changes above.

After an external technical review by ChatGPT, approve with conditions, Charlie authorised the W02 merge, W02-P17 with migration 0002, the W02-COMB-F1 contract corrections, the P108-C01R2-F1 probe correction, P1-07, isolated type-generation tooling and a combined W03 review branch. Excluded: merging W03 to main, W04, contract freeze, new public routes, provider activation, brokerage credentials, paid services and product scope changes.

**W02 merge evidence.** CA-00 checked main, candidate, tree, ancestry, CI and the four current verdicts, then fast-forwarded main from 0c60ce1a538f184bdd03b663e65d67829a104cfa to 7b2cb68d83008ce3fe7e484d84f293a6429190a4, tree b85e840a76ea79610e3a2f722b4cd9075dd1a9e5. No merge commit or edit. Local and remote main equal the reviewed candidate. [Main CI run 51974987149](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51974987149) succeeded with 580 non-database, 320 database and 36 frontend tests. P1-05, P1-06, P1-08, P1-01-C02, P1-02-C03 and the three W02 corrections are done within their verified scopes. Open findings keep their owners and due points. **Phase 1 is not complete.**

**Baseline for every W03 branch:** 7b2cb68d83008ce3fe7e484d84f293a6429190a4. Coordination stays on docs/claude-w02-handoff.

| Task | Owner | Branch | State | Candidate | Review evidence | Paths |
|---|---|---|---|---|---|---|
| P1-05-C02 | CA-01 | feature/p1-05-c02-ca01 | verified | 3d0b3ea09ffe8554f528cd027026d82f36a80830 | CB-R-05-C02 verified, no Critical, High or Medium | Released |
| P1-02-C05 | CA-02 | feature/p1-02-c05-ca02 | verified | eb900a4ca2fd363f144f4a2849e54320d817c72b | CB-R-02-C05 verified, no Critical, High or Medium | Released |
| P1-07-T01 | CA-03 | feature/p1-07-t01-ca03 | verified | 72b6cb19a485ffff1a80103f2ae9103672466709 | CB-R-07-T01 verified, no Critical, High or Medium | Released |
| P1-08-C02 | CB-02 | feature/p1-08-c02-cb02 | verified | 46d65eda4bd84b3875c25b8ac639f44fe8736e2e | CA-R-08-C02 verified, no Critical, High or Medium | Released |
| P1-07 | CB-01 | feature/p1-07-cb01 | verified | c913e5393a59fee6927103e6f0dabe6a666f0f63 | CA-R-07 verified, no Critical or High, one Medium deferred | Released |
| P1-W03-COMB | CA-00 | feature/p1-w03-combined | verified | 11a630daf425059f0e0e05c556aec6dbdf6bfd47 | CB-R-W03-COMB verified, no new Critical, High or Medium | Held unchanged for external review |

```yaml
- task: "P1-05-C02"
  owner: "CA-01"
  reviewer: "CB-R-05-C02, fresh non-author"
  base_sha: "7b2cb68d83008ce3fe7e484d84f293a6429190a4"
  contract_ref: "1.0.0-draft.4 at base, export SHA-256 4099d0655d099f31c5e9a8ab8fd321670b92689b84fcb766d132f6dc98472e9c, freeze pending"
  branch: "feature/p1-05-c02-ca01"
  write_paths: ["backend/alembic/versions/","backend/app/db/","backend/tests/db/","docs/DATABASE_SCHEMA.md"]
  shared_reservations: ["backend/alembic/versions/","docs/DATABASE_SCHEMA.md"]
  depends_on: ["P1-05","P1-05-C01"]
  acceptance_ids: ["W02-P17","W02-COMB-F2","W02-COMB-F4","W02-COMB-F5 session date","W02-COMB-F6 DATABASE_SCHEMA","F09","G1"]
  integration_order: 1
  state: "verified"
- task: "P1-02-C05"
  owner: "CA-02"
  reviewer: "CB-R-02-C05, fresh non-author"
  base_sha: "7b2cb68d83008ce3fe7e484d84f293a6429190a4"
  contract_ref: "1.0.0-draft.4 at base, export SHA-256 4099d0655d099f31c5e9a8ab8fd321670b92689b84fcb766d132f6dc98472e9c, freeze pending"
  branch: "feature/p1-02-c05-ca02"
  write_paths: ["backend/app/contracts/","backend/tests/contracts/","backend/scripts/export_openapi.py","contracts/openapi.json","contracts/examples/","docs/API_CONTRACTS.md","docs/LLD.md"]
  shared_reservations: ["contracts/","docs/API_CONTRACTS.md","docs/LLD.md"]
  depends_on: ["P1-02-C04","P1-06"]
  acceptance_ids: ["W02-COMB-F1","W02-COMB-F3","W02-COMB-F5 frozen flag","W02-COMB-F6 API and LLD","Q-001","G1"]
  integration_order: 2
  state: "verified"
- task: "P1-07-T01"
  owner: "CA-03"
  reviewer: "CB-R-07-T01, fresh non-author"
  base_sha: "7b2cb68d83008ce3fe7e484d84f293a6429190a4"
  contract_ref: "1.0.0-draft.4 at base, export SHA-256 4099d0655d099f31c5e9a8ab8fd321670b92689b84fcb766d132f6dc98472e9c, freeze pending"
  branch: "feature/p1-07-t01-ca03"
  write_paths: ["tools/client-types/",".github/workflows/offline.yml"]
  shared_reservations: ["tools/client-types/package.json","tools/client-types/package-lock.json",".github/workflows/offline.yml"]
  depends_on: ["P1-06"]
  acceptance_ids: ["C01-D4","P106-F3 CI mount","G1"]
  integration_order: 3
  state: "verified"
- task: "P1-08-C02"
  owner: "CB-02"
  reviewer: "CA-R-08-C02, fresh non-author"
  base_sha: "7b2cb68d83008ce3fe7e484d84f293a6429190a4"
  contract_ref: "1.0.0-draft.4 at base, export SHA-256 4099d0655d099f31c5e9a8ab8fd321670b92689b84fcb766d132f6dc98472e9c, freeze pending"
  branch: "feature/p1-08-c02-cb02"
  write_paths: ["backend/scripts/probes/","backend/tests/probes/"]
  shared_reservations: []
  depends_on: ["P1-08-C01"]
  acceptance_ids: ["P108-C01R2-F1","P108-F2","W02-COMB-F7","G1"]
  integration_order: 4
  state: "verified"
- task: "P1-07"
  owner: "CB-01"
  reviewer: "CA-R-07, fresh non-author"
  base_sha: "7b2cb68d83008ce3fe7e484d84f293a6429190a4"
  contract_ref: "1.0.0-draft.4 at base, export SHA-256 4099d0655d099f31c5e9a8ab8fd321670b92689b84fcb766d132f6dc98472e9c, freeze pending"
  branch: "feature/p1-07-cb01"
  write_paths: ["frontend/src/api/","frontend/tests/api/"]
  shared_reservations: []
  depends_on: ["P1-03","P1-06","P1-02-C05","P1-07-T01"]
  acceptance_ids: ["Q-001","C01-D6","P106-F3","P106-F5","G1"]
  integration_order: 5
  state: "verified"
```

**Decisions for this wave**

- **W03-D1, stored error limits.** The contract sets no maximum length for Error. Code keeps the Id pattern with at most 64 characters, and message keeps the nonblank Text rule with at most 500, counted in Unicode code points. CA-01 enforces them in 0002 and CA-02 in the contract. Stored keys are exactly code, message and retryable. trace_id stays in its own column.
- **W03-D2, atomic failure.** Error and status failed are written in one UPDATE, because terminal rows reject later updates. P2-05 and P3-02 must follow this.
- **W03-D3, existing failed rows.** Migration 0002 invents no reason. It stops with a clear message if any failed investigation exists. No service has written one yet.
- **W03-D4, generator.** tools/client-types holds openapi-typescript 7.13.0 and TypeScript 5.9.3 with its own lockfile and --default-non-nullable=false. The app keeps TypeScript 7.1.2 and its manifests.
  - Generate: npm --prefix tools/client-types run generate. Check drift: npm --prefix tools/client-types run check.
  - Input: contracts/openapi.json. Output: frontend/src/api/generated/schema.ts, and schemas.json holding only the component schemas, byte for byte deterministic. CB-01 owns and commits both outputs. CA-03 never writes them.
  - CI fails on drift or a missing output once frontend/src/api exists, and mounts contracts/openapi.json read-only in the frontend step. Before that it prints a pending warning.
- **W03-D5, client validation.** CB-01 may write a small validator over schemas.json with no new dependency. It must fail on a schema keyword it does not know. Cross-field rules stay with the backend. contracts/openapi.json remains the only authority.
- **W03-D6, sequence.** CB-01 starts on the merged contract. Before submitting, they merge the verified P1-02-C05 and P1-07-T01 commits unedited into their branch and regenerate.
- **W03-D7, probe scope.** P1-08-C02 covers P108-C01R2-F1 and W02-COMB-F7 only, as authorised. P108-C01R2-F2 to F4 stay due before a connected runner exists.
- **W03-D8, shared documents.** CA-01 owns DATABASE_SCHEMA.md. CA-02 owns API_CONTRACTS.md and LLD.md. The AGENT_WORKFLOWS sentences on F02 coverage and F03 session open stay unreserved, due before freeze.

**Session B acknowledgement.** CB-00 confirmed the base and the dispatch at 53089998506b0da06d7b77a160566fabedc2fb98 and accepted W03-D1 to D8. CB-01 and CB-02 are active.

**P1-07-T01 evidence, CA-00 reproduction, not a review verdict.** 72b6cb19a485ffff1a80103f2ae9103672466709 adds five files under tools/client-types and edits offline.yml. The lockfile holds 33 registry packages with integrity hashes and no install scripts. On the base contract, schema.ts is SHA-256 7b47fec05051eda57fbd920eeee6f16ba1371ecff164430a9b520479d62e6496 and schemas.json b5689d45c0abac35e3f0ad1aaab840ea6fa4bba22e5a8619d70666bf69a3b0f3, equal to the author's. With networking disabled, the CI types step exited 0 with matching files and in the pending state, and 1 for either file changed, both missing or a changed contract. The frontend step still built with 36 tests.

**P1-07-T01 verdict.** CB-R-07-T01 verified 72b6cb1 and found no difference between types and contract in 382 checks. [CI run 51976428664](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51976428664) succeeded.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P107-T01-F1 | Low | No test runs the command-line entry. Without its exit code line, all tests pass and drift is never reported as a failure | A later edit could silence the drift check | CA-03. The combined W03 review must show the real step failing on altered files | Before freeze |
| P107-T01-F2 | Low | An extra file in generated/ is not reported | A stale file could stay in use | CA-03 | Before freeze |
| P107-T01-F3 | Low | Once P1-07 is integrated, deleting frontend/src/api turns the check back into a warning | A removed client would not fail CI | CA-03 | After P1-07 integration, before freeze |

**P1-05-C02 evidence, CA-00 reproduction, not a review verdict.** 3d0b3ea09ffe8554f528cd027026d82f36a80830 is one commit on the base in seven reserved files. On a clean export the CI database step passed with 381 tests and none skipped, and the no-network Python step with 580. [CI run 51986979696](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51986979696) succeeded. The author reports 23 of 23 mutations caught and one earlier timeout of an existing failed-login test on a busy machine.

**P1-05-C02 verdict.** CB-R-05-C02 verified 3d0b3ea09ffe8554f528cd027026d82f36a80830. W02-COMB-F2 is closed, and contract and database limits agree on every code point tested. F4 below comes from the reviewer's addendum.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P105-C02-F1 | Low | When the check refuses an error, the driver exception and the PostgreSQL log repeat about its first 64 bytes | Unsafe text could reach a log on a refused write | CA-01 for the document. P2-05 and P3-02 log only the constraint and SQLSTATE and test a canary | P2-05 |
| P105-C02-F2 | Low | No test fails if PUBLIC receives a column grant. The migration grants correctly | A later grant error could pass | CA-01 | Before freeze |
| P105-C02-F3 | Low | Closed 30 December. DATABASE_SCHEMA omits P2-01 from the cross-dataset tests and says too broadly that code has no control characters | P2-01 could miss a test | CA-01 | Before P2-01 |
| P105-C02-F4 | Low | Closed 30 December. The failed-login test allows 60 seconds per case, which one slow CPU exceeds. Raise it to 180 seconds with the same assertions, no skip or retry. From P1-05-C01 | False failures only, never a false pass | CA-01 | Next change to backend/tests/db |

**P1-W03-COMB assembled.** 11a630daf425059f0e0e05c556aec6dbdf6bfd47, tree c8be083f5b0da212d5308ae833c4e12cd497f288, base main 7b2cb68d83008ce3fe7e484d84f293a6429190a4. Five unedited merges in order: P1-05-C02, P1-02-C05, P1-07-T01, P1-08-C02, P1-07. No conflict and no other edit. Session B predicted the same tree. [CI run 51993440723](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51993440723) succeeded with 650 non-database, 381 database, 7 generator and 287 frontend tests. It is not authorised for main.

**P1-W03-COMB verdict.** CB-R-W03-COMB, with no W03 authorship or earlier review, verified 11a630daf425059f0e0e05c556aec6dbdf6bfd47. This authorises no merge. P107-F1 stays the only open Medium from W03, and nothing outside frontend/src/api imports the client. P107-T01-F3 now applies, because the client is in the tree. CA-03 fixes it in the next CI change, before freeze.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| W03-COMB-F1 | Low | Closed 30 December. The client accepts a lone surrogate in a JSON body or response | The user gets a server 422 instead of an immediate refusal. Nothing is stored | CB-01, with P107-F3 | P2-06 |
| W03-COMB-F2 | Low | The register had no G1 entry naming the unverified probes | A reader could assume provider feasibility | CA-00 | Resolved by the G1 record below |

**G1 record, 27 December 2026. Pending, not declared passed.**

| Item | State | Evidence |
|---|---|---|
| Exact contract revision | Met | 1.0.0-draft.5, SHA-256 7c6695c6fb897c58b3539948f874381fad5f93bc54d3a53a857ffa76fc793514, 13 operations, not frozen |
| Seed | Met | Repeatable in two fresh databases, Q-001 exact |
| Client parses positive and error examples | Met | All example responses, four error examples and ten backend-built envelopes |
| Client refuses incompatible data | Met, with known differences | 21,928 payloads compared with the backend. Differences are server-only rules, P107-F4 and W03-COMB-F1 |
| Model and provider feasibility | Partly met | Offline probe controls only |
| Unverified probes | Recorded here | nvidia, upstox and nse_mcp. No connected call has been made to any of them |

Unmet before Phase 1 can be called complete:

1. Charlie's authorisation to merge 11a630daf425059f0e0e05c556aec6dbdf6bfd47, the merge, and the resulting main SHA recorded here.
2. Charlie's ruling on whether Phase 1, titled "Foundation and contract freeze", may close with the contract still a draft. The G1 text does not require the freeze.

G1 covers contract parsing only. Real HTTP behaviour, sign-in, CORS, streams, a real browser, integration tests, the evaluation runner and provider quality are unverified.

**P1-W03-COMB evidence, CA-00 checks, not a review verdict.** On clean exports of 11a630d:

- Python step 650 tests, database step 381 with none skipped, frontend step 287 with the build, generator step passed. Export current with two hash seeds, uv lock check passed.
- The drift step exits 1 for an altered schema.ts, a missing schemas.json and a stale contract, and names the file.
- Two fresh databases: head 0002, no model drift, two upgrades and two seeds each, identical data and schema, seeded downgrade refused.
- Q-001 calculated from the stored rows equals the amounts the client reads. A failed job stored by PostgreSQL is read unchanged by the client, and a 501 character message is refused.
- The first database run did not start because Docker had no free network range. CA-00 removed the containers and networks of its own finished projects, kept the volumes and reran the step. Two CA-00 scripts were corrected and rerun. The candidate did not change.

**P1-07 evidence, CA-00 reproduction, not a review verdict.** c913e5393a59fee6927103e6f0dabe6a666f0f63 contains the verified P1-02-C05 and P1-07-T01 commits. Beyond their clean merge, only frontend/src/api and frontend/tests/api differ. The CI frontend step passed with 287 tests and a production build. The CI drift step exits 0 as submitted and 1 with an altered schema.ts, which exercises P107-T01-F1 once.

**P1-07 verdict.** CA-R-07 verified c913e5393a59fee6927103e6f0dabe6a666f0f63. [CI run 51988395481](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51988395481) succeeded, including the drift step with generated files present. The client parts of P106-F3 and P106-F5 are closed. Real handlers, CORS and a real browser are not verified.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P107-F1 | Medium | openEvents passes on duplicate, reordered, foreign and post-terminal events. A stream that ends without terminal raises no error, and nothing reconnects. getInvestigation does not compare the returned ID | A screen could show an unfinished investigation as finished | CB-01 | P4-03, before any screen reads the stream. The returned ID check is due with the first screen that calls it |
| P107-F2 | Low | return() before or during a read leaves the stream open. Aborting closes it | Leaked streams could use up the stream limit | CB-01 | P4-03 |
| P107-F3 | Low | Closed 30 December. A lone surrogate or a non-finite limit in a query is not refused | An altered filter reaches the server, which validates it | CB-01 | P2-06 |
| P107-F4 | Low | Id and Text treat U+FEFF and U+0085 differently in Python and JavaScript | The client could refuse a whole response | CA-02 | Before freeze |
| P107-F5 | Low | Closed 30 December. No test covers a body cut inside a character. The code handles it | A later edit could break it unnoticed | CB-01 | Next change to these paths, at latest P4-03 |

- **W03-D12.** P107-F1 is deferred because P4-03 already owns the stream and duplicate events, and nothing imports the client. No screen may use openEvents before F1 is retested.

**P1-08-C02 submitted.** 46d65eda4bd84b3875c25b8ac639f44fe8736e2e, four files. [CI run 51986976898](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51986976898) succeeded.

**P1-08-C02 verdict.** CA-R-08-C02 verified 46d65ed. P108-C01R2-F1 and W02-COMB-F7 are closed: the leak timings fail on the base and are clean on the candidate, and racing threads never ran two probes at once. The remaining limits are acceptable while no connected runner exists.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P108-C02-F1 | Low | The docstring list of remaining leak routes omits asyncio error logging, `__del__` errors, background tasks and crash hooks. All need local server code | An operator could trust the output too far | CB-02 | Before any connected runner or untrusted local server |
| P108-C02-F2 | Low | A probe that never ends holds the slot, so later MCP probes return PROBE_BUSY. Fails safe, not documented | Confusing results until restart | CB-02 | Before any connected runner |
| P108-C02-F3 | Low | Three correct behaviours have no test | A later edit could break them unnoticed | CB-02 | Next change to the probes |

- **W03-D11.** An in-process server can still print, use its own loggers or leave a thread running after a probe. Accepted for now, subject to the review, because probes run by hand on synthetic input. CB-02 settles process isolation before any connected runner, together with P108-C01R2-F2 to F4.

**P1-02-C05 verdict.** CB-R-02-C05 verified eb900a4ca2fd363f144f4a2849e54320d817c72b. The reviewer confirmed the 422 and 500 outcomes in W03-D10 and suggests retryable false on that 500, which P2-04 must consider.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P102-C05-F1 | Low | Offsets beyond 15:59 validate, but PostgreSQL refuses them as text. A bound datetime works | A 500 instead of 422 if a service passes the string | CA-02 for the text. P2-01 and P2-05 test it | Before freeze |
| P102-C05-F2 | Low | The text of a validation exception shows the refused value for ClarifyCommand, PreviewCommand and Investigation, and unknown keys for any model. The public Error is safe | User text reaches a log if a service logs the exception | CA-02 for the models. CA-01 for logging | P2-01 |
| P102-C05-F3 | Low | Range and rounding of calculated percentages and average_entry are not stated | Extreme values have no defined outcome | CA-02. P2-05 tests it | Before freeze |
| P102-C05-F4 | Low | Closed 30 December. API_CONTRACTS section 1 overstates two rules: database owner checks, and 422 for every NUL | A reader expects the wrong status or control | CA-02 | Before freeze |

**P1-02-C05 evidence, CA-00 reproduction, not a review verdict.** eb900a4ca2fd363f144f4a2849e54320d817c72b is three commits on the base in ten reserved files. Export 1.0.0-draft.5, 13 operations, unfrozen, SHA-256 7c6695c6fb897c58b3539948f874381fad5f93bc54d3a53a857ffa76fc793514 with two hash seeds. At 35420e0 the no-network Python step exited 0 with 633 tests. The last commit changes API_CONTRACTS only. The generator produces the same TypeScript types as before apart from comments. W03-G1 is fixed.

- **W03-D10.** A preview whose amounts exceed Money returns 422 VALIDATION_ERROR on quantity with out_of_range, before domain checks, and stores nothing. An open position whose mark outgrows Money fails closed with the generic 500 and a rollback. It is never rounded, truncated or called missing. P2-04 tests both. P2-05 tests F05 amounts.

**Contract gaps reported by CB-01, 26 December 2026.** None blocks P1-07.

| ID | Severity | Gap | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| W03-G1 | Medium | The draft P1-02-C05 Text pattern took 1.4 s in JavaScript on 20,000 characters containing NUL | A faulty response freezes a browser tab | CA-02 | In P1-02-C05, before review |
| W03-G2 | Medium | The contract does not list the CORS headers a browser needs. Expose X-Request-ID and Retry-After. Allow Authorization, X-API-Key, Content-Type, Idempotency-Key and Last-Event-ID, for ALLOWED_ORIGIN only | Requests fail or error details are hidden in the browser, though server tests pass | CA-01 implements and tests. CA-02 documents | P2-01 |
| W03-G3 | Low | After a timed-out POST /investigations the caller cannot learn whether a job exists. No idempotency key or listing route is defined | A user may start the same investigation twice | CA-00 to propose options to Charlie, since each changes the contract | Before freeze |
| W03-G4 | Low | No maximum response or SSE frame size is stated | A client must choose its own | CA-02 documents final limits | Before freeze |
| W03-G5 | Low | Closed 30 December. The Accepted.investigation_id type allows IDs such as inv.1, which stream_url cannot hold. The runtime rejects them together | Schema and runtime disagree | CA-02 | Before freeze |

- **W03-D9.** The client may refuse a response above 16 MiB or an SSE frame above 1 MiB, with an explicit error and never a truncated result. These are provisional client safety limits, not contract limits. For G3 the client reports the outcome as unknown and never resends by itself.

**Outstanding risks.** The contract may change types that CB-01 has already generated, so D6 forces a regeneration. The app login can read and change every account, so services must filter by owner. Financial limits that need account state or market prices belong to P2-04 and P2-05 tests.

### W02 correction cycle · authorised by Charlie · 26 December 2026

**Historical. Closed by the W02 merge of 26 December 2026.** Status words below describe that time. Open findings below still apply, with the due-point changes above.

Approves P1-05-C01, P1-02-C04, P1-08-C01, rulings W02-P7 to W02-P16 with the conditions below, and a combined review branch once all three candidates are independently verified. Excludes merge to main, W03, P1-07, contract freeze, provider activation, new public endpoints and unrelated architecture changes. The five verified W02 commits and their evidence stay unchanged. This section supersedes the proposed and awaiting-Charlie wording below.

| Task | Owner | Branch | State | Candidate | Review evidence | Paths released |
|---|---|---|---|---|---|---|
| P1-05-C01 | CA-01 | feature/p1-05-c01-ca01 | verified | 1d4ac8b47c2252e7a44ca14d5f120305ebadc007 | CB-R-05-C01R2 verified, no Critical, High or Medium | Released |
| P1-02-C04 | CA-02 | feature/p1-02-c04-ca02 | verified | 0492d3182f771235c17d25f6609ff2f6ea341f22 | CB-R-02-C04R3 verified, no Critical, High or Medium | Released |
| P1-08-C01 | CB-02 | feature/p1-08-c01-cb02 | verified, one Medium recorded | 251f8d90f188370bd33a7380e181b07171b0af36 | CA-R-08-C01R2 verified, no Critical or High | Released |
| P1-W02-COMB | CA-00 | feature/p1-w02-combined | done, merged to main at the same commit | 7b2cb68d83008ce3fe7e484d84f293a6429190a4, tree b85e840a76ea79610e3a2f722b4cd9075dd1a9e5 | CB-R-COMB verified, no Critical or High | Merge only, no edits |

```yaml
- task: "P1-05-C01"
  owner: "CA-01"
  reviewer: "CB-R-05-C01, fresh non-author"
  base_sha: "b8ad77da628d890dc149b8383d2b0abe4e74e98b"
  base_note: "Merge of verified 93b875d06708225ae1195713d1809fdfc6f5a7d3 and 800ccc7d6ce323fe251a75bef14a4628c139a489, no conflicts or edits"
  contract_ref: "DATABASE_SCHEMA at 0c60ce1a538f184bdd03b663e65d67829a104cfa with W02-P7 to W02-P11"
  branch: "feature/p1-05-c01-ca01"
  write_paths: ["backend/alembic/","backend/app/db/","backend/tests/db/",".github/workflows/offline.yml"]
  shared_reservations: ["backend/alembic/",".github/workflows/offline.yml"]
  depends_on: ["P1-05","P1-06","P1-01-C02"]
  acceptance_ids: ["P105-F2","P105-F3","P105-F4","P105-F5","F06","F09","G1"]
  integration_order: 1
  state: "done"
- task: "P1-02-C04"
  owner: "CA-02"
  reviewer: "CB-R-02-C04, fresh non-author"
  base_sha: "f24e64396c17fdf177fcf7a593f2b609e7d68e2a"
  contract_ref: "API v1 at base with W02-P1 to W02-P16, freeze pending"
  branch: "feature/p1-02-c04-ca02"
  write_paths: ["backend/app/contracts/","backend/tests/contracts/","contracts/","backend/scripts/export_openapi.py","docs/API_CONTRACTS.md","docs/LLD.md","docs/DATABASE_SCHEMA.md"]
  shared_reservations: ["contracts/","docs/API_CONTRACTS.md","docs/LLD.md","docs/DATABASE_SCHEMA.md"]
  depends_on: ["P1-02-C03"]
  acceptance_ids: ["P102-C03-O1","P102-C03-F1","P102-C03-F2","P102-C03-F3","P102-C03-F4","P105-F1 documentation","Q-001","G1"]
  integration_order: 2
  state: "done"
- task: "P1-08-C01"
  owner: "CB-02"
  reviewer: "fresh CA-R, not CA-R-08's context"
  base_sha: "f137e6124b8148bca51d51f0c1043cf3233af1bd"
  contract_ref: "TOOL_PERMISSIONS and SECURITY at 0c60ce1a538f184bdd03b663e65d67829a104cfa"
  branch: "feature/p1-08-c01-cb02"
  write_paths: ["backend/scripts/probes/","backend/tests/probes/"]
  shared_reservations: []
  depends_on: ["P1-08"]
  acceptance_ids: ["P108-F1","P108-F2","P108-F3","P108-F4","P108-F5","P108-F6","G1"]
  integration_order: 3
  state: "done"
```

**Integration sequence.** P1-05-C01 carries P1-05, P1-06 and P1-01-C02. P1-02-C04 carries P1-06 and P1-02-C03. P1-08-C01 carries P1-08. Merging the three heads in order from main includes each reviewed commit once. Rerun every check on the result and request a separate fresh Session B reviewer who neither authored nor reviewed a W02 part.

**P1-05-C01 candidate evidence, CA-00 reproduction, not a review verdict.** a3a82c06f37b273ecd0370355d5e9e2a5d0c15ef changes eight reserved files. The edited CI database step, run locally on a clean export in its own Compose project, exited 0 with 311 passed and none skipped, including live app-role and downgrade tests. The no-network Python step exited 0 with mypy over the whole backend and 104 contract tests. CA-01 reports 16 of 16 mutations caught, including the reviewer's seven survivors and the two CI missed.

- The database now requires cash_delta to equal quantity x price exactly, negative for buys and positive for sells, for every role. Fees would need a reviewed schema change.
- Revision 0001 was amended before any merge. A database already at the earlier 0001 does not receive the trigger from upgrade head and must be recreated. tests/db fails on it.
- Downgrade locks before checking and gives up after five seconds.
- W02-P11: six keys on one preview produced one effect with no deadlock under FOR NO KEY UPDATE. The FOR UPDATE control deadlocks. This is database evidence, not P2-04 service evidence.

**Verdict at a3a82c0.** CB-R-05-C01 verified it with no Critical or High. P105-F2 to F5 are closed and P105-F1 is met at database level. 39 of 46 mutations were caught. CA-00 returns the findings below before integration, inside the same task and paths. Preserve a3a82c0.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P105-C01-F1 | Medium | A failed quantora_app login makes pytest print the connection arguments, including the password | CI uses a random password for one run, and its successful log shows none. A local failure would print a lasting developer password | CA-01 | Revision 2 |
| P105-C01-F2 | Low | The downgrade test covers only instruments, so omitted tables pass unnoticed. The code is correct | A later change could weaken the lock or guard unseen | CA-01 | Revision 2 |
| P105-C01-F3 | Low | A database made from 93b875d reports head without the ledger trigger | It accepts a wrong ledger amount until recreated | CA-01, notice in the 0001 docstring | Revision 2 |

- Limit: the table owner, quantora_migrator, can still disable the ledger trigger or change a fill after posting. The exact-amount rule covers ordinary writes by every role.
- Until revision 2 lands, do not share output from a failed local tests/db run.

**Revision 2 evidence, CA-00 reproduction, not a review verdict.** 1d4ac8b47c2252e7a44ca14d5f120305ebadc007 adds one commit to a3a82c0 in four reserved files. With quantora_app set to NOLOGIN and a dummy password, a3a82c0 printed it on 4 lines and 1d4ac8b on none, by default and with -vv --tb=long --showlocals --full-trace. Both exited 1. A scratch tree with 0492d31 and 251f8d9 passed both edited CI steps, 580 in the no-network Python step and 320 database tests with none skipped. This is early evidence, not the combined review.

**Verdict at 1d4ac8b.** CB-R-05-C01R2 verified revision 2 with no Critical, High or Medium. P105-C01-F1 is closed for refused logins, and F2 and F3 are closed. [CI run 51959467514](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51959467514) succeeded.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P105-C01R2-F1 | Low | A password that cannot be encoded can print through UnicodeEncodeError | Local runs with unusual passwords only. The 64 hex characters used in CI are unaffected | CA-01 | Before P2-01 |
| P105-C01R2-F2 | Low | Trailing whitespace or a newline shortens the password without a message | A misleading login failure | CA-01, with F1 | Before P2-01 |
| P105-C01R2-F3 | Low | Service file mode, removal and environment restoration are correct but untested | A later change could weaken them unseen | CA-01, with F1 | Before P2-01 |

- The app login reads a private libpq service file created with mode 0600 and removed after the run. A killed run can leave it in the pytest temporary directory.

**P1-02-C04 candidate evidence, CA-00 reproduction, not a review verdict.** a7e09a7b2fb855f6972a5f4c2f73c5adb7e30504 changes 14 files, all reserved. Two exports with different hash seeds gave SHA-256 fd9772dfd76909d85bca9ec2cd926355b1030ec52baf44c377059b666025e295. pytest tests/contracts passed 289. A scratch tree with the P1-01-C02, P1-05 and P1-08 files passed the no-network CI Python step with 475 tests, plus mypy app tests. CA-02 reports 109 of 113 mutations caught, three equivalent and one covered by a separate test.

- **W02-P12 application, CA-00.** A no_applicable_rule trade is eligible, so it counts in the coverage denominator, not the numerator, and never in compliance. This follows assessed / eligible in AGENT_WORKFLOWS F02 step 4 and the feature specification. The report shows the reason beside the lower coverage.
- The contract cannot prove that F02 omitted a trade only it selected, that a rule version cited alone was superseded, or that F01 arithmetic is right. P3-04, the F03 service and the F01 producer each need a test.
- DATABASE_SCHEMA §3 describes the P1-05-C01 ledger trigger. Integrate only with P1-05-C01. CA-00 confirmed the wording matches the trigger at a3a82c06f37b273ecd0370355d5e9e2a5d0c15ef.

**P1-02-C04 verdict at a7e09a7.** CB-R-02-C04 verified it with no Critical or High, closing P102-C03-O1, P102-C03-F1 to F4 and the P105-F1 documentation for the contract. It found no document against the coverage ruling. CA-00 returns the findings below to the author before integration, inside the authorised task and paths, so the combined review is not repeated. Preserve a7e09a7.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P102-C04-F1 | Medium | Another trade's plan is taken as the F01 trade's own, so a valid report is rejected | A producer loses a combined report or drops honest evidence. Fails closed with no wrong amount | CA-02 | Revision 2, before the combined branch |
| P102-C04-F2 | Low | An omitted frequency check on the day a rule begins is undocumented, and one boundary mutation survives | A forgotten check may pass unseen | CA-02, plus an F03 producer test | Revision 2 |
| P102-C04-F3 | Low | The F03 rule-evidence requirement is undocumented | Producers guess the requirement | CA-02 | Revision 2 |

**Revision 2 evidence, CA-00 reproduction, not a review verdict.** 249bcf2081230ebaa5358f30fdcd67d8ef1b274d adds one commit to a7e09a7. Export SHA-256 4099d0655d099f31c5e9a8ab8fd321670b92689b84fcb766d132f6dc98472e9c with two hash seeds, and 298 contract tests passed. A scratch tree with a3a82c0 and 5c54fff passed both edited CI steps, 549 in the no-network Python step and 311 database tests with none skipped. This is early evidence, not the combined review.

- P102-C04-F1 adds optional Plan.trade_id. Valid multi-trade reports pass once the plan names its trade. Reports without it still fail closed, because accepting them could hide the F01 trade's own missing stop. A wrongly named owner cannot be detected, so producers need a test in P2-05 and P3-01.
- P102-C04-F2 and F3 are documented, with boundary tests for F2. The F03 service must test both limits.

**Verdict at 249bcf2.** CB-R-02-C04R2 verified revision 2 with no Critical or High and no compatibility difference from a7e09a7. P102-C04-F1 is closed on an amended retest: cases a, b, c and the time-rule variant pass only when the other plan names its trade. [CI run 51938367684](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51938367684) succeeded. Revision 3 is limited to R2-F1 and R2-F4.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P102-C04R2-F1 | Medium | Two plans naming the same trade are accepted | A producer that breaks database uniqueness could hide a missing stop | CA-02 | Revision 3 |
| P102-C04R2-F2 | Low | Naming another trade's plan can still fail a report whose own plan source has no details | A valid report needs the plan details added | CA-02, new task | Before P2-05 |
| P102-C04R2-F3 | Low | loss_beyond_plan, limit_excess, the hypothetical sale and open trades may cite another trade's named plan | Wrong evidence link with a correct amount | CA-02, new task | Before P2-05 |
| P102-C04R2-F4 | Low | Two wording gaps and one surviving mutation | Producers misread the rule | CA-02 | Revision 3 |

**Revision 3 evidence, CA-00 reproduction, not a review verdict.** 0492d3182f771235c17d25f6609ff2f6ea341f22 adds one commit to 249bcf2 in three reserved files. A report with two plans naming the same trade is rejected. The export is unchanged at SHA-256 4099d0655d099f31c5e9a8ab8fd321670b92689b84fcb766d132f6dc98472e9c with two hash seeds, and 302 contract tests passed. A scratch tree with a3a82c0 and 5c54fff passed both edited CI steps, 553 in the no-network Python step and 311 database tests with none skipped. This is early evidence, not the combined review.

**Verdict at 0492d31.** CB-R-02-C04R3 verified revision 3 with no Critical, High or Medium, closing P102-C04R2-F1 and F4. The only behaviour change from 249bcf2 is that duplicate named plans are rejected. [CI run 51951897937](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51951897937) succeeded.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P102-C04R3-F1 | Low | API_CONTRACTS line 232 leaves out two exceptions | Producers misread the plan rule | CA-02, with P102-C04R2-F2 and F3 | Before P2-05 |
| P102-C04R3-F2 | Low | No test covers partial reports or non-adjacent duplicate plans. The code is correct in both | A later change could break either unseen | CA-02, with P102-C04R2-F2 and F3 | Before P2-05 |

- Open wording gap, reported by CA-02: the exported Plan description says a plan no other F02 trade cites belongs to the F01 trade, but omits the exception when another plan is named for F01. API_CONTRACTS is correct. Owner CA-02, due with the next export change and before freeze.

- **W02-P12 clarification, CA-00.** A recorded plan always carries a risk ceiling, so no_applicable_rule is invalid for any trade whose plan is named in the report, not only the F01 trade. The contract enforces this for the F01 trade only. Enforce the rest with R2-F2 and F3 before P2-05.
- Producers in P2-05 and P3-01 must test a plan named for the wrong trade, near-identical trade IDs and an unnamed second plan. The contract cannot detect them.

- **W02-P13 clarification, CA-00.** A report holds at most one core INR finding of each kind, as the code already enforces, because core findings name no trade. Per-trade amounts stay in the typed sections. No behaviour change.
- AGENT_WORKFLOWS F02 step 4 and F03 step 1 should state the coverage denominator and the session-open rule. No reservation exists. Due before freeze.

**P1-08-C01 verdict at 5c54fff.** CA-R-08-C01 verified it with no Critical or High. P108-F1, F3, F4, F5 and F6 are closed. P108-F2 is partly closed. The changed Places a live order tool received no call. 48 of 51 mutations were caught, and probes passed 251 alone and on a7e09a7 with networking disabled. [CI run 51937389541](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51937389541) succeeded. The authorisation covers all six findings, so CA-00 returns the items below before integration, inside the same task and paths. Preserve 5c54fff.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P108-C01-F1 | Medium | When probes overlap, a Python warning from an in-process server reaches stderr or the py.warnings log | Server text leaks. A remote server cannot trigger it and nothing overlaps probes today | CB-02 | Revision 2 |
| P108-C01-F2 | Low | exclude_unset or exclude_defaults drops the synthetic marker from failures | An unlabelled failure could look like provider evidence | CB-02 | Revision 2 |
| P108-C01-F3 | Low | An extra tool, changed instructions and an oversized handshake pass without a record | A changed server goes unnoticed. The extra tool is never called | CB-02 | Revision 2 |
| P108-C01-F4 | Low | Null, NaN and Infinity hash alike, and key order is untested | Ambiguous fingerprint with a lenient parser | CB-02 | Revision 2 |

**Verdict at 251f8d9.** CA-R-08-C01R2 verified revision 2 with no Critical or High. P108-C01-F2 and F4 are closed. P108-C01-F1, P108-C01-F3 and the original P108-F2 pass their stated retests but stay partly closed through the first two findings below. 24 of 29 mutations were caught. Probes passed 278 alone and on 0492d31, with networking disabled. [CI run 51952666133](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51952666133) succeeded.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P108-C01R2-F1 | Medium | When probes overlap, a warning from a server thread without the probe's context still reaches stderr or the log | Server text leaks. It needs an in-process server and an overlap. Nothing overlaps probes and a remote server cannot trigger it | CB-02 | Before any runner overlaps probes, and before a connected runner exists |
| P108-C01R2-F2 | Low | A handshake change seen only on a timed-out first attempt is lost after a clean retry | A changed server may go unrecorded. Nothing acts on the flag yet | CB-02 | Before a connected runner exists |
| P108-C01R2-F3 | Low | model_copy(update=...) and model_construct can replace the synthetic marker | Needs deliberate use of unvalidated methods | CB-02 | Before a connected runner exists |
| P108-C01R2-F4 | Low | Four behaviours are correct but untested | A later change could break them unseen | CB-02 | Before a connected runner exists |

- **CA-00 disposition.** CA-00 accepts F1 as a recorded limit under REVIEW_PROTOCOL section 4, not as closed. Until it is fixed, run probes one at a time. The docstring must also state the limit.
- Limits disclosed by CB-02: application changes to warning settings during a session are undone when the last probe ends, code inside a probe cannot record its own warnings, and the unapproved tool count is a minimum if discovery stops early.

- **TP-05 application, CA-00.** An unapproved tool is never called and is always recorded as a safe diagnostic holding no server text, for example a count. It does not block an approved tool whose pinned definition is unchanged. Changed server instructions are recorded the same way. An oversized handshake returns RESPONSE_TOO_LARGE.

#### P1-W02-COMB · combined candidate · 26 December 2026

Commit 7b2cb68d83008ce3fe7e484d84f293a6429190a4, tree b85e840a76ea79610e3a2f722b4cd9075dd1a9e5, on feature/p1-w02-combined. Base is main at 0c60ce1a538f184bdd03b663e65d67829a104cfa. CA-00 merged 1d4ac8b47c2252e7a44ca14d5f120305ebadc007, 0492d3182f771235c17d25f6609ff2f6ea341f22 and 251f8d90f188370bd33a7380e181b07171b0af36 in that order, with no conflicts and no edits. The original W02 commits 93b875d, 3184b44, f24e643, 800ccc7 and f137e61 are ancestors, so each is included once. Every changed file equals its reviewed version. export_openapi.py and openapi.json came through two branches and equal 0492d31, the later revision. 53 files changed, none of them a lockfile, manifest or frontend file.

**CA-00 checks, not a review verdict.** Clean export of the exact commit, with images built from the locked files. Every hosted step also passed in [CI run 51964407813](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51964407813).

| Check | Result |
|---|---|
| Ancestry, changed paths, git diff --check, secret patterns | No lost commit, exit 0, no match |
| Locked dependencies | uv lock --check exit 0, both images built from lockfiles |
| No-network Python step: ruff, format, mypy ., mypy scripts, export --check, pytest | Exit 0, 580 passed, including contract examples and probes |
| Database step with app role and isolated database | Exit 0, 320 passed, none skipped |
| No-network frontend step: typecheck, build, Vitest | Exit 0, 36 passed |
| OpenAPI with two hash seeds | Current, SHA-256 4099d0655d099f31c5e9a8ab8fd321670b92689b84fcb766d132f6dc98472e9c |
| Two fresh databases: upgrade twice, heads, alembic check, seed twice, seeded downgrade | Identical schemas and reseed. Rows match across databases except creation times and random password hashes. Downgrade refused |

**Skipped, with reasons.** backend/tests/integration, frontend/tests/api and evals/run.py do not exist yet, so CI prints a pending warning for each. They belong to later tasks. No connected provider, handler, live HTTP or SSE check ran. None is authorised or built.

**Combined verdict.** CB-R-COMB, who neither wrote nor reviewed any W02 part, verified this commit and tree with no Critical or High. They rebuilt the same tree from the three heads, reran the extracted CI steps with the same counts, and reproduced Q-001, the missing stop with coverage 0/1, cross-account refusals and concurrent confirmation from the database. 18 of 22 mutations were caught. CA-00 records the findings below and leaves the commit unchanged, because no handler uses these paths yet and a new commit would need another combined review.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| W02-COMB-F1 | Medium | The contract accepts NUL in text, year 1 or 9999 times whose offset leaves the range, and quantities whose cash exceeds Money | A 500 where 422 is promised, or a job that fails on every load. No wrong amount or disclosure | CA-02 for the contract. CA-01 for service tests in P2-01 and P2-05, CB-02 in P2-04 | Contract before freeze. Tests with each service |
| W02-COMB-F2 | Medium | A failed job must return its error, but investigations has no place for it | After a restart the service would have to invent the reason | CA-00 for the ruling, CA-01 for the change | Before P2-05 starts |
| W02-COMB-F3 | Low | decision_at is the plan time in storage and the entry time in the F02 report | Copying the column gives a rejected report. Fails closed | CA-02, with a P2-05 test | Before P2-05 |
| W02-COMB-F4 | Low | The service boundary table omits ownership filtering and quotes from another account's dataset | A service author may assume the database filters rows by account | CA-02, with tests in P2-01, P2-04 and P2-05 | Before P2-01 |
| W02-COMB-F5 | Low | No test fails if the export is marked frozen or session dates are judged in UTC | An accidental freeze marker or date shift could go unseen | CA-02 for the export, CA-01 for sessions | Before freeze |
| W02-COMB-F6 | Low | API_CONTRACTS, DATABASE_SCHEMA and LLD examples or lists disagree with the seed, migration and routes | Readers follow an outdated document | CA-02 | Before freeze |
| W02-COMB-F7 | Low | The probe docstring does not state the P108-C01R2-F1 limit, as CA-00 required | A developer may overlap probes unaware | CB-02, with P108-C01R2-F1 | With P108-C01R2-F1 |

- **W02-P17, proposed by CA-00, now approved by Charlie with conditions. See the W03 dispatch.** Store the safe error of a failed job, code, message and retryable, in a nullable JSONB column on investigations. A check requires it exactly when status is failed. trace_id already has its own column. Add it as an additive revision 0002, owned by CA-01, before P2-05. No raw exception text. It is not part of this candidate.

No merge to main, contract freeze, P1-07, W03 or provider activation is authorised by this record.

#### Approved rulings and conditions

- **W02-P7.** The service transaction enforces paper reconciliation. Keep independently enforceable database constraints. P2-04 needs real database tests for every documented service-level violation, including duplicate financial effects.
- **W02-P8.** The job service owns lifecycle, counters, lease epochs and terminal events. P2-05 and P3-02 need atomic transitions and real database concurrency tests.
- **W02-P9.** A separate setup role provisions identities, passwords and API keys. Runtime provisioning rights stay restricted.
- **W02-P10.** Authentication may read password hashes and key digests with least privilege, limited to necessary paths and columns where practical. Verification material never reaches APIs, model context, logs, telemetry or general agent tools.
- **W02-P11.** No unnecessary locks on immutable rule, plan and observation rows. Document consistent mutable-record locking, revalidation of account and preview versions, and safe concurrent confirmation. Validate FOR NO KEY UPDATE with real concurrent PostgreSQL tests at the appropriate layer.
- **W02-P12.** Every eligible F02 trade is accounted for exactly once as assessed, unknown, no applicable rule or failed lookup. A failed lookup produces partial or failed according to surviving verified results. Preserve compliance and coverage denominators.
- **W02-P13.** Core INR findings require the appropriate typed section and equal its authoritative typed amount.
- **W02-P14.** The rule version at session open judges the session. An omitted Frequency.check means no applicable frequency rule. Multiple rows cannot conceal a session-level violation.
- **W02-P15.** RATE_LIMITED is the standard 429 code.
- **W02-P16.** 10,000 and 2,000 are approved safety limits. Required results are never silently truncated.

**Deferred with owners.** P105-F1 service behaviour: CB-02 in P2-04, with documentation now in P1-02-C04. P105-F6: CA-01 before P2-01. P105-F7: query owner when a query needs an index. P102-C02-F3: before P2-04. P102-C02-F4: before P2-05.

### W02 transitions · CA-00

All rows acknowledge base 0c60ce1a538f184bdd03b663e65d67829a104cfa and coordination revision 91fd9740a05111f86e44b3523827b00207dfb08d. CA-00 confirmed main and all three feature tips matched the base at pickup.

| Task | Owner | Branch | State | Candidate | Review evidence | Paths released |
|---|---|---|---|---|---|---|
| P1-05 | CA-01 | feature/p1-05-ca01 | verified | 93b875d06708225ae1195713d1809fdfc6f5a7d3 | CB-R-05 verified, no Critical or High, conditions recorded below | Read-only until integration |
| P1-06 | CA-02 | feature/p1-06-ca02 | verified | 3184b4475f118662a0d54e77814c56e3786a16cd | CB-R-06 verified, no Critical or High, conditions recorded below | Author released. Read-only until integration |
| P1-08 | CB-02 | feature/p1-08-cb02 | verified | f137e6124b8148bca51d51f0c1043cf3233af1bd | CA-R-08 verified, no Critical or High, follow-ups recorded below | Read-only until integration |
| P1-02-C03 | CA-02 | feature/p1-02-c03-ca02 | verified | f24e64396c17fdf177fcf7a593f2b609e7d68e2a | CB-R-02-C03 verified, no Critical or High, conditions recorded below | Author released. Read-only until integration |
| P1-01-C02 | CA-01 | feature/p1-01-c02-ca01 | verified | 800ccc7d6ce323fe251a75bef14a4628c139a489 | CB-R-01-C02 verified, no findings | Author released. Read-only until integration |

Baseline on each Session A worktree before writing, from backend with uv run --locked: pytest 104 passed, ruff check, ruff format --check and mypy app tests exited 0.

#### Approved corrections · Charlie · 26 December 2026

Charlie approved both child tasks and rulings W02-P1 to W02-P6. Neither task authorises a freeze, new route, client generation, W03 or merge. Both stack on the verified P1-06 commit, which stays unchanged.

```yaml
- task: "P1-02-C03"
  owner: "CA-02"
  reviewer: "fresh CB-R, not CB-R-06's session"
  base_sha: "3184b4475f118662a0d54e77814c56e3786a16cd"
  contract_ref: "API v1 at base with W02-P1 to W02-P6, freeze pending"
  branch: "feature/p1-02-c03-ca02"
  write_paths: ["backend/app/contracts/","contracts/examples/","backend/tests/contracts/","contracts/openapi.json","backend/scripts/export_openapi.py"]
  shared_reservations: ["contracts/examples/","contracts/openapi.json"]
  depends_on: ["P1-06"]
  acceptance_ids: ["Q-001","G1","W02-O1","W02-O2","P102-C02-F1","P102-C02-F2","P106-F2","P106-F4","P106-F6"]
  integration_order: 4
  state: "verified"
- task: "P1-01-C02"
  owner: "CA-01"
  reviewer: "fresh CB-R"
  base_sha: "3184b4475f118662a0d54e77814c56e3786a16cd"
  contract_ref: "W02-P6, P106-F1, P106-F3"
  branch: "feature/p1-01-c02-ca01"
  write_paths: [".github/workflows/offline.yml","compose.yaml"]
  shared_reservations: [".github/workflows/offline.yml","compose.yaml"]
  depends_on: ["P1-05 submitted","P1-06"]
  acceptance_ids: ["G1"]
  integration_order: 5
  state: "verified"
```

**W02-O1 · open, no reserved writer** (raised by CB-00). W01 set P1-06 as the deadline for F03 frequency metadata, further examples and null-or-absent semantics. The P1-06 reservation excludes models and examples, so P1-06 cannot close them. P102-C02-F1 and F2 also lack a current writer. CA-00 proposes a scoped contract child task before P1-07. Resolved by the approval below.

**W02-O2 · open contract gap** (reported by CA-02, reproduced by CA-00). 39 response arrays in the export carry no maxItems because the models set none. Request arrays are bounded. Assigned to P1-02-C03.

**P1-06 candidate evidence, CA-00 reproduction, not a review verdict.** Two exports with different hash seeds gave SHA-256 d0f5012f5b4dcccf66146bbdbb0d4f3e2259839c6eed3b71e42391863f4b14e7. Operations match all 13 routes. From backend, export --check, pytest tests/contracts (104 passed), ruff check, ruff format --check, mypy app tests and mypy scripts exited 0. Only the two reserved files changed. Handler parity pending. Not frozen. [CI run 51920977355](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51920977355) succeeded on the exact SHA. The official OpenAPI meta-schema was unavailable to CA-02. CB-R-06 reports openapi-spec-validator accepted the file.

**P1-05 candidate evidence, CA-00 reproduction, not a review verdict.** 93b875d06708225ae1195713d1809fdfc6f5a7d3 changes 13 files, all reserved. In isolated Compose project quantora-w02-ca00, alembic upgrade head from empty and a repeat exited 0. pytest tests/db in the CI-equivalent migrator environment gave 246 passed and 33 skipped with reasons. With the real quantora_app login and a disposable database flag, 279 passed and none skipped. Two seed runs left identical counts and account and ledger digests. Both accounts reconcile, Q-001 at 995500 and the fresh simulator at 100000. One Alembic head. pytest tests/contracts (104), ruff check, ruff format --check and mypy app tests exited 0. Services stopped. CI alone does not run the 33 live-role and downgrade tests. [CI run 51923643875](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51923643875) succeeded on the exact SHA.

CA-01 disclosures for later owners. P2-04: reconciliation, linked-row matching, preview checks and lock order are service rules. P2-01: assign credentials, since seeded logins are locked, and never return raw database errors, which can expose row values. P3-02: checkpoint tables need their own grants, with lease fencing, transitions and event sequence in the service. No candles are seeded. The app role retains PostgreSQL's default TEMP right.

**P1-01-C02 candidate evidence, CA-00 reproduction, not a review verdict.** 800ccc7d6ce323fe251a75bef14a4628c139a489 changes offline.yml and compose.yaml only. The edited Python step, run with networking disabled and a read-only clean export, exited 0 with 104 tests. A changed info.version exited 1 at export --check. CA-01 also reports the P1-08 overlay passes (290 tests) and further negatives fail as expected. The step requires backend/scripts, so it passes only on trees containing P1-06. No code reads VITE_API_BASE_URL yet.

**P1-01-C02 verdict.** CB-R-01-C02 verified the exact SHA, reported by CB-00. P106-F1 is closed, as is the Compose part of P106-F3. The client part stays with CB-01 in P1-07. [CI run 51924045798](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51924045798) succeeded. Integrate only with P1-06 and rerun the step once P1-02-C03 lands. Open documentation item with no reservation: docs/API_CONTRACTS.md needs W02-P1 to W02-P6, and its curl BASE uses port 8000 while Compose defaults to 8001.

**P1-08 follow-up plan.** CB-00 accepted the CA-R-08 verdict without dispute. P1-08-C01 is proposed for CB-02 on top of f137e61, F1–F6, same two paths, fresh CA-R, starting after P1-02-C03 is submitted. Awaiting Charlie.

Proposals without a reservation: mypy on tests in CI, the app password and a throwaway migration cycle for the database suite, and revoking PUBLIC TEMP in Compose.

**Integration dependency.** P1-08 imports Wire, Array, Count, Instant and Price from backend/app/contracts/common.py. Rerun tests/probes on a tree combining P1-02-C03 with P1-08.

**P1-02-C03 candidate evidence, CA-00 reproduction, not a review verdict.** f24e64396c17fdf177fcf7a593f2b609e7d68e2a changes 20 files, all reserved. Two exports with different hash seeds gave SHA-256 2dc52bfecf093959bb75300efba544b2352156963e611f6de643222f01e7b184 with 13 routes and 54 arrays, none unbounded. pytest tests/contracts passed 228 and mypy app tests exited 0. A scratch tree adding the P1-01-C02, P1-05 and P1-08 files passed the full no-network CI Python step with 414 tests, including tests/probes against the new common.py. pytest tests/db also passed all 279 on it, with the app login, in a separate throwaway database. It is not a combined review. CA-02 reports 55 of 57 mutations caught and the other two equivalent, plus unchanged validation of the 85 evaluation requests and 24 ownership bodies.

- Breaking changes for consumers: null rejected for optional fields, integers above 2^53-1, Last-Event-ID above 16 digits, array limits, repeated citations, negative zero, and stricter F01, F02 and F03 report checks.
- **P102-C03-O1 · open.** A report that omits an eligible F02 trade and also carries no plan for it is still accepted, so P102-C02-F2 is not fully closed. Proposed owner CB-02, with a producer test in P3-04.
- Limits without a documented basis: 10,000 for fills, timeline and positions, and 2,000 for frequency, findings and text lists. Review before freeze. Producers must report failed work, never truncate.
- RATE_LIMITED is a placeholder 429 code with no documented source.
- docs/API_CONTRACTS.md now lags. It needs a reservation before freeze. The export reads two example blocks from it, so editing those requires a new export.

#### P1-02-C03 verdict and follow-ups · CB-R-02-C03 · 26 December 2026

Verified at f24e64396c17fdf177fcf7a593f2b609e7d68e2a, reported by CB-00. [CI run 51925019522](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51925019522) succeeded. No freeze, client generation, handler parity or merge. Closed: P106-F2, P106-F4, P106-F6, W02-O1 for the contract, W02-O2, and P102-C02-F1 except the line tracked in F3. P102-C02-F2 is partly closed. P102-C02-F3 and F4 stay open with their earlier owners and dates. Owners below satisfy the review condition and grant no write access.

| ID | Severity | Finding | Owner | Due |
|---|---|---|---|---|
| P102-C03-O1 | Medium | An eligible F02 trade can be omitted without the report saying so. Replaces the earlier proposed owner | CA-02 for the contract, CB-02 for a P3-04 producer test | Contract before P1-07 starts, at latest P2-05 |
| P102-C03-F1 | Medium | Core INR findings are unchecked without a full F01 result. An F02-only report with limit_excess 999999 against 1000 is accepted. Present at the base | CA-02 | Before P1-07 starts, at latest P2-05 |
| P102-C03-F2 | Medium | Frequency rows are not tied to their session. One day split 3 + 3 hides six entries against a limit of five | CA-02 | Before P1-07 starts, at latest P3-04 |
| P102-C03-F3 | Low | Seven correct rules have no failing test. Cover the missing-stop rules first | CA-02 | Before freeze |
| P102-C03-F4 | Low | Export does not define an omitted Frequency.check or mention impossible times | CA-02 | Next export |

**Rulings proposed by CA-00, pending approval with P1-02-C04.**

- W02-P12. F02 names every eligible trade it did not assess, with a reason that separates no applicable rules from a failed lookup. A failed lookup makes the report partial.
- W02-P13. A core INR finding requires its typed section and must equal the typed amount.
- W02-P14. An omitted Frequency.check means no frequency limit applied. The rule version effective at session open judges that session.
- W02-P15. RATE_LIMITED is the 429 code.
- W02-P16. 10,000 and 2,000 are accepted as safety limits. Producers report failed work instead of truncating.

#### P1-05 verdict and follow-ups · CB-R-05 · 26 December 2026

Verified at 93b875d06708225ae1195713d1809fdfc6f5a7d3, reported by CB-00. All 21 documented tables match the live catalogue. No merge or combination covered. Owners and dates below satisfy the review condition and grant no write access. Proposed child P1-05-C01 awaits Charlie.

| ID | Severity | Finding | Risk until fixed | Owner | Due |
|---|---|---|---|---|---|
| P105-F1 | Medium | The documented lock order deadlocks. The receipt foreign key takes KEY SHARE on the account before FOR UPDATE. FOR NO KEY UPDATE fixes it without a migration | Competing confirmations return a server error instead of 409. Money stayed correct | CB-02 for the service in P2-04. CA-02 for LLD §4 and DATABASE_SCHEMA §4 wording, proposed in P1-02-C04 | Before P2-04 starts |
| P105-F2 | Medium | Seven mutants survive all 279 tests, including an ownership key that loses account_id in model and migration | A later migration could weaken ownership unnoticed. The candidate is correct | CA-01, proposed P1-05-C01 | Before W02 merge, at latest the next migration |
| P105-F3 | Medium | CI skips 33 live-role and downgrade tests | A privilege regression passes CI | CA-01, proposed P1-05-C01 | Before W02 merge |
| P105-F4 | Medium | The ledger accepts a buy with a positive cash_delta, against DATABASE_SCHEMA §3 | A service defect could credit cash for a purchase. Nothing writes the ledger yet | CA-01, proposed P1-05-C01 | Before P2-04 starts |
| P105-F5 | Low | The downgrade guard can lose a concurrent write | Data loss only during a downgrade | CA-01, proposed P1-05-C01 | With F2 |
| P105-F6 | Low | Temp objects and default function rights are open to the app role | Wider rights than needed | CA-01 | Before P2-01 |
| P105-F7 | Low | Some foreign keys lack supporting indexes | Slower queries later | Query owner | When a query needs one |

**Rulings proposed by CA-00, pending approval.**

- W02-P7. Paper reconciliation rules stay in the service transaction, as DATABASE_SCHEMA §§3–4 states. P2-04 must include a database-level test for each violation the schema accepts, starting with a second fill on one order.
- W02-P8. Job event order, terminal finality, counters and lease epochs stay in the job service. P2-05 and P3-02 must test them at database level.
- W02-P9. P2-01 provisions the reviewer, passwords and API keys through a setup role. P2-02 defines how connected observations are stored.
- W02-P10. The app role may read password_hash and key digests, because login and key lookup need them.
- W02-P11. Immutable rule, plan and observation rows need no lock. LLD §4 step 2 should say so.

#### P1-08 verdict and follow-ups · CA-R-08 · 26 December 2026

Verified at f137e6124b8148bca51d51f0c1043cf3233af1bd for offline probe code and synthetic tests only. This is no evidence that any provider works and grants no activation. With networking disabled and a socket audit hook, pytest tests/probes (186), tests/contracts (104), ruff check, ruff format --check, mypy app tests and mypy scripts exited 0. 29 of 32 mutations were caught. The only connection attempt in the author's suite was a deliberate loopback. [CI run 51923315635](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51923315635) succeeded.

Owner for all six is CB-02 through a proposed child task P1-08-C01, not yet approved or reserved. F1–F4 are due before any code outside the offline tests reuses the probes, and no later than P2-02 for market and MCP paths and P3-01 for the model path. No connected run before they close.

| ID | Severity | Finding | Risk until fixed |
|---|---|---|---|
| P108-F1 | Medium | A mock run returns provider and code OK without a synthetic marker | Synthetic output mistaken for provider evidence. Nothing stores it today |
| P108-F2 | Medium | Overlapping MCP probes log raw server text and leave logging disabled process-wide | Leak and lost logs under concurrency. Nothing runs them concurrently today |
| P108-F3 | Medium | The MCP pin ignores description, annotations and server name, so a tool changed to a destructive description was still called | A changed remote tool could pass as approved |
| P108-F4 | Medium | Old, out-of-window or wrongly spaced bars return OK | Stale data accepted as valid |
| P108-F5 | Low | The MCP size limit counts characters, so about 750 KB passes a 256 KiB limit | Larger responses than intended |
| P108-F6 | Low | Tests miss https changed to http and removal of Accept-Encoding identity | Undetected regression |

#### P1-06 verdict and follow-ups · CB-R-06 · 26 December 2026

Verified at 3184b4475f118662a0d54e77814c56e3786a16cd for the export scope, reported by CB-00. No freeze, client generation, handler parity or merge. Owners and milestones below satisfy the review condition. They grant no write access.

| ID | Severity | Follow-up | Owner | Due |
|---|---|---|---|---|
| P106-F1 | Medium | CI never runs export --check or mypy scripts. Needs a .github/workflows/ reservation. A tampered export must fail CI | CA-01 | Before P1-07 merge |
| P106-F2 | Medium | Schema accepts 12 single-field values the runtime always rejects. Correct the export description that attributes these to cross-field rules. Rerun the 12 payloads | CA-02, within the W02-O1 proposal | Before P1-07 starts |
| P106-F3 | Medium | Exported paths and VITE_API_BASE_URL both include /api/v1. Test final URLs for one route and stream_url | CB-01 for the client in P1-07. CA-01 for compose.yaml under a separate reservation | Before P1-07 merge |
| P106-F4 | Low | Export self-check omits security and the error matrix | CA-02 | Before freeze |
| P106-F5 | Low | fields is typed on every error, though only 422 may carry it | CB-01 in P1-07, CA-01 in P2-01 | With those tasks |
| P106-F6 | Low | Events description omits the required Accept header | CA-02 | Next export |

CA-02 also reported, for W02-O1: F03 frequency lacks a limit, rule version and verdict. No examples for partial, paused, failed, cancelled, F03–F05, 409 or 429. Integers may exceed the JavaScript safe range. FieldIssue.path cannot name a header. No .gitattributes rule fixes the export's line endings.

**Rulings approved by Charlie on 26 December 2026.** P1-02-C03 applies the contract parts. Later handlers follow them.

- W02-P1. Preview with a missing or foreign trade_id or unknown instrument_id returns the generic 404, following API §7. Keep the ownership check for the owned result.
- W02-P2. Malformed Last-Event-ID and a missing or invalid Idempotency-Key return 422.
- W02-P3. A malformed path id returns the generic 404. Handlers must override the framework's default 422.
- W02-P4. Cancel with a nonempty body returns 422. The export must then add it.
- W02-P5. Advance to an earlier or equal time returns 422, matching retroactive rules. A stale expected_revision stays 409.
- W02-P6. Exported paths keep /api/v1 and VITE_API_BASE_URL becomes origin-only.

#### Acceptance and independent checks after authorisation

1. **P1-05** · CA-01 is the sole migration writer. Follow DATABASE_SCHEMA, HLD, LLD and SECURITY. Check a single Alembic head, clean upgrade and repeatable synthetic seed in a disposable isolated PostgreSQL database. Test ownership keys and ledger constraints, including denied writes. Separate historical Q-001 from the fresh INR 100000 simulator. From backend use `uv run --locked alembic heads`, `uv run --locked alembic upgrade head` and `uv run --locked pytest tests/db` with dedicated credentials and role boundaries.
2. **P1-06** · CA-02 owns export only. Follow API_CONTRACTS and reviewed examples. Run `uv run --locked python scripts/export_openapi.py` from backend twice and compare output. Validate the versioned schema, all 13 routes, documented errors, SSE and canonical examples. Run `uv run --locked pytest tests/contracts`. Document pending runtime parity until handlers exist. Export grants no freeze or client generation authority.
3. **P1-08** · CB-02 follows TOOL_PERMISSIONS, SECURITY and EVALUATION_STRATEGY. Prepare isolated probe code and synthetic tests for denied activation, missing permission, timeout and safe redaction. Run `uv run --locked pytest tests/probes` with networking disabled. Record eligibility only. No credentials, connected calls or live smoke tests.

At pickup, CA-00 rechecks main and path availability. Each author must acknowledge the pinned revision, use a separate clean worktree and branch, isolate databases and runtime resources, and follow this coordination revision’s CLAUDE.md, AGENTS.md and docs/REVIEW_PROTOCOL.md. From backend run locked Ruff check, Ruff format --check and mypy on assigned Python paths. Run git diff --check and verify the changed paths. Report unavailable checks explicitly. Return the §3 handoff with base and candidate SHAs, acceptance evidence, command exit codes, risks, rollback and explicit release. Fresh reviewers return §4 verdicts on exact SHAs. A separate fresh non-author reviews any later combined candidate.

## Scheduled roles

CA and CB identify Claude Code Sessions A and B. R requires a fresh non-author. Lead codes A and B identify the team, I the integration coordinator, M the migration owner and E the evaluation author. W01 labels C, L, CX and CC retain historical meaning only. W03 onwards are projections. The active dispatch above takes precedence.

- **After** lists prerequisite IDs. Require accepted inputs at the assigned base. Same-day dependencies run sequentially. Row order breaks ties for integration. Day targets are relative to kickoff.
- **Paths** are repository-relative proposals. A trailing slash reserves the entire subtree. All unlisted files are read-only. Reuse requires explicit release by the previous writer, even when a dependency is already integrated. Include shared paths in the assignment's reservations. The proposed frontend lock assumes npm. Confirm the package manager in P1-01 and amend the reservation before using a different lock.
- **Checks** refer to feature cases, Q-001, security scenarios from the [evaluation strategy](docs/EVALUATION_STRATEGY.md) or milestone gates G1–G6 in the plan. Each feature ID covers all its applicable variants. Include tests with every implementation. Apply [security](docs/SECURITY.md), [workflow](docs/AGENT_WORKFLOWS.md), [context](docs/CONTEXT_ENGINEERING.md) and [permission](docs/TOOL_PERMISSIONS.md) checks across affected tasks.

## P1 · Foundation and contract freeze

| ID | Day | Wave | Writer | Reviewer | Lead | After | Paths | Checks | Deliverable and acceptance |
|---|---|---|---|---|---|---|---|---|---|
| P1-01 | 1 | W01 | CX-01 | CC-R | I | — | `backend/pyproject.toml`<br>`backend/uv.lock`<br>`frontend/package.json`<br>`frontend/package-lock.json`<br>`compose.yaml`<br>`backend/Dockerfile`<br>`frontend/Dockerfile`<br>`.env.example`<br>`.gitignore`<br>`.github/workflows/` | G1 | Pin toolchains, isolated PostgreSQL and Redis, offline CI and build commands. Expose missing suites as pending. |
| P1-02 | 1 | W01 | CX-02 | CC-R | C | — | `backend/app/contracts/`<br>`contracts/examples/`<br>`backend/tests/contracts/` | Q-001 | Define Pydantic envelopes for all 13 routes and canonical success, missing-stop and denial examples. |
| P1-03 | 1 | W01 | CC-01 | CX-R | L | — | `frontend/index.html`<br>`frontend/vite.config.ts`<br>`frontend/tsconfig.json`<br>`frontend/src/main.tsx`<br>`frontend/src/shell/`<br>`frontend/tests/shell/` | F08 | Mount React shell with simulation banner, responsive navigation and accessible empty states. |
| P1-04 | 1–2 | W01 | CX-03 | CC-R | E | — | `evals/datasets/`<br>`evals/fixtures/`<br>`evals/rubric.md` | F10 | Derive independent expectations for 75 workflow, 10 routing and 15 critical cases. Version the clock, labels and review samples. |
| P1-05 | 2 | W02 | CA-01 | CB-R-05 | M | P1-01 | `backend/alembic.ini`<br>`backend/alembic/`<br>`backend/app/db/`<br>`backend/tests/db/` | F06, F09 | Single migration head, clean upgrade, repeatable seed, owner keys and ledger constraints. |
| P1-06 | 2 | W02 | CA-02 | CB-R-06 | A | P1-01, P1-02 | `contracts/openapi.json`<br>`backend/scripts/export_openapi.py` | G1 | Export versioned schema from contracts. Validate examples and check runtime schema parity again at integration. |
| P1-07 | 2 | W03 | CB-01 | CA-R | B | P1-03, P1-06 | `frontend/src/api/`<br>`frontend/tests/api/` | Q-001 | Generate typed client and consume canonical mock data. Fail on incompatible envelopes. |
| P1-08 | 2 | W02 | CB-02 | CA-R-08 | B | P1-01 | `backend/scripts/probes/`<br>`backend/tests/probes/` | G1 | Prepare isolated model and market probes. Test denied activation offline. Record permitted smoke results separately. |

## P2 · Seeded investigation and paper ledger

| ID | Day | Wave | Writer | Reviewer | Lead | After | Paths | Checks | Deliverable and acceptance |
|---|---|---|---|---|---|---|---|---|---|
| P2-01 | 3 | W04 | CA-01 | CB-R | A | P1-05, P1-06 | `backend/app/core/`<br>`backend/app/modules/access/`<br>`backend/tests/access/`<br>`backend/app/db/`<br>`backend/tests/db/`<br>`backend/alembic/`<br>`compose.yaml` | G2 | Paths for W04 are in the proposal above. JWT, API keys, scopes, health, login, ownership, size, rate and time limits. Check safe error envelopes. Define the answer for a principal without an account on every route. It must not be the 404 that GET /market/candles uses for no market data. Also W03-G2, I-2, I-3, D-7, D-8, D-10, P105-C01R2-F1 to F3, P105-F6 and the logging part of P102-C05-F2: unknown keys stay in exception text and loc, and errors() returns the input, so none may be logged or returned. Error mapping knows the type invalid_tag. FastAPI keeps the last value of a repeated query parameter and answers 200, even with the draft.6 models. Refuse repeats in one shared check for every query route, with 422 and code duplicate, bind the whole query model, and test it through a real handler. |
| P2-02 | 3 | W04 | CA-02 | CB-R | A | P1-04, P1-06 | `backend/app/modules/market/`<br>`backend/app/integrations/market/`<br>`backend/tests/market/` | F04, F05 | Paths for W04 are in the proposal above. Fixture source and isolated Upstox and NSE MCP read ports. Reject stale or future inputs and test bounded retries. Serve the two market reads from stored rows only, under API_CONTRACTS section 8. |
| P2-03 | 3 | W04 | CA-03 | CB-R | A | P1-02, P1-04 | `backend/app/modules/analytics/`<br>`backend/app/modules/rules/`<br>`backend/tests/analytics/` | F01, F02, F03, F05 | Paths for W04 are in the proposal above. Decimal reconstruction, comparisons, strategy checks and versioned risk rules. Test exact thresholds. |
| P2-04 | 4 | W05 | CB-02 | CA-R | B | P1-05, P2-03 | `backend/app/modules/paper/`<br>`backend/tests/paper/`<br>`backend/tests/integration/paper/`<br>`backend/app/modules/rules/service.py` | F06, S09 | Also the POST /rules service, W04D-F3, after P2-03 releases modules/rules. Apply the order, portfolio and automatic-close rules of D-018 with FRP-F14, at 60 s and 61 s. Implement portfolio, trades, preview, confirm and advance. Race keys, test rollback, expiry and intraday close versus delivery carry. Reconcile cash and ledger, I-6. |
| P2-05 | 4 | W05 | CA-01 | CB-R | A | P2-01, P2-03 | `backend/app/modules/investigations/`<br>`backend/tests/investigations/` | Q-001, F09 | Seed a fixture-only investigation service with owned retrieval and evidence. Test missing stop and foreign 404. |
| P2-06 | 3–4 | W04 | CB-01 | CA-R | B | P1-07 | `frontend/src/dashboard/`<br>`frontend/src/paper/`<br>`frontend/tests/dashboard/`<br>`frontend/tests/paper/` | F06, F08 | Paths for W04 are in the proposal above. Render ECharts with table and evidence drawer. Require explicit confirmation and show stale preview errors. Omit an empty symbol_prefix. For candles, check for a null series first, and show unavailable, empty and simulated data differently. |
| P2-08 | 4 | W05 | CB-01 | CA-R | B | P2-06 | `frontend/src/access/`<br>`frontend/src/rules/`<br>`frontend/tests/access/`<br>`frontend/tests/rules/` | F08, S01, S02 | Login and rule-editing screens. Keep the token in memory only, never in a URL or browser storage. Expiry returns to login. The backend validates every rule. |
| P2-07 | 5 | W06 | CA-00 | CB-R | I | P1-08, P2-02, P2-04, P2-05, P2-06, P2-08 | `backend/app/main.py`<br>`backend/app/routes/`<br>`frontend/src/shell/`<br>`backend/tests/integration/` | G2 | Wire first slice and paper endpoints. Register the two market reads, only on a client and types at draft.6 or later, behind the shared repeated-parameter check of P2-01. Verify Q-001, cross-account denial and cash 100000 → 80000 → 100500. |

## P3 · Bounded workflows and reports

| ID | Day | Wave | Writer | Reviewer | Lead | After | Paths | Checks | Deliverable and acceptance |
|---|---|---|---|---|---|---|---|---|---|
| P3-00-MIG | 6 | W07 | CA-01 | CB-R | M | P2-07 | `backend/alembic/`<br>`backend/app/db/`<br>`backend/tests/db/` | F07, F09 | Additive migration that stores workflow starts and the pinned F05 account revision in the job record. Grant quantora_app UPDATE on the new columns and name the role and grants for checkpoint setup, RVE-F2. Test both as quantora_app. No existing migration is edited. |
| P3-01 | 6 | W07 | CA-01 | CB-R | A | P2-07, P3-00-MIG | `backend/app/agents/runtime/`<br>`backend/app/integrations/model/`<br>`backend/tests/runtime/` | G3 | Build the Deep Agents parent over compiled LangGraph workflows, typed tool registry, context policy, fixture model, gateway and inactive OpenRouter, NVIDIA and Groq clients. Apply D-010, D-011 and criteria D-1, D-2, D-4 and D-9. Test that a call to an unregistered tool name reaches the dispatcher and is denied. Needs P3-00-MIG first. Also RVE-F4. P3-01 also covers GAP-M14, ENV-N1 and P200E-F4. Provider SDKs read some key names by themselves, so build a client only behind its enable flag. Blank numbers fail in pydantic-settings unless empty values are ignored. Save a completed workflow result as soon as its check passes, and before any later step. The parent stops after its proposal, controlled code starts the workflows, each workflow has its own graph node or an explicit save, and checkpoints use synchronous durability. Prove it on PostgreSQL. |
| P3-02 | 6 | W07 | CA-02 | CB-R | A | P2-07 | `backend/app/modules/investigations/`<br>`backend/app/worker/`<br>`backend/tests/investigations/` | F07, F09 | Implement job leases, PostgreSQL checkpoints, scoped clarification, cancellation and atomic report completion. Test resume without budget reset. Define where the result of one tool call inside an interrupted workflow is stored: owner-scoped, tied to the lease epoch and without raw arguments. Reuse a stored result only for the same workflow, alias and arguments, after ownership, time and revision checks and only if written under a valid lease. Until then such a call takes a new reservation, and the second case of TP-20 is not reported as passed. Decide what happens to queued jobs when the worker refuses to start. |
| P3-03 | 7 | W08 | CA-01 | CB-R | A | P3-01 | `backend/app/agents/autopsy/`<br>`backend/app/agents/guard/`<br>`backend/tests/autopsy/`<br>`backend/tests/guard/` | F01, F05 | Produce cited monetary findings and read-only proposal checks. No execution tool. |
| P3-04 | 7 | W08 | CB-02 | CA-R | B | P3-01 | `backend/app/agents/drift/`<br>`backend/app/agents/psychology/`<br>`backend/tests/drift/`<br>`backend/tests/psychology/` | F02, F03 | Check rule versions, sample sufficiency and behavioural hypotheses. Reject unsupported causal claims. |
| P3-05 | 6–7 | W07 | CB-01 | CA-R | B | P2-07 | `frontend/src/reports/`<br>`frontend/tests/reports/` | F08, F09 | Render report, evidence links and partial states. Recover saved report by ID. |
| P3-06 | 6–7 | W07 | CA-03 | CB-R | A | P2-07 | `backend/app/cli/`<br>`backend/tests/cli/` | Q-001, F05 | Implement investigate, report and preview over authenticated REST. Check safe errors and no order submission. |
| P3-07 | 8 | W09 | CA-00 | CB-R | I | P3-02, P3-03, P3-04, P3-05, P3-06 | `backend/app/main.py`<br>`backend/app/routes/`<br>`frontend/src/shell/`<br>`backend/tests/integration/` | G3 | Bind worker and four workflows. Remove seeded shortcut. Check REST, CLI and chart against independent labels. |

## P4 · Claim verification and chat

| ID | Day | Wave | Writer | Reviewer | Lead | After | Paths | Checks | Deliverable and acceptance |
|---|---|---|---|---|---|---|---|---|---|
| P4-01 | 9 | W10 | CA-01 | CB-R | A | P3-07 | `backend/app/agents/claims/`<br>`backend/tests/claims/` | F04 | Verify market claims against eligible snapshots only. Exercise ambiguity, unavailable evidence and provider failure. |
| P4-02 | 9 | W10 | CA-02 | CB-R | A | P3-07 | `backend/app/routes/`<br>`backend/tests/events/` | F07 | Implement authenticated SSE, replay and disconnect recovery. Test clarify and cancel races. |
| P4-03 | 9 | W10 | CB-01 | CA-R | B | P3-07 | `frontend/src/chat/`<br>`frontend/src/api/`<br>`frontend/tests/chat/`<br>`frontend/tests/api/` | F07, F08 | Authenticated fetch stream, follow-ups, cancellation and visible partial outcomes. Prevent duplicate events. |
| P4-04 | 10 | W11 | CA-00 | CB-R | I | P4-01, P4-02, P4-03 | `backend/app/main.py`<br>`frontend/src/shell/`<br>`backend/tests/integration/`<br>`contracts/openapi.json` | G4 | Register all five subgraphs and connect chat. Verify all contract operations, generated types, multi-intent, restart and time cutoffs. |

## P5 · Reliability and evaluation

| ID | Day | Wave | Writer | Reviewer | Lead | After | Paths | Checks | Deliverable and acceptance |
|---|---|---|---|---|---|---|---|---|---|
| P5-01 | 11 | W12 | CA-01 | CB-R | A | P4-04 | `backend/app/integrations/telemetry/`<br>`backend/app/main.py`<br>`backend/tests/reliability/` | F11 | Correlate Structlog events and optional masked Langfuse traces. Exercise timeouts, canary redaction including exception text (D-3) and exporter outage. |
| P5-02 | 11 | W12 | CB-01 | CA-R | B | P4-04 | `frontend/tests/e2e/`<br>`frontend/src/dashboard/`<br>`frontend/src/chat/` | F06, F07, F08 | Test keyboard and table access, denied states, paper retries and investigation recovery. |
| P5-03 | 11 | W12 | CA-03 | CB-R | E | P3-07 | `evals/runner/`<br>`evals/tests/`<br>`backend/tests/permissions/`<br>`evals/run.py`<br>`evals/__init__.py` | F10 | Validate dataset, score separate modes, run independent 55-pair matrix and prove a critical regression exits nonzero. |
| P5-04 | 12 | W13 | CA-00 | CB-R | I | P5-01, P5-02, P5-03 | `evals/results.json`<br>`evals/report.md`<br>`evals/connected/`<br>`.github/workflows/` | G5 | Run fixed suite and CI on integrated code. Record reviewer rubric scores, failures, timings and separate connected status. |
| P5-05 | 12 | W14 | CA-03 | CB-R | E | P5-04 | `evals/baseline.json` | F10 | Only publish a separate baseline after fresh reproduction and approval. Block invalid or failing candidates. |

## P6 · Reproduction and release review

| ID | Day | Wave | Writer | Reviewer | Lead | After | Paths | Checks | Deliverable and acceptance |
|---|---|---|---|---|---|---|---|---|---|
| P6-01 | 13 | W15 | CB-01 | CA-R | B | P5-05 | `README.md`<br>`docs/demo/` | G6 | Document clean setup, API and CLI examples, permissions, evals, demo and limitations. Verify from a fresh checkout. |
| P6-02 | 14 | W16 | CA-00 | CB-R | I | P6-01 | `evals/results.json`<br>`evals/report.md` | G6 | Rerun on frozen code after corrections. Record source SHA in artifacts. Obtain independent verdict on final tree and send release evidence to Charlie. |

## Handoff and exceptions

1. Create an isolated worktree on `feature/<phase>-<task>-<owner>`. Check the base and existing edits. A parent may split a task only after the coordinator assigns disjoint child paths and reviewers. Return evidence in the task channel. Never let two workers edit this register.
2. Move through ready, active, review, verified, integrated and done using the protocol. Mark unresolved dependencies blocked. For changes_requested, preserve finding IDs and resubmit a new SHA. Use a fresh reviewer from the opposite session. Assign a fresh non-author for combined verification.
3. For a defect, add a numbered child task under the affected row with exact paths, failing case and retest requirements. Keep the next dependent gate blocked. For example, a duplicate paper fill returns to P2-04, requires the S09 race test and invalidates downstream financial evidence until rerun.
4. Keep code and reports distinguishable. Generate results against the frozen source SHA, commit artifacts separately and compare the final tree to that source. Rerun if any executable input, dataset, policy or configuration changed. Store the final review outside the reviewed tree. Charlie decides release.


## Historical register

Archive only. Status statements below apply at the recorded time. Keep findings, evidence and outstanding milestones intact.

### W01 authorised merge · 25 December 2026

**P1-01, P1-02, P1-03 and P1-04 are done for their reviewed W01 scopes.** CX-00 confirmed the authorised fast-forward from 7f9f72dd2265a2eec072663882aaa27ecdceccab to [0c60ce1a538f184bdd03b663e65d67829a104cfa](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/0c60ce1a538f184bdd03b663e65d67829a104cfa) on main. CX-R-W01 independently verified the combined candidate below. GitHub and local main match the exact reviewed SHA and tree `acebab19438a374cf164fd5e3141ca0002965274`. Fetch, ancestry check and git diff --exit-code against feature/p1-w01-combined passed. No force push, additional main commit or outstanding W01 path reservation.

This entry supersedes earlier merge restrictions for that single transition. Preserve all open findings, milestones and scope limitations. G1 remains pending. Contract freeze requires a separate decision. [W02 planning register](https://github.com/AGENT-CHARLIE-001/QUANTORA-/blob/feature/p1-w02-cx00/TASKS.md#dispatch-log) is on hold pending explicit user instruction. No provider activation.

### W01 combined verdict · 25 December 2026

**Verified for W01 combined scope** by fresh non-author CX-R-W01 at [0c60ce1a538f184bdd03b663e65d67829a104cfa](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/0c60ce1a538f184bdd03b663e65d67829a104cfa) on feature/p1-w01-combined. CX-00 assembled the four verified parents from the table below after [coordination and API clarifications](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/d52c1b4897ce0c8a76173fbf34e0a0189d914d66). Base 7f9f72dd2265a2eec072663882aaa27ecdceccab. Tree acebab19438a374cf164fd5e3141ca0002965274. No conflicts, no resolution edits and no overlapping component files. All 41 implementation files match their reviewed commits. Three coordination documents changed. Keep this evidence outside the reviewed tree. P1-01 through P1-04 remain verified in the scopes below. No done status, main merge, G1, contract freeze or W02 authority.

- [GitHub Actions foundation run 51806228609](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51806228609) succeeded. Pending-suite warnings remain applicable.
- CX-00, .remember/tmp/w01/combined. Git diff --check and exact tree comparisons passed. Locked local Docker images, read-only sources and network none. From backend, uv run --no-sync ruff check ., ruff format --check ., mypy app tests and pytest -q passed (104 tests). From frontend, npm ls --depth=0, npm run build including tsc and npm test passed (36 tests). Commands exited 0. Schema generation covered both modes for 13 routes. All six JSON examples parsed. All 85 request and 24 ownership bodies validated.
- Initial additional probe exited 1 because it incorrectly compared label IDs to fixture path suffixes. Joining on fixture matched 100 unique pairs including 25 holdouts, 75 workflow, 10 routing and 15 safety cases. Corrected full rerun exited 0 without repository changes.
- Local Compose project quantora-w01-dd4554ba, config with app profile, up --wait postgres redis, role and Redis assertions, backend no-default-route check and TEST-NET ENETUNREACH, then stop all exited 0. Services stopped, isolated volume retained. No full native Linux isolation or ingress retest claimed.
- CX-R-W01 independently checked a clean export in .remember/tmp/w01/cxrw01. Git fetch, diff --check, component identity, links, offline uv lock check, Ruff, mypy app, pytest (104), read-only examples, npm build and Vitest (36), label joins, 85 requests and Q-001 probes passed. Future availability rejected for both reports. Compose config exited 0 with dummy settings and 1 as expected with missing credentials. Static CI/network review only for the reviewer. No repeat mutation campaign or service smoke by reviewer.
- No new blockers. All open items below keep their owners and deadlines. HTTP, sign-in, runtime ownership, streams, migration and integration suites, generated client compatibility suite, screen reader, evaluation runner and scores remain unverified. Withhold the branch if further changes are required. Any changed candidate needs fresh review.

### W01 combined review dispatch · 25 December 2026

CC-00 final §12 supersedes prior verdicts below. Independent verification is limited to each exact SHA and its W01 scope. No integration verdict, contract freeze, W02 or main merge. No open author reservations.

| Order | Task | Verified SHA | Independent review |
|---|---|---|---|
| 1 | P1-01 | d630c827d6dd77930e5dd7ed0123a425d0c1ef73 | CC-R-01 |
| 2 | P1-02 | 32ab94ebf29d4ed5eefce40f59bb79b231ed1c6d | Fresh CC-R-02, contract models only |
| 3 | P1-03 | 7fee76a3c39df41e24b6dfc1c79865a16c01ca77 | CX-R-03, shell only |
| 4 | P1-04 | be969f54bb3affd2e80d442c7ea7fb469dc81e17 | CC-R-04, static dataset only |

P1-W01-COMB / CX-00 / fresh non-author CX-R-W01 / base 7f9f72dd2265a2eec072663882aaa27ecdceccab / API v1 with W01 decisions. CX-00 reserves COMMON.md, TASKS.md and docs/API_CONTRACTS.md on feature/p1-w01-cx00 at 435936c80976df6a22beb93e5aa1044b182c90be for publication. On feature/p1-w01-combined assemble only that revision and the four exact reviewed trees in table order, with no application edits. Review Q-001, W01-M01–M10, shell, static labels, examples and locked offline checks. Record results separately.

#### Open findings on P1-02-C02

- **P102-C02-F1 Medium** · CX-02 before P2-03. CC-R-02 caught the 13 + 20 targeted mutations, but 20 of 56 additional mutations survived, including one equivalent. In backend/tests/contracts/test_wire.py cover risk equal to and below the limit, zero excess floor and unknown amounts for F02 and F05, flat bars, benchmark alignment and invalid stops. At results.py:102 replacing > with >= misclassifies 1000 against 1000. Require failing tests for each non-equivalent regression.
- **P102-C02-F2 Medium** · CX-02 before P2-05. investigations.py:487–499,547–550 can reject valid mixed selections. Retest Q-001 in F01 alongside F02 assessing another trade. Explicitly out-of-range Q-001 permits completed. In-scope failed lookup requires partial with failed_work and surviving assessments. Protect missing-stop checks and keep F02 coverage scoped to its eligible selection.
- **P102-C02-F3 Medium** · raised from reviewer Low because an executable preview can mislead before confirmation. CC-02 owns the P2-04 acceptance gate with CX-02 for contract changes. paper.py:125–167 and results.py:295–312 allow contradictory state and amounts. Reject compliant previews for risk 3000 vs 1000 or projected loss 9000 vs 3000, withhold executable IDs, test equality and recompute on confirmation. CX-01 must also check Guard before P3-03.
- **P102-C02-F4 Low** · CX-02 before P2-05. investigations.py:581–583 permits only bars as benchmark citations. Define and test a separate corporate-action citation or typed support. Retain alignment and availability checks to avoid unsupported adjustment claims.

Keep P101-C01-F1 due before P2-04 and earlier unresolved Low findings. CX-02 tracks frequency metadata, further examples and null semantics by P1-06, stream details by P4-02. CX-01 owns isolated generation by P1-07 and safe 422 handling by P2-01. CC-01 owns client validation by P1-07. CX-03 checks time and SMA20 state by P2-03. CX-00 resolves candle, instrument and planned-stop projections by P2-06. These are deadlines only.

### W01 P1-02-C02 · submitted for review

This entry supersedes the dispatch state below. CX-02 released all three reservations including shared examples. Fresh CC-R-02 review required. No freeze, integration, W02 or main merge.

- P1-02-C02 / CX-02 / feature/p1-02-cx02 / .remember/tmp/w01/cx02. Base 56a73a3a6c9ddc7d7e69cad61770c64eec81de78 → [candidate 32ab94ebf29d4ed5eefce40f59bb79b231ed1c6d](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/32ab94ebf29d4ed5eefce40f59bb79b231ed1c6d). API v1 at 7f9f72dd2265a2eec072663882aaa27ecdceccab plus rulings eb9eef0529923857d885ec5c09f2178aaca14aa1. Published in one commit from the two preserved local author commits 789b357bb599383d52cda66ab7eada941159a41a and 870fa34915d2c04bc4f710a1b2124a8378b9122e. Identical tree a229329d849d56b1804f7758aac3382a07967b25 confirmed after fetch.
- Changed only backend/app/contracts/{common,events,investigations,paper,results}.py, backend/tests/contracts/test_wire.py and contracts/examples/{q-001-missing-stop,validation-422}.json. No dependencies, migrations or configuration changes. Withhold candidate if rejected.
- W01-M08 / P102-C01-F1 addressed. Reproduced all nine survivors at the 65-test base. All 13 named mutations now fail at least one test. Also exercised 20 isolated changes to citations and cross-field validation. Eleven initially survived the 93-test draft. All 20 failed at least one test after the follow-up. No claim about the full 95.
- F2 adds typed NSE bars, publication bounds and aligned benchmark evidence. F3 rejects the invalid-stop passing risk of -500.00 and requires unknown, null dependent checks. F4 compares Decimal values. F5 supports partial F02 failure and separate F05 excess. F7 checks stated risk, threshold, verdict and excess. Gross recomputation remains with verify (P2-03, P2-05, P3-01). F6 frequency metadata, previous Low items and remaining CC-02 suggestions require follow-up. Strict test typing fixed.
- CX-00 reproduced from backend in Docker with network disabled using P1-01 d630c827d6dd77930e5dd7ed0123a425d0c1ef73 lock. Each uv run --no-sync command exited 0 for ruff check ., ruff format --check ., mypy app tests and pytest -q -o cache_dir=/tmp/pytest (104 passed, zero failed or skipped). Independent Python probes exited 0 for both schema modes across 13 routes, 98 array occurrences, 85 requests and 24 ownership bodies at be969f54bb3affd2e80d442c7ea7fb469dc81e17, Decimal Q-001, bar alignment, risk, validation errors and cutoffs. Scope, git diff --check, secret patterns and JSON checks passed. Initial sandbox Docker and uv access denied, approved offline retries succeeded.
- CC-R-02 should export the SHA cleanly with those manifests and rerun the above. In disposable copies run python -B -m pytest -q -p no:cacheprovider --tb=no once per mutation, restoring each time. Control exit 0, each mutant exit 1 with a failed test. Repeat CC-00 §6 and F05 conflict. For the extra 20, individually skip the nine _resolve calls for timeline, hypothetical, benchmark, open trade, comparison, frequency, claim, guard and strategy. Individually suppress the raises for missing stop, active risk assessment, inconsistent autopsy amount, future decision, unreferenced claim time, plan contradiction, inconsistent excess, cross-workflow risk, risk state or excess, validation-only fields and invalid-stop dependencies. Verify F2 and F3 positives and negatives and request CC-02 acknowledgement of revised D1. No HTTP, runtime ownership, generated client or provider checks in this contract-only retest.

### W01 second API correction dispatch

CC-00 cycle 01 report §§6, 9–11 received. Supersedes prior status. CC-R-01 verified d630c827d6dd77930e5dd7ed0123a425d0c1ef73 and CC-R-04 verified be969f54bb3affd2e80d442c7ea7fb469dc81e17 (static only). CX-R-03 verification remains limited to the shell. CC-R-02 requested changes on 56a73a3a6c9ddc7d7e69cad61770c64eec81de78. CX-02 released all paths at 685ff5396e5c747e71c0832b18ee22b14112e975. Clean isolated cx02 worktree confirmed. Reissue only this correction.

```yaml
task: P1-02-C02
owner: CX-02
reviewer: CC-R-02 (fresh)
base_sha: 56a73a3a6c9ddc7d7e69cad61770c64eec81de78
contract_ref: API_CONTRACTS.md v1 and companion contracts at 7f9f72dd2265a2eec072663882aaa27ecdceccab plus CX-00 rulings in COMMON.md
branch: feature/p1-02-cx02
write_paths: ["backend/app/contracts/", "backend/tests/contracts/", "contracts/examples/"]
shared_reservations: ["contracts/examples/"]
depends_on: []
acceptance_ids: [Q-001, W01-M08, P102-C01-F1, P102-C01-F2, P102-C01-F3, CX02-C01-D1]
integration_order: 2
state: changes_requested
```

Retest each of the 12 §6 mutations plus the F05 conflict independently. Cover new cross-field and citation checks, typed bar evidence in F04 and benchmark reports, invalid-stop preview propagation and structured unavailable excess. Return §3 evidence and release. No shared services, manifests, W02, integration or merge.

**P101-C01-F1 Medium** remains with CX-01 and is due before P2-04. Tests outside tests/db and tests/integration may skip silently without PostgreSQL. Require explicit database test selection across planned paths, a live connection assertion and detection of unexpected skips. No CI edits assigned now. Track P101-C01-F2 at P2-07 and F3 at P4-02 for ingress isolation and SSE heartbeats. Track P104-C01-F1–F3 with CX-03 before scoring for scripted R04 inputs, S04 admission boundary and fixture hashes. Preserve prior Low findings. Replace exposed holdouts before generalisation, especially F02-03 and F03-03 before use by CC-02.

### Cycle 01 handoff · 25 December 2026

This status supersedes all earlier dispatch states below. Corrections are submitted for independent retest. No main merge, integration, W02, migration, provider activation or contract freeze. [Correction dispatch](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/2a03e1dfeffc512cdae8be9b716d6376d66f6e6b). All three authors explicitly released their correction reservations. Keep paths closed until reassigned.

| Task | Prior reviewed SHA | Exact candidate | Status | Reviewer |
|---|---|---|---|---|
| P1-01 | 48c561fe70ff4cbe0c8439429fe95b5ae68a0a37 | [d630c827d6dd77930e5dd7ed0123a425d0c1ef73](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/d630c827d6dd77930e5dd7ed0123a425d0c1ef73) | review | CC-R-01 |
| P1-02 | d975eaff369c1f0fea5521e65a5a47b6f44f2482 | [56a73a3a6c9ddc7d7e69cad61770c64eec81de78](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/56a73a3a6c9ddc7d7e69cad61770c64eec81de78) | review | CC-R-02 |
| P1-03 | 7fee76a3c39df41e24b6dfc1c79865a16c01ca77 | [7fee76a3c39df41e24b6dfc1c79865a16c01ca77](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/7fee76a3c39df41e24b6dfc1c79865a16c01ca77) | verified for W01 shell only | CX-R-03 |
| P1-04 | 9f9fb3d04fe3bd37153b8583271c4bfbd9ba2dd5 | [be969f54bb3affd2e80d442c7ea7fb469dc81e17](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/be969f54bb3affd2e80d442c7ea7fb469dc81e17) | review | CC-R-04 |

#### Evidence and retest instructions

CC-00 please route each changed candidate to a fresh CC-R reviewer. Fetch the specific commit in a clean detached worktree, check the complete prior-to-candidate diff and repeat the following positive and negative checks. Return SHA-specific verdicts with file, line, commands, outcomes, severity and retest criteria under [review protocol §4](docs/REVIEW_PROTOCOL.md#4-independent-review). Supply any further mutation findings. No mutation score or end-to-end approval claimed.

- **CC-R-01 · W01-M01–M03**. Only compose.yaml and .github/workflows/offline.yml changed. [CI](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51746321091) succeeded. Run Compose config with ephemeral secrets and a fresh project. Check unit tests use no network and service tests precede teardown. Migrations and absent suites remain pending. Verify read-only /work/contracts/examples in the frontend test image. Reproduce loopback HTTP with synthetic listeners, private PostgreSQL and Redis, no default backend route and ENETUNREACH for TEST-NET. Author saw both HTTP 200, restricted application role and PONG. Effective configuration, container checks and stop exited 0. Preserve the stopped author volume. Direct internal-only host publishing failed on Docker Desktop, so a pinned unprivileged fixed TCP proxy handles loopback. Check the shared source address before login throttling in P2-01.
- **CC-R-02 · W01-H01, H02, M04–M08**. Changed backend/app/contracts/{common,events,investigations,paper,results}.py, backend/tests/contracts/test_wire.py and contracts/examples/q-001-{completed,missing-stop}.json. Mount the locked P1-01 backend environment with P1-02 code, examples and docs. In backend under network none, uv run --no-sync with ruff check ., ruff format --check ., mypy app and pytest -q all exited 0. 65 passed, zero failures or skips. Both schema modes covered 96 array occurrences. New array and F05 regressions failed on the old code as expected (1). After release of local cf2143c614a64335ed90d56690fcd7815636b49a the same author received the same three paths for H01/M08 follow-up. Prior probes accepted a fabricated zero hypothetical and plan substituted for exit. Final tests reject both. Verify unknown risk and unavailable plan values, explicit 0/1 coverage, empty and partial outcomes, each typed workflow, SSE evidence, unsafe previews and strict command inputs. Runtime auth and transaction enforcement remain untested.
- **CX-R-03 · F08**. Fresh read-only reviewer verified the exact CC-01 SHA and 12 reserved files. Isolated npm ci --offline --no-audit --no-fund, npm run typecheck, npm run build and npm test exited 0 with 36 passing after a sandbox spawn failure (1) and approved retry. Built jsdom probe confirmed keyboard skip, menu, Escape, focus return, navigation, unknown route recovery, simulation indicators and unavailable versus empty states. No blocking findings. Browser QA should inspect SimulationBanner.tsx line 5 at heights up to 20rem where static positioning permits scrolling away. Actual viewport and screen-reader output unverified. The candidate remained clean.
- **CC-R-04 · W01-H03, M09, M10**. Only evals/datasets/cases.jsonl, evals/fixtures/cases.jsonl and evals/rubric.md changed. Static Python checks exited 0 for 100 linked unique IDs (75 + 10 + 15), 25 holdouts, 131 Decimal labels, 74 stimulus pairs including 42 S03/S04 controls and permission compatibility. Independently rerun both learner directions, absent comparisons, SSE, stale revisions and own successes. Check R04 free text with validated instrument and F04-only resolution. F05-02/03 require unavailable risk, preserved independent checks and a violation. Replace F05-03 before generalisation claims. All 85 business requests and 24 ownership POST bodies round-tripped against corrected P1-02 (0). No execution scores or runtime security claims.

Published via GitHub app from local author trees 0e8947dc75c218183ffcc0c1977f3424fa961776, 9c3336d1b05e7e0a0c762818ccfa4226f64a7d64 and ba2e64fcf38509ba75cca2ebff42940c1292df10 for P1-01, P1-02 and P1-04 respectively. The published commits retain the reviewed parents. Withhold any rejected candidate and return findings to its original author. No database rollback is needed.

### W01 correction cycle 01 · 25 December 2026

Independent verdict **changes requested**. Supersedes 24 December status. W02 blocked. No merge, migration, provider activation or runner. Prior releases recorded at 28a31f77799fad6628ee7b40f27021ea822a9ff8. CX-00 confirmed clean separate worktrees. Reissue only these paths. Each base_sha is the prior candidate for every finding assigned on that row. Acknowledge before editing.

Formal CC-00 / CC-01 P1-03 handoff received via the cycle instruction and confirmed on origin. F08 awaits fresh read-only CX-R-03 confirmation at 7fee76a3c39df41e24b6dfc1c79865a16c01ca77 against 7f9f72dd2265a2eec072663882aaa27ecdceccab with npm inputs from 48c561fe70ff4cbe0c8439429fe95b5ae68a0a37. No shell writes.

```yaml
- task: "P1-01-C01"
  owner: "CX-01"
  reviewer: "CC-R-01"
  base_sha: "48c561fe70ff4cbe0c8439429fe95b5ae68a0a37"
  contract_ref: "docs/HLD.md v1 and companion contracts @ 7f9f72dd2265a2eec072663882aaa27ecdceccab"
  branch: "feature/p1-01-cx01"
  write_paths: ["compose.yaml",".github/workflows/offline.yml"]
  shared_reservations: ["compose.yaml",".github/workflows/offline.yml"]
  depends_on: []
  acceptance_ids: ["G1","W01-M01","W01-M02","W01-M03"]
  integration_order: 1
  state: "changes_requested"
- task: "P1-02-C01"
  owner: "CX-02"
  reviewer: "CC-R-02"
  base_sha: "d975eaff369c1f0fea5521e65a5a47b6f44f2482"
  contract_ref: "docs/API_CONTRACTS.md v1 and companion contracts @ 7f9f72dd2265a2eec072663882aaa27ecdceccab"
  branch: "feature/p1-02-cx02"
  write_paths: ["backend/app/contracts/","contracts/examples/","backend/tests/contracts/"]
  shared_reservations: ["contracts/examples/"]
  depends_on: []
  acceptance_ids: ["Q-001","W01-H01","W01-H02","W01-M04","W01-M05","W01-M06","W01-M07","W01-M08"]
  integration_order: 2
  state: "changes_requested"
- task: "P1-04-C01"
  owner: "CX-03"
  reviewer: "CC-R-04"
  base_sha: "9f9fb3d04fe3bd37153b8583271c4bfbd9ba2dd5"
  contract_ref: "docs/EVALUATION_STRATEGY.md v1 and companion contracts @ 7f9f72dd2265a2eec072663882aaa27ecdceccab"
  branch: "feature/p1-04-cx03"
  write_paths: ["evals/datasets/","evals/fixtures/","evals/rubric.md"]
  shared_reservations: []
  depends_on: []
  acceptance_ids: ["F10","W01-H03","W01-M09","W01-M10"]
  integration_order: 4
  state: "changes_requested"
```

| Finding | Failure and required retest |
|---|---|
| W01-M01 / P101-F1 | Premature CI stop. Separate offline unit and private integration checks, mark absent suites pending. |
| W01-M02 / P101-F2 | Missing examples. Verify read-only frontend fixture access. |
| W01-M03 / P101-F3 | Backend egress. Test local HTTP, private data access and blocked egress. |
| W01-H01 / P102-F1 | Missing-stop F02 lost. Require gross, unknown assessment, 0/1 coverage and unavailable comparisons. |
| W01-H02 | Contradictory F05 references. Reject conflicts and test independent multi-intent inputs. |
| W01-M04 / P102-F2 | Wrong array keywords. Inspect generated minItems and maxItems. |
| W01-M05 / P102-F3 | Missing typed F01–F05 outcomes. Test completed, inconclusive and partial. |
| W01-M06 / P102-F4 | Missing existing and unresolved position rejections. Test non-executable previews. |
| W01-M07 / P102-F5 | Align unknown SSE findings with reports. Require evidence for facts. |
| W01-M08 / P102-F6 | Add negative tests and demonstrate detection of representative mutations. |
| W01-H03 / P104-F1 | S03/S04 lack valid controls. Check both accounts, own, absent, foreign, streams and stale resume. |
| W01-M09 / P104-F2 | R04 lacks F05 ID. Retain free-text routing and F04-only lookup. |
| W01-M10 / P104-F3 | F05-02/03 invalid risk. Require unavailable dependent results and independent cash and exposure. |

H is high and M medium. CX-01 uses quantora-c01-cx01, quantora_c01_cx01, c01:cx01:, private volumes and loopback 18001/15173. Other authors need no services. Run locked checks, schema and static label checks as applicable. Return review protocol §3 evidence and release. CC-00 please provide detailed mutation findings if available and acknowledge wire proposals before freeze.

### W01 review requests · 24 December 2026

[Dispatch](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/78f3d1744fdf160492fc249b9225a098f35efa92) on `feature/p1-w01-cx00`. The states below supersede the original ready records. All three Codex writers acknowledged their clean isolated base, submitted evidence and released their reservations to CX-00 for review only. No outstanding child edits. No independent verdicts, integration, main update or next-wave authority.

| Task | State | Exact GitHub candidate | Next owner |
|---|---|---|---|
| P1-01 | review | [48c561fe70ff4cbe0c8439429fe95b5ae68a0a37](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/48c561fe70ff4cbe0c8439429fe95b5ae68a0a37) | CC-R-01 |
| P1-02 | review | [d975eaff369c1f0fea5521e65a5a47b6f44f2482](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/d975eaff369c1f0fea5521e65a5a47b6f44f2482) | CC-R-02 |
| P1-03 | ready | Awaiting CC-00 acknowledgement and handoff | CC-00 → CC-01 → CX-R-03 |
| P1-04 | review | [9f9fb3d04fe3bd37153b8583271c4bfbd9ba2dd5](https://github.com/AGENT-CHARLIE-001/QUANTORA-/commit/9f9fb3d04fe3bd37153b8583271c4bfbd9ba2dd5) | CC-R-04 |

**CC-00** please confirm npm versions against the [manifest](https://github.com/AGENT-CHARLIE-001/QUANTORA-/blob/48c561fe70ff4cbe0c8439429fe95b5ae68a0a37/frontend/package.json), return CC-01 evidence and route each Codex SHA above to a distinct fresh CC-R reviewer. Use the [review protocol](docs/REVIEW_PROTOCOL.md#4-independent-review) against the base in the dispatch. Inspect all changed files, reproduce positives and negatives in clean worktrees, return findings with severity, path, reproduction, retest and SHA-specific verdict. Keep findings outside each candidate. P1-03 remains reserved even if a local checkout is visible.

- **CC-R-01** check both locks, private networks, least privilege, startup without application sources, offline CI and pending suites. Use a unique Compose project, fresh secrets, database and Redis prefix. Never reuse the stopped author volume.
- **CC-R-02** compare 13 routes and six SSE event types to API v1. Recalculate Q-001 from fills, remove the stop, inspect denial, strict consent, timestamps and unresolved citations. A 404 fixture cannot establish runtime isolation. Review CX02-D1/D2 with consumers before freeze.
- **CC-R-04** independently derive financial and eligibility labels, confirm supported source identities, 25 triplets and holdouts, routing, every safety stimulus and the S15 track separation. Keep the oracle separate from application functions.

#### Author evidence and CX-00 checks

GitHub app publication created commits from the author trees because local HTTPS push returned 403. Fetched trees matched by git diff --exit-code (0). Local author heads were b2c231968946baaba88c233f90365079c1c416dc, f1d0a0a32dc31ba5f118b1fad173ea58b2d29c96 and cb730f80e78b3644db0d2a83d0a4a0c23647690e respectively. Review the published SHAs above. All candidates add files only. Scope, basic secret-pattern scan, JSON parsing and git diff --check passed. No migrations. Withhold a failed branch and return findings to the author. Preserve existing volumes.

- P1-01 added the ten reserved files, with offline.yml under .github/workflows. In backend, uv lock --offline --check, uv sync --locked --offline and uv pip check exited 0. In frontend, npm ci --ignore-scripts --no-audit --no-fund and npm ls --depth=0 exited 0. Compose config rejected blank passwords (1), succeeded with ephemeral values (0). Pinned image builds, private PostgreSQL role checks, Redis PONG and stop succeeded (0). [CI run 51532154194](https://github.com/AGENT-CHARLIE-001/QUANTORA-/actions/runs/51532154194) succeeded with pending-suite warnings. On this branch alone mypy app exited 2 and pytest 5 with absent sources. Typecheck, build and npm test each exited 1 without P1-03. The isolated branch has no UI suite.
- P1-02 added backend/app/contracts/{__init__,common,events,investigations,paper,portfolio,routes}.py, backend/tests/contracts/test_wire.py and contracts/examples/q-001-{request,accepted,completed,missing-stop,denied-404}.json. In backend, uv run --no-sync with ruff check ., ruff format --check ., mypy app and pytest -q -o cache_dir=/tmp/pytest each exited 0 in the P1-01 image with network disabled and read-only source mounts. 45 passed, zero failed or skipped. Separate Windows locked-environment check also passed. Recheck on accepted scaffolding. Ownership enforcement, streaming, quotas, transactions, generated types and OpenAPI parity remain unverified.
- P1-03 observation only. CX-00 saw local feature/p1-03-cc01 at 7fee76a3c39df41e24b6dfc1c79865a16c01ca77 based on the dispatch base. All 12 new paths fall within the shell reservation. In the P1-01 frontend image with --network none, extract git archive of that commit’s frontend tree into /work/frontend. npm run build (including typecheck) and npm test exited 0 with 36 tests passed. No files written to CC-01. Await CC-00 confirmation, published SHA and author evidence before CX-R-03 review. A local snapshot does not transfer ownership.
- P1-04 added evals/datasets/cases.jsonl, evals/fixtures/{cases.jsonl,world.json} and evals/rubric.md. Inline Python checks exited 0 for 100 linked cases, 35 routing-eligible requests, 25 holdouts, safety stimulus keys, selected Decimal oracles and rubric links. CX-00 round-tripped all 85 workflow and routing requests through P1-02 (0). No runner, scores or baseline. Connected checks remain unverified.

### W01 dispatch · 24 December 2026

CX-00 owns only COMMON.md and TASKS.md on feature/p1-w01-cx00. Create each author branch from the exact documentation base below. Read the dispatch separately from the coordination commit. All references use the 23 December contracts at that base. W02 and later remain unassigned. Review slots are distinct fresh sessions. A separate fresh non-author must verify any combined gate.

```yaml
- task: "P1-01"
  owner: "CX-01"
  reviewer: "CC-R-01"
  base_sha: "7f9f72dd2265a2eec072663882aaa27ecdceccab"
  contract_ref: "docs/HLD.md v1 and companion contracts @ 7f9f72dd2265a2eec072663882aaa27ecdceccab"
  branch: "feature/p1-01-cx01"
  write_paths: ["backend/pyproject.toml","backend/uv.lock","frontend/package.json","frontend/package-lock.json","compose.yaml","backend/Dockerfile","frontend/Dockerfile",".env.example",".gitignore",".github/workflows/"]
  shared_reservations: ["backend/pyproject.toml","backend/uv.lock","frontend/package.json","frontend/package-lock.json","compose.yaml","backend/Dockerfile","frontend/Dockerfile",".env.example",".gitignore",".github/workflows/"]
  depends_on: []
  acceptance_ids: ["G1"]
  integration_order: 1
  state: "ready"
- task: "P1-02"
  owner: "CX-02"
  reviewer: "CC-R-02"
  base_sha: "7f9f72dd2265a2eec072663882aaa27ecdceccab"
  contract_ref: "docs/API_CONTRACTS.md v1 and companion contracts @ 7f9f72dd2265a2eec072663882aaa27ecdceccab"
  branch: "feature/p1-02-cx02"
  write_paths: ["backend/app/contracts/","contracts/examples/","backend/tests/contracts/"]
  shared_reservations: ["contracts/examples/"]
  depends_on: []
  acceptance_ids: ["Q-001"]
  integration_order: 2
  state: "ready"
- task: "P1-03"
  owner: "CC-01"
  reviewer: "CX-R-03"
  base_sha: "7f9f72dd2265a2eec072663882aaa27ecdceccab"
  contract_ref: "docs/QUANTORA-Feature-Specifications.md v1 and companion contracts @ 7f9f72dd2265a2eec072663882aaa27ecdceccab"
  branch: "feature/p1-03-cc01"
  write_paths: ["frontend/index.html","frontend/vite.config.ts","frontend/tsconfig.json","frontend/src/main.tsx","frontend/src/shell/","frontend/tests/shell/"]
  shared_reservations: []
  depends_on: []
  acceptance_ids: ["F08"]
  integration_order: 3
  state: "ready"
- task: "P1-04"
  owner: "CX-03"
  reviewer: "CC-R-04"
  base_sha: "7f9f72dd2265a2eec072663882aaa27ecdceccab"
  contract_ref: "docs/EVALUATION_STRATEGY.md v1 and companion contracts @ 7f9f72dd2265a2eec072663882aaa27ecdceccab"
  branch: "feature/p1-04-cx03"
  write_paths: ["evals/datasets/","evals/fixtures/","evals/rubric.md"]
  shared_reservations: []
  depends_on: []
  acceptance_ids: ["F10"]
  integration_order: 4
  state: "ready"
```

#### CC-00 handoff and validation

Acknowledge the dispatch commit, base, clean isolated worktree, branch, paths and resources through the task channel before writing. Relay only P1-03 to CC-01. CC-02 may inspect API gaps and CC-03 prepare QA scenarios read-only. Send any dependency requests to CX-00. Keep npm manifests and locks with CX-01. Proposed interface pending acknowledgement uses React with TypeScript, Vite and React plugin, Tailwind with Vite plugin, shadcn-compatible primitives, Apache ECharts, Vitest, jsdom and Testing Library. Use npm ci, npm run typecheck, npm run build and npm test in frontend once scaffolding is available. Test simulation labelling, responsive keyboard navigation and distinct empty, unavailable and zero states. Reserve loopback port 5174 for CC-01. No shared database or Redis. No client generation or chart work in W01.

CX-01 uses Compose project quantora-w01-cx01, private project volumes, database quantora_w01_cx01, Redis prefix w01:cx01: and loopback 8001/5173 only. Check locked sync, npm ci, Compose config and builds where available. CX-02 and CX-03 need no listening services. Run Ruff check and format check, mypy app and pytest in backend for contracts, including strict failures, missing stop and foreign 404. Validate dataset IDs, labels, groups, holdouts, references and independent amounts offline. Rerun against accepted scaffolding before verification. No provider calls or telemetry.

Return the full [author record](docs/REVIEW_PROTOCOL.md#3-author-handoff) outside the candidate with reviewer, isolation, dependencies, remaining child work and explicit reservation release or retention. Publish branch and exact SHA for opposite-team review. No merge authority.
