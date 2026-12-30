# QUANTORA · Fourteen-day development plan

**Planning baseline · 23 December 2026** · W01 merged at 0c60ce1. W02 merged at 7b2cb68 and W03 at 11a630d. Phase 1 closed on 29 December 2026 as foundation complete, with the contract still a draft (D-009). Day numbers are relative to kickoff. These are targets. Track actual assignments and evidence in [TASKS.md](../TASKS.md). The [PRD](QUANTORA-PRD.md) defines scope and [COMMON.md](../COMMON.md) identifies which contract governs each decision.

## What the first reviewer should see

Sign in locally, open the seeded Q-001 investigation and select each figure in the ECharts view. The evidence drawer must point to the same records as the API. The reviewer can reproduce every amount from the [feature example](QUANTORA-Feature-Specifications.md) without trusting a model or using brokerage credentials.

| Finding | Independent calculation in INR | Evidence |
|---|---|---|
| Gross P&L | 100 × (1,455 − 1,500) = −4,500 | E1, E2 |
| Planned risk | 100 × (1,500 − 1,480) = 2,000 | E1, E3 |
| Excess over the entry limit | 2,000 − 1,000 = 1,000 | E1, E3 |
| Realised loss beyond the plan | 4,500 − 2,000 = 2,500 | E1, E2, E3 |

Repeat without the stop. Gross P&L survives, and the missing plan cannot be treated as zero. Request the original case from a second account and expect 404 with no evidence disclosure. Repeat through the CLI when available. A fixture demonstrates interface agreement. The later graph run must independently produce the same findings.

## Delivery sequence

Each row ends with a review of the combined candidate. Day ranges assume parallel capacity. A missed exit check delays dependent work. Independent tasks may continue within their reservations.

| Phase | Day | Work to combine | Observable exit check |
|---|---|---|---|
| P1 | 1 | W01 completed infrastructure, versioned examples, shell and independent labels | Merged. Review evidence is in the register |
| P1 | 2 | W02 and W03 completed migrations, seed, OpenAPI, offline probes and the typed client | G1 closed under D-009. Contract 1.0.0-draft.5, not frozen. Provider adapters unverified |
| P2 prep | — | FastAPI 0.170.1, Deep Agents 0.7.58, revised architecture and provider documents, dashboard market contract, fixtures and client types | One combined candidate passes every gate and independent review. Charlie decides on integration and W04 |
| P2 | 3 | Add authenticated ownership, market snapshots, risk functions and paper ledger | Denied access produces no business read. Replay pins clock and price basis |
| P2 | 4 | Wire seeded investigation reads and paper commands. Render the chart and evidence drawer | API and UI agree on Q-001 including the missing-stop variant |
| P2 | 5 | Exercise the combined service, simulator and dashboard | G2 · Foreign account denied, one paper round trip and identical retry produce one financial effect |
| P3 | 6 | Add graph state, permission registry, context selection and persistent job transitions | A denied call stops before adapter access. Restart preserves consumed budgets |
| P3 | 7 | Implement F01 and F05 alongside F02 and F03. Add report components and CLI | Boundary tests distinguish numeric findings, missing inputs and hypotheses |
| P3 | 8 | Replace the seeded response path with graph execution using fixture tools | G3 · Q-001 agrees across REST, CLI and UI. TradeGuard cannot submit orders |
| P4 | 9 | Add F04, stream recovery, chat follow-ups and failure handling | Claims use only permitted market evidence. A disconnected reader can recover state |
| P4 | 10 | Integrate F01–F08 and durable reports, exercise multi-intent requests | G4 · Clarify, resume, cancel and restart work. Later evidence cannot change an earlier investigation |
| P5 | 11 | Exercise timeouts, logging, redaction, permission checks, UI accessibility and negative paths | Trace IDs correlate without exporting sensitive input. Rejected cases appear in reports |
| P5 | 12 | Run offline suite and independent rubric review. Record eligible connected runs separately | G5 · Reproducible candidate results, failures by ID and independently reviewed baseline decision |
| P6 | 13 | Fix blockers in scoped follow-up tasks. Rehearse clean install, demo and recovery | Another reviewer can follow the README without private credentials. Recheck changed cases and consumers |
| P6 | 14 | Freeze candidate, rerun gates and publish evidence for Charlie | G6 · Independent verdict names exact commit, limitations and release decision owner |

## How parallel work joins

1. The coordinator pins a full commit and delegates paths using the [review protocol](REVIEW_PROTOCOL.md). Session A publishes the [API contract](API_CONTRACTS.md) examples once. Session B can build the layout immediately and generate client types after the examples are reviewed. A requested wire change goes back to the contract owner.
2. Use one branch and worktree per writer. Give each a distinct Compose project, host ports, PostgreSQL database, Redis prefix and volumes. One migration owner checks the [schema](DATABASE_SCHEMA.md) and current head before each revision. Shared manifests and matching locks move together.
3. Combine verified dependencies on an integration branch. Recheck generated types, migrations and affected workflows after a contract revision. Preserve the last verified commit if a check fails. Return the failing case, observed result and candidate SHA to its owner.
4. A fresh non-author reviews the combined diff and reruns the exit check. Record evidence outside the candidate. After authorised merge, record the resulting main SHA. A changed candidate needs a new verdict for the affected checks.

## Release evidence

- Run the real graph offline with synthetic fixtures and external calls blocked. Cover 15 cases for each of F01–F05, 10 routing cases and 15 critical cases. Test the 55 tool-permission pairs separately and exercise F06–F11. Keep all 100 labelled cases in the report.
- Apply the [evaluation strategy](EVALUATION_STRATEGY.md) to each applicable track. Require 100% financial and schema accuracy, at least 95% routing, 90% tool selection and 90% evidence support. No critical violation may pass. Review at least two reports per workflow, each scoring at least 20/25.
- Preserve results and a readable failure report even on failure. A first run is a candidate baseline. Require independent reproduction before accepting it in a separate change. Demonstrate the gate with a deliberately failing isolated test, then restore the unchanged reference.
- Keep connected model evaluation, adapter probes and offline results separate. Begin permitted provider smoke tests with synthetic inputs, schema validation and read-only tool selection. Record missing access as unverified. No secrets in CI, live orders, personal portfolios or paid provisioning.
- If time slips, defer dedicated F09–F11 screens and extra adapters first. Retain durable reports, evaluation artifacts, trace correlation and every mandatory safety check. Escalate remaining gaps to Charlie with their impact before describing readiness.

**Handoff package** — README with setup, configuration, permissions, CLI and curl examples, evaluation instructions, limitations and hardening steps. Include the exact tested SHA, results, baseline status, clean-install evidence and a short demo covering a successful investigation, insufficient evidence and a denied action.
