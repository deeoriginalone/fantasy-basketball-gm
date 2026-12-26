# Handoff and Delegation

## Main workflow and boundaries
Basketball Development Director (`basketball-development-director`) -> Daily Lineup / Weekly Matchup / Injury IL / Waiver Streaming specialists -> owner-approved Feature Implementer -> Basketball QA Test Engineer + Basketball Recommendation Auditor -> Repository Guardian -> Documentation Auditor -> Release Manager readiness review -> `basketball-development-director` closeout. This is the intended graph, not proof that native handoffs are recognized.

- Daily Lineup owns legal day-by-day assignments; Basketball Lineup Specialist supports lineup design. Weekly Matchup owns complete weekly plans and incremental usable points, reusing daily assignments rather than creating a second solver/scorer.
- Injury IL owns eligibility, IL lifecycle and return contingencies; Waiver Streaming owns one-day/multi-day sequences and acquisition budgets. Basketball Waiver Strategist reviews move support and roster/drop consequences. Source, projection and strategy specialists advise within existing contracts, not execute transactions.
- Basketball QA independently checks basketball behavior with executable evidence; Recommendation Auditor independently checks mathematical consistency, read-only. Preserve Feature Implementer -> generic QA Test Engineer -> Repository Guardian for shared integration/regression work. Browser QA and CI support their approved UX/test-infrastructure scope; QA does not silently implement product features.
- Guardian reviews risks without rewriting code; Documentation edits only approved documents from verified evidence. Release reviews readiness, never implicitly stages, commits, pushes or deploys; separately approved operational work goes to its authorized owner. Director coordinates and receives results, not implementation authority.

## Two different mechanisms
- **Native manual handoff:** a definition's `handoffs` entry with `send: false` prepares a target/prompt for user review and manual submission. It does not auto-send, authorize work or start an SDK background task. A selector entry, button or prepared prompt is not completed work. Actual VS Code activation must be independently exercised.
- **SDK delegation:** `task`/agent invocation, only when actually granted and justified by a concrete bounded need, starts delegated work under the same constraints. Inspect completed returned results and their HEAD, changed paths and test/source evidence before accepting success. Queued, running, failed, partial or unavailable results are not successful completion; do not invent results.

Delegate only needed roles. These files do not create autonomous background processes. Native UI activation and runtime-grant enforcement are **NOT VERIFIED** until independently exercised; configured, recognized, granted and tested capabilities are separate claims. Capability counts/results remain unspecified until final Capability Auditor/QA validation.

## Required handoff contract
Carry all of the following, whether manually switching agents or delegating:
- Owner/requester, objective, branch/HEAD; allowed paths/actions and prohibited paths/actions; approval evidence or explicitly `none: read-only`.
- Source evidence with exact paths, fixture/data identity, version/date and limitations; acceptance criteria and a negative/failure case.
- Tests/validation allowed, actually run and not run; observed results, blockers, stop conditions, rollback and next owner.

A handoff never grants authorization. Effective scope is the intersection of parent scope, recipient role, explicit approval and actual runtime grants. Read-only scope propagates to every delegate, even if it declares edit/execute tools; shell commands and further delegation cannot bypass it. Stop on missing approval, HEAD/scope drift, contradictory or missing required evidence, unavailable tools or failed validation; return blockers to the owner rather than broadening scope. No unapproved mutations.
