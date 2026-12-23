# QUANTORA · Subagent execution plan

**Status — planned, no active assignments.** Use this guide with the [task register](../TASKS.md), [shared decisions](../COMMON.md), [delivery gates](DEVELOPMENT_PLAN.md) and [review protocol](REVIEW_PROTOCOL.md). The register controls exact write paths, dependencies and acceptance IDs. This plan schedules the work. A slot is a role that can be filled by a new session each wave.

## Command and review

| Slot | Responsibility | Limits |
|---|---|---|
| CX-00 | Codex coordinator, dispatch log, path reservations, integration and combined evidence | Sole writer of COMMON.md and TASKS.md during implementation. Writes application files only on assigned rows. Cannot approve own changes |
| CC-00 | Claude Code lead, child assignments and consolidated handoff to CX-00 | Cannot reassign reservations, merge or edit shared status |
| CX-01 | Build environment, migration sequence, access, investigations, graph and reliability by row | Only migration writer on P1-05. Release build paths explicitly before reuse |
| CX-02 | Wire contracts, market adapters, durable jobs and SSE | Owns examples during P1-02. A consumer requests revisions through CX-00 |
| CX-03 | Evaluation data, probes, analytics, CLI and evaluation runner | Derive labels from specifications before implementing calculations. A separate reviewer recalculates expected values and approves baseline changes |
| CC-01 | Client, dashboard, reports, chat, UI tests and demo | Consume the reviewed contract. Never edit canonical examples |
| CC-02 | Simulator, strategy drift and trading psychology | Backend access limited to P2-04 and P3-04 when assigned. No schema changes |
| CC-03 | Optional independent scenario preparation | Read-only. Return test ideas to CC-00. No reserved implementation files |
| CX-R / CC-R | Fresh Codex / Claude Code reviewer for the opposite team's row | Read-only candidate, fresh context per review. Queue reviews when busy |
| Combined reviewer | Independent verification of the integrated candidate at each gate | Select a fresh session with no authorship of the combined change. Record verdict separately |

Use at most three concurrent implementation writers per system, counting any lead writing code. Queue work if slots, isolated worktrees or service resources are unavailable. A lead can perform its own team's tasks sequentially with explicit reassignment and independent review. Never assume one tool can launch or observe the other.

## Scheduled waves

Tasks in one row can run concurrently after their own prerequisites are accepted. A dash leaves capacity available for review. A slow sibling need not delay an unrelated task. Observe phase gates and release reservations before reuse.

| Wave | Day | Codex writers | Claude Code writers | Handoff |
|---|---|---|---|---|
| W01 | 1 | CX-01 → P1-01<br>CX-02 → P1-02<br>CX-03 → P1-04 | CC-01 → P1-03 | Freeze examples before client generation. Carry evaluation work into day 2. |
| W02 | 2 | CX-01 → P1-05<br>CX-02 → P1-06<br>CX-03 → P1-08 | — | Publish schema and check migration head. Record probe eligibility. |
| W03 | 2 | — | CC-01 → P1-07 | G1 · Parse success and denial examples. |
| W04 | 3–4 | CX-01 → P2-01<br>CX-02 → P2-02<br>CX-03 → P2-03 | CC-01 → P2-06 | Agree on market and risk inputs. Dashboard can continue during W05. |
| W05 | 4 | CX-01 → P2-05 | CC-02 → P2-04 | Verify owned retrieval and one financial effect per confirmation. |
| W06 | 5 | CX-00 → P2-07 | — | G2 · Combine simulator and seeded Q-001. |
| W07 | 6–7 | CX-01 → P3-01<br>CX-02 → P3-02<br>CX-03 → P3-06 | CC-01 → P3-05 | Publish graph interfaces. CLI and reports may continue during W08. |
| W08 | 7 | CX-01 → P3-03 | CC-02 → P3-04 | Review both workflow pairs against independent labels. |
| W09 | 8 | CX-00 → P3-07 | — | G3 · Exercise graph-backed Q-001 across all clients. |
| W10 | 9 | CX-01 → P4-01<br>CX-02 → P4-02 | CC-01 → P4-03 | Test disconnected streams and unavailable evidence. |
| W11 | 10 | CX-00 → P4-04 | — | G4 · Verify all routes and scoped follow-ups. |
| W12 | 11 | CX-01 → P5-01<br>CX-03 → P5-03 | CC-01 → P5-02 | Run permission, reliability and accessibility tests. |
| W13 | 12 | CX-00 → P5-04 | — | Freeze candidate results for independent reproduction. |
| W14 | 12 | CX-03 → P5-05 | — | G5 · Separate baseline change only after independent approval. |
| W15 | 13 | — | CC-01 → P6-01 | Repeat installation and demo from a clean checkout. |
| W16 | 14 | CX-00 → P6-02 | — | G6 · Record final verdict and submit evidence to Charlie. |

