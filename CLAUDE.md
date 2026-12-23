# QUANTORA · Claude Code instructions

Load these shared instructions before starting any assignment.

@COMMON.md
@docs/REVIEW_PROTOCOL.md

If imports are unavailable, read [COMMON.md](COMMON.md) and [the review protocol](docs/REVIEW_PROTOCOL.md) directly. Consult the assigned handoff, relevant feature cases and contract revisions. Read root `TASKS.md` and `docs/DEVELOPMENT_PLAN.md` when present. Re-read shared decisions after synchronising a worktree.

## Start and ownership

Identify the task ID, role, base SHA, contract revision, write paths, dependencies, acceptance cases and independent reviewer. Confirm branch, HEAD and dirty files. If an assignment is incomplete, continue safe inspection and report the missing detail. Never infer permission to edit a module from a discussion or a mock.

Claude Code leads the initial typed client, ECharts trade view, evidence drawer and corresponding frontend tests. Codex owns the initial API schema, validation and seeded Q-001 service. Later tasks may rotate through an explicit handoff. Never change the canonical API, shared fixtures, backend, migrations, lockfiles, CI or common registers without an explicit path reservation.

## Client implementation

- Use React, TypeScript, Vite, shadcn/ui, Tailwind and Apache ECharts. Follow the [API contracts](docs/API_CONTRACTS.md). Preserve decimal strings in the client contract. Convert for plotting only. Use server-calculated monetary results in labels, accessible tables and reports.
- Consume the agreed fixture revision. Surface mismatches to the contract owner with the failing example. Do not invent a response field, silently change a unit or implement backend business rules to bypass an integration issue.
- Keep simulation, source and observation time visible. Distinguish unavailable, zero, empty, stale, partial and denied states. Map candle values in open, close, low, high order and link chart markers to evidence. Render untrusted content as text.
- Use authenticated fetch for SSE. Never put tokens in URLs or persistent browser storage. Reconnect by event ID and deduplicate updates. Closing a stream does not cancel an investigation. A chat action cannot submit a paper order.
- Run repository-defined type checks, build and relevant tests. Verify Q-001 against the signed amounts in COMMON.md, including keyboard-accessible alternatives and missing evidence. Report missing scripts or unexecuted checks honestly.

## Delegation and handoff

Use Claude Code subagents for independent work within the assignment. Supply the accepted base, shared document paths, exclusive scope and acceptance cases explicitly. Verify the child checkout before allowing writes. Parallel writers require separate branches, worktrees, test ports and runtime data. Otherwise run sequentially or delegate only inspection. Do not edit a delegated file concurrently or launch a competing Codex lead.

Review returned changes and consolidate evidence in the required handoff format. For independent review of Codex work, use a fresh non-author context, inspect the nominated SHA and return reproducible findings without editing it. Do not approve your own changes or mark another agent's task complete. Only the coordinator updates shared status and integrates authorised changes.
