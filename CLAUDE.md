# QUANTORA · Claude Code session entry point

**26 December 2026 · W02 only.** Verify your role from Charlie’s prompt. Read the current [dispatch](TASKS.md#dispatch-log), [shared context](COMMON.md), [review protocol](docs/REVIEW_PROTOCOL.md) and [execution plan](docs/SUBAGENT_EXECUTION_PLAN.md) on `docs/claude-w02-handoff`. Read relevant design and feature sections at the pinned code base. The archive preserves history. Earlier staffing instructions and holds have been replaced.

## Bootstrap in either checkout

1. Check the remote points to AGENT-CHARLIE-001/QUANTORA-. Run `git status --short --branch`, `git worktree list` and `git fetch origin`. Preserve existing changes. Use `git rev-parse origin/docs/claude-w02-handoff` to identify the coordination revision. Check intervening commits for later assignments.
2. The code baseline is `0c60ce1a538f184bdd03b663e65d67829a104cfa`. Compare origin/main and the assigned remote feature tip to this SHA before first use. If the feature tip has advanced, inspect its history and confirm continuity with CA-00 before writing. Never reset or force-push.
3. Keep coordination in its own checkout. Read instructions with `git show <handoff-sha>:TASKS.md` and the same syntax for other documents. Give each writer the exact dispatch record and pinned coordination revision. W01 instructions on old feature snapshots cannot assign new work.
4. From a clean parent checkout create a distinct worktree per writer, for example `git worktree add --track -b feature/p1-05-ca01 ../w02-ca01 origin/feature/p1-05-ca01` for the first CA-01 checkout only. Reuse an existing assigned worktree after verifying it. Isolate Compose projects, ports, credentials, volumes, PostgreSQL databases and Redis prefixes.

## Session A · CA-00 · New session

Own shared status only on the coordination branch. Launch CA-01 for P1-05 and CA-02 for P1-06 concurrently in their own worktrees. CA-01 alone writes migrations. CA-02 exports existing contracts. No changes to wire models or dependency locks. Session B runs P1-08 in parallel. Assign fresh CA-R-08 after its candidate arrives.

## Session B · CB-00 · Existing frontend session

W01 frontend work is closed. Launch CB-02 for P1-08 only, with networking disabled and synthetic inputs. Report checkout acknowledgement and candidate SHA to CA-00 through Charlie. Assign fresh CB-R-05 and CB-R-06 independently as each candidate arrives. Do not begin P1-07.

## Completion

Use the checks and handoff in the register. Publish only your assigned feature branch after inspecting the diff. Include exact SHA, paths, commands and exit codes, failures, skipped checks, risks, rollback and path release. Do not edit another worker’s branch. No merge, provider calls, credentials in logs, contract freeze or W03. A fresh reviewer verifies combined behaviour later.

## Client implementation when assigned

- Use React, TypeScript, Vite, shadcn/ui, Tailwind and Apache ECharts. Follow the [API contracts](docs/API_CONTRACTS.md). Preserve decimal strings in the client contract. Convert for plotting only. Use server-calculated monetary results in labels, accessible tables and reports.
- Consume the agreed fixture revision. Surface mismatches to the contract owner with the failing example. Do not invent a response field, silently change a unit or implement backend business rules to bypass an integration issue.
- Keep simulation, source and observation time visible. Distinguish unavailable, zero, empty, stale, partial and denied states. Map candle values in open, close, low, high order and link chart markers to evidence. Render untrusted content as text.
- Use authenticated fetch for SSE. Never put tokens in URLs or persistent browser storage. Reconnect by event ID and deduplicate updates. Closing a stream does not cancel an investigation. A chat action cannot submit a paper order.
- Run repository-defined type checks, build and relevant tests. Verify Q-001 against the signed amounts in COMMON.md, including keyboard-accessible alternatives and missing evidence. Report missing scripts or unexecuted checks honestly.
