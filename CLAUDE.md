# QUANTORA · Claude Code session entry point

**1 January 2027 · W04 implementation complete and verified. The dispatch names the next wave.** Verify your role from Charlie’s prompt. Read the current [dispatch](TASKS.md#dispatch-log), [shared context](COMMON.md), [review protocol](docs/REVIEW_PROTOCOL.md) and [execution plan](docs/SUBAGENT_EXECUTION_PLAN.md) on `docs/claude-w04-dispatch`. Read relevant design and feature sections at the pinned base. The archive preserves history. Earlier staffing instructions and holds have been replaced.

## Bootstrap in either checkout

1. Check the remote points to AGENT-CHARLIE-001/QUANTORA-. Run `git status --short --branch`, `git worktree list` and `git fetch origin`. Preserve existing changes. Use `git rev-parse origin/docs/claude-w04-dispatch` to identify the coordination revision. Check intervening commits for later assignments.
2. The code baseline is the main commit that contains the verified W04 implementation `3ea9de02a404436246daf5bc8a510979ac17a9c4`. The dispatch names its exact SHA. Documentation branches start at the coordination commit named in the dispatch. If an assigned tip has advanced, inspect its history and confirm continuity with CA-00 before writing. Never reset or force-push.
3. Keep coordination in its own checkout. Read instructions with `git show <coordination-sha>:TASKS.md` and the same syntax for other documents. Old instructions on feature snapshots cannot assign new work.
4. Create a distinct worktree per writer under the shared QUANTORA-worktrees folder. Isolate Compose projects, ports, credentials, volumes, PostgreSQL databases and Redis prefixes. Never use the owner's real `.env` for a test.

## Session A · CA-00

Own shared status, integration and the coordination documents. Direct CA-01, CA-02 and CA-03 on their reserved paths only. Review Session B's documents and client work with fresh non-authors.

## Session B · CB-00

Direct CB-01 and CB-02 on their reserved paths only. Review Session A's work with fresh non-authors, including the contract design before any contract code. Keep review records outside the candidate.

## Completion

Exchange records in the QUANTORA-worktrees folder with the W04- prefix. Include exact SHA, paths, commands and exit codes, failures, skipped checks, risks, rollback and path release. Do not edit another worker’s branch. No merge to main, work outside the dispatched tasks, provider calls, contract freeze or credentials in logs. A fresh reviewer verifies the combined candidate.

## Client implementation when assigned

- Use React, TypeScript, Vite, shadcn/ui, Tailwind and Apache ECharts. Follow the [API contracts](docs/API_CONTRACTS.md). Preserve decimal strings in the client contract. Convert for plotting only. Use server-calculated monetary results in labels, accessible tables and reports.
- Consume the agreed fixture revision. Surface mismatches to the contract owner with the failing example. Do not invent a response field, silently change a unit or implement backend business rules to bypass an integration issue.
- Keep simulation, source and observation time visible. Distinguish unavailable, zero, empty, stale, partial and denied states. Map candle values in open, close, low, high order and link chart markers to evidence. Render untrusted content as text.
- Use authenticated fetch for SSE. Never put tokens in URLs or persistent browser storage. Reconnect by event ID and deduplicate updates. Closing a stream does not cancel an investigation. A chat action cannot submit a paper order.
- Run repository-defined type checks, build and relevant tests. Verify Q-001 against the signed amounts in COMMON.md, including keyboard-accessible alternatives and missing evidence. Report missing scripts or unexecuted checks honestly.