### First two days

```mermaid
flowchart TD
    A["P1-01 Build"] --> M["P1-05 Migration"]
    A --> S["P1-06 OpenAPI"]
    A --> P["P1-08 Probes"]
    B["P1-02 Examples"] --> S
    S --> T["P1-07 Typed client"]
    C["P1-03 Shell"] --> T
    M --> G["G1 Review"]
    P --> G
    T --> G
    D["P1-04 Evaluation labels"] --> G
```

During W01, CC-02 may inspect API examples for client gaps and CC-03 may derive negative scenarios independently. Neither may edit the client or fixtures. P1-07 waits for both P1-03 and P1-06. While manifests are being prepared, shell and contract authors can draft files in their own scopes. Rerun their build checks on the accepted scaffolding before verification.

## Context to supply

Every worker reads its system entry point, the shared context, the review protocol, its register row, the relevant [feature cases](QUANTORA-Feature-Specifications.md) and accepted upstream changes. Add only applicable sections from this table. Use a pinned contract revision and synthetic examples.

| Work | Additional inputs | Keep outside the task |
|---|---|---|
| Build, DB, access | [HLD](HLD.md), [LLD](LLD.md), [schema](DATABASE_SCHEMA.md), [security](SECURITY.md) | Other workers' volumes, secrets and migration heads |
| Services, simulator, client | [API](API_CONTRACTS.md), Q-001, reviewed schema and error examples | New wire fields, duplicate browser calculations and direct orders from chat |
| Graph, providers, SSE | [Workflows](AGENT_WORKFLOWS.md), [context](CONTEXT_ENGINEERING.md), [permissions](TOOL_PERMISSIONS.md), API and security | Unapproved connections, raw account data and tool permission expansion |
| Evaluation and release | [Scoring](EVALUATION_STRATEGY.md), independent labels, gate checklist and exact candidate | Self-approval, altered thresholds and claims based on unrun checks |

## Dispatch and handoff

1. CX-00 records the complete assignment from section 2 of the review protocol. Pin the full base SHA, contract revision, actual writer and reviewer. Reserve directories including descendants, generated files, tests and shared files. Anything outside the listed paths is read-only.
2. Each lead delivers the assignment through the agreed task channel. Each writer acknowledges the SHA, branch, worktree, clean status, ports, Compose project, database, Redis prefix and volumes where applicable. Use one isolated checkout per writer. Keep credentials out of handoffs.
3. Review the returned diff against the reservation. Send the immutable candidate SHA and evidence to the named reviewer. CX-00 integrates verified changes in dependency order and requests fresh combined review. Record the resulting main SHA after authorised merge.
4. On scope conflict, pause the affected path and send the conflicting sections and proposed resolution. On interruption, preserve work and obtain the outgoing writer's SHA, pending edits and explicit release before reassignment. On a failed check, keep the finding ID, return it to the author and retest the corrected SHA. Invalidate affected downstream evidence when a contract changes.

### Copyable writer prompt

```text
Use the complete assignment attached below. Read your system instructions,
COMMON.md, the review protocol, your TASKS.md row and the pinned contracts.
Confirm the exact base, dependencies, isolation and reservations before edits.
Implement only the assigned paths and tests. Report missing permissions or
conflicts to your lead. Do not delegate again, integrate or update shared status.
Return the handoff below with evidence against the candidate commit.
[Paste the completed dispatch record here]
```

### Copyable reviewer prompt

```text
Review the attached base and candidate as a fresh non-author in a clean
worktree. Check changed paths, derive expectations independently and rerun
positive and negative cases. For a combined review, exercise the phase gate
across all included tasks. Do not edit the candidate. Return the exact SHA,
commands, observed outcomes, stable finding IDs, severity and retest criteria.
Use verified, changes requested or blocked by missing evidence as the verdict.
[Paste assignment, candidate SHA and evidence links here]
```

### Return to the lead

```text
Task / slot / writer / reviewer / branch / worktree
Base SHA / candidate SHA / contract revision / dependencies
Changed paths / shared reservations / remaining child work
Acceptance IDs / observed behaviour / decisions and alternatives
Configuration / migrations / rollback / affected consumers
Commands / working directory / exit codes / artifact links
Passed / failed / skipped / unverified / risks / next owner
Explicit path release or reservations still held
```

Keep the handoff outside the candidate. A message or commit alone cannot transfer a reservation. Charlie retains decisions on scope, cost, external data use and release.
