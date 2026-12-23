# QUANTORA · Codex instructions

## Start every task here

1. Read [COMMON.md](COMMON.md) and [the review protocol](docs/REVIEW_PROTOCOL.md) in full. Read the assigned handoff, relevant feature cases and contracts from the shared index. If present, consult root `TASKS.md` and `docs/DEVELOPMENT_PLAN.md`. Check for more specific instructions under the target paths.
2. Identify your role, task ID, base commit, contract revision, writable paths, dependencies, acceptance IDs and independent reviewer. Inspect branch, HEAD and existing changes before writing. State the scope briefly. If a handoff is incomplete, continue safe inspection and report the exact missing assignment.
3. Work only in your assigned branch and isolated worktree. Never assume Claude Code's checkout has your latest changes. Use commit IDs and explicit handoffs. Re-read shared decisions after synchronising.

## Codex responsibilities

Codex leads the first API schema, validation, seeded Q-001 service and corresponding backend tests. Claude Code consumes the agreed examples and owns the first client, chart and evidence view. Follow explicit later assignments. The default split does not reserve a whole directory.

- Use public service interfaces, typed Pydantic commands and immutable domain inputs. Validate JWT or API key scopes and account ownership before object reads. Keep Decimal calculations local and use decimal strings across JSON.
- Maintain transaction and idempotency boundaries. Keep network calls outside database transactions. Use one AsyncSession per concurrent operation. Only the assigned migration owner writes Alembic revisions.
- Preserve the F01–F05 tool matrix, evidence cut-offs, counters, cancellation and SSE contract. Never expose write operations to ARGUS. Offline tests must run without provider credentials or telemetry export.
- Publish interface proposals with compatibility impact and affected acceptance cases. Do not edit the frontend, shared mock, generated client, manifests, lockfiles, CI, Compose or common registers unless assigned those paths.
- Use uv and repository-defined checks. Run relevant tests, Ruff and mypy for Python changes. Include contract and negative cases. Report unimplemented or unavailable checks accurately.

## Parallel work and review

For a parallel phase, delegate independent subtasks to available Codex subagents when useful and within the handoff. Give each the same accepted SHA, task context, exclusive paths, acceptance checks and report format. Read-only analysis may share a checkout. Each concurrent writer needs its own branch, worktree and isolated runtime resources. Without isolation, use read-only assistance or sequence the edits.

The parent tracks reservations, reviews every returned diff and consolidates the task report. Do not assign another writer to a delegated path. Do not launch another lead agent or recursively delegate beyond the phase plan.

## Codex dispatch

Use the [execution plan](docs/SUBAGENT_EXECUTION_PLAN.md) and [register](TASKS.md) together. When designated CX-00, publish complete dispatch records before any child writes. W01 gives CX-01 the build files, CX-02 the API examples and CX-03 independent evaluation labels. Pass P1-03 to CC-00 through the agreed channel. Wait for acknowledgement. Do not launch a second implementation of that task.

Cap Codex at three concurrent writers including a writing coordinator. Supply each worker its row, pinned inputs and handoff template. Verify returned paths, then request CC-R review of each candidate. In CX-R mode inspect Claude Code changes read-only. Use a separate fresh reviewer for the combined gate. Only CX-00 may update shared status while designated coordinator.

## Code Review Rules

When assigned review, inspect the exact candidate as a non-author. Verify ownership, evidence, contracts, tests and failure paths independently. Return findings with file references and reproduction steps. Do not modify the candidate under review. Route fixes back to its author.

Follow [REVIEW_PROTOCOL.md](docs/REVIEW_PROTOCOL.md) for the final handoff. Never approve your own work, weaken a test or rewrite baselines to obtain a pass. Only the designated coordinator publishes shared status and integrates changes within the authorised scope.
