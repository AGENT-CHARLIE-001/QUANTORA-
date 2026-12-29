# QUANTORA · Independent review and integration

**Purpose** — Allow parallel delivery while testing one reproducible candidate. Applies to both Claude Code sessions and every subagent. See [shared context](../COMMON.md), [security controls](SECURITY.md) and [evaluation gates](EVALUATION_STRATEGY.md).

## 1. Roles and state

The coordinator assigns tasks, checks for overlapping paths and integrates changes. The author implements and supplies evidence. A fresh reviewer who did not author the change verifies it. CA authors receive fresh CB reviewers and CB authors receive fresh CA reviewers. The [register](../TASKS.md#dispatch-log) names the current pairs. Use separate non-author contexts. A lead who authored a change cannot sign its review. A fresh combined reviewer must check interactions across candidates. ChatGPT can inspect published evidence and advise Charlie. The reviewer does not fix their own findings in the candidate. Charlie owns scope and release decisions.

| State | Entry condition | Next owner |
|---|---|---|
| ready | Base, inputs, allowed paths, reviewer and acceptance cases assigned | Author |
| active | Author acknowledges the assignment and checks workspace isolation | Author |
| blocked | Named dependency or contract conflict prevents a safe change | Coordinator resolves the dependency |
| review | Candidate SHA and evidence submitted, author stops editing it | Independent reviewer |
| changes_requested | Blocking finding or missing evidence | Original author provides a new SHA |
| verified | Applicable gates pass on the exact reviewed SHA | Coordinator assembles integration candidate |
| integrated | Combined tree passes integration checks | Independent reviewer confirms combined behaviour |
| done | Authorised merge confirmed, resulting main SHA and status recorded | Coordinator |

Only the coordinator updates shared status. Subagents return evidence to their parent. An unassigned task stays unclaimed. Never use simultaneous Markdown edits as a lock.

## 2. Before writing

Use the following record in the task register or explicit phase handoff. Replace every placeholder before assigning a writer.

```yaml
task: "<phase-task-id>"
owner: "<one writer>"
reviewer: "<independent reviewer>"
base_sha: "<full accepted commit>"
contract_ref: "<document and revision>"
branch: "<isolated branch>"
write_paths: ["<exact path or exclusive subtree>"]
shared_reservations: []
depends_on: []
acceptance_ids: ["<feature and test IDs>"]
integration_order: "<dependency position>"
```

**Contract changes.** The contract stays a draft until Charlie freezes it. Every change needs a published design approved by the opposite session before code, a new draft revision, updated examples, a regenerated OpenAPI file, regenerated frontend types, consumer regression tests and an independent review of the exact commit (D-009).

Check parent directories as well as identical filenames when comparing scopes. A directory reservation covers its descendants. Include tests, generated files, migrations, manifests and lockfiles. Two writers may read the same document. Only the assigned owner may change it. Use isolated services for destructive fixture tests.

**Example** — Session A receives the seeded Q-001 API and backend test paths. Session B receives the client and chart paths. The contract owner publishes the agreed mock and SHA once. If the client needs an extra field, log a request with sample input, desired output and compatibility impact. Keep using the current fixture for unaffected UI work. After review, publish one revised contract, regenerate affected clients and rerun both suites.

## 3. Author handoff

Submit this record in the authorised PR or task channel. If repository reports are assigned, use a unique path such as `docs/reports/<phase>/<task>.md`. Keep review evidence outside the candidate being reviewed so a report commit cannot invalidate its own SHA.

```text
Task / writer / branch / worktree
Base SHA / candidate SHA / contract revision
Acceptance IDs and user-visible behaviour
Changed paths and shared-file reservations
Decision IDs, alternatives, reason and impact
New dependencies, migrations, configuration and rollback
Commands, working directory, exit codes and artifact links
Passed / failed / skipped / unverified checks with reasons
Known risks, unresolved issues and next owner
```

Never paste credentials, provider data, unsanitised trace output or private reasoning. Include failures and relevant negative tests. An unexecuted command is unverified. For documentation-only work report link, example and consistency checks separately from runtime tests.

## 4. Independent review

1. Verify the base and candidate exist. Inspect the full diff and changed file list. Check for unrelated edits, generated drift and work outside ownership. Use a clean review worktree at the candidate SHA.
2. Read the governing feature cases and contracts. Derive expected outcomes independently. Reusing implementation functions to compute the expected answer can conceal the same defect.
3. Reproduce at least one positive case and one meaningful negative case per affected boundary. Record commands, observations and artifact IDs. If runtime access is unavailable, state the review was static and identify the remaining checks.
4. Inspect integration effects. A clean textual merge does not prove schema compatibility, access control, financial correctness or safe recovery.
5. Return a verdict tied to the SHA. Any further code or contract commit requires review of the new delta and reruns of affected checks. Preserve earlier findings by ID.

| Change | Minimum relevant evidence |
|---|---|
| Contract or shared fixture | Validate JSON and routes against the API contract, compare generated types, check consumers and error envelopes |
| Backend or schema | Run affected tests, Ruff and mypy. Test empty and prior-version migration paths, ownership and transaction rollback when relevant |
| Paper trading | Race identical keys and competing previews. Check cash, fills, order and receipt after interruption and retry |
| ARGUS or tools | Verify allowed and denied calls, shared budgets, cancellation, evidence times and unsupported claims. Exercise independent permission tests |
| UI or typed client | Type check, build and run applicable component tests. Verify loading, empty, partial, denied and accessible table states |
| Provider or telemetry | Verify offline zero egress, simulated timeouts and canary redaction. Report permitted connected probes separately |
| Documentation | Check relative links, examples, terminology, decision ownership and compatibility with current scope |

Use repository-defined commands when present. The [evaluation strategy](EVALUATION_STRATEGY.md) specifies planned tooling. If a required check is unavailable, record the gap and its impact. Never claim a planned suite has passed.

### Finding format and severity

| Severity | Example | Disposition |
|---|---|---|
| Critical | Data disclosure, real order capability, credential leak, duplicate fill, future-data use or fabricated critical evidence | Stop affected integration and follow the security response |
| High | Broken required workflow, incompatible contract, missing mandatory gate, migration failure or wrong monetary value | Block integration until fixed and retested |
| Medium | Bounded defect outside required behaviour | Fix or explicitly record owner, risk and target milestone |
| Low | Non-functional improvement | Track without delaying unrelated work |

Each finding needs a stable ID, severity, file and line or contract section, expected and actual outcomes, reproduction and retest condition. Verdicts are **verified**, **changes requested** or **blocked by missing evidence**. Do not average a critical failure into a passing total.

## 5. Integration and release

- Fetch the target head. Merge prerequisites first into a phase candidate, one owner at a time. If a contract changed, stop dependent integration until both sides acknowledge its revision. Never force-push shared history or discard an author's work.
- Record every included SHA. Run applicable checks and inspect combined behaviour on the integration SHA. If conflict resolution changes behaviour, request review of the resolution. Keep the tested and merged trees equivalent and rerun affected checks if the base moved.
- For the first vertical slice, independently reproduce Q-001 through the API and chart, compare the two loss differences, remove the stop and confirm actual gross P&L survives. Verify another account cannot inspect the case. Exercise the CLI when delivered.
- For release, enforce the [full quality gates](EVALUATION_STRATEGY.md), including 100 labelled offline cases, separate connected evidence and independent permission checks. Never use recorded responses as proof of live-model quality. Publish an explicit list of unverified integrations.
- After authorised merge, verify the resulting main SHA and update the shared register, decision links and next baseline. Before releasing reservations confirm no child work remains. Revert a faulty integrated change through a reviewed corrective commit. Plan data recovery separately before reversing migrations.

**Parallel review rule** — Cross-review each isolated change, then assign a fresh reviewer to the combined candidate. Automated checks and human or agent review complement each other. Approval of one branch cannot cover an untested combination.
