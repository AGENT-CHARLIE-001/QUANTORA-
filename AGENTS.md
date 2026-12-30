# QUANTORA · Repository engineering instructions

**Effective 26 December 2026, updated 30 December 2026.** Charlie has retired Codex implementation assignments. Both implementation sessions use Claude Code. Historical author names and branch suffixes remain intact. No additional implementation lead may claim these tasks.

Read [CLAUDE.md](CLAUDE.md) for session bootstrap, [COMMON.md](COMMON.md) for the project, [TASKS.md](TASKS.md#dispatch-log) for exact reservations and [review protocol](docs/REVIEW_PROTOCOL.md) for evidence. Use the coordination branch `docs/claude-w04-dispatch` for current instructions. Respect applicable local instructions in assigned subtrees.

## Ownership

CA-00 owns assignments, shared status and integration sequencing. CB-00 manages Session B work and returns evidence. Use disjoint branches and worktrees for each writer. A parent never edits delegated paths concurrently. No recursive delegation. Report unresolved scope conflicts to CA-00. Only Charlie can approve release, scope changes, provider activation or a main merge.

## Backend conventions

- Use public service interfaces, typed Pydantic commands and immutable domain inputs. Validate JWT or API key scopes and account ownership before object reads. Keep Decimal calculations local and use decimal strings across JSON.
- Maintain transaction and idempotency boundaries. Keep network calls outside database transactions. Use one AsyncSession per concurrent operation. Only the assigned migration owner writes Alembic revisions.
- ARGUS is a Deep Agents parent over compiled LangGraph workflows (D-010). Never register filesystem, shell, general-purpose subagent, memory or summarisation capabilities, and never rely on a default model.
- Preserve the F01–F05 tool matrix, evidence cut-offs, counters, cancellation and SSE contract. Never expose write operations to ARGUS. Offline tests must run without provider credentials or telemetry export.
- Publish interface proposals with compatibility impact and affected acceptance cases. Do not edit the frontend, shared mock, generated client, manifests, lockfiles, CI, Compose or common registers unless assigned those paths.
- Use uv and repository-defined checks. Run relevant tests, Ruff and mypy for Python changes. Include contract and negative cases. Report unimplemented or unavailable checks accurately.

## Code Review Rules

When assigned review, inspect the exact candidate as a non-author. Verify ownership, evidence, contracts, tests and failure paths independently. Return findings with file references and reproduction steps. Do not modify the candidate under review. Route fixes back to its author.

Follow [REVIEW_PROTOCOL.md](docs/REVIEW_PROTOCOL.md) for the final handoff. Never approve your own work, weaken a test or rewrite baselines to obtain a pass. Only the designated coordinator publishes shared status and integrates changes within the authorised scope.
