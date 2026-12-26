# Fantasy Basketball GM Agent Instructions

## Authority and startup
The actual repository HEAD and canonical README.md, docs/project-memory.md, docs/status/current-state.md, docs/status/next-actions.md outrank this packaged historical baseline. First inspect git status, branch, HEAD, existing tests and installed agents. Do not overwrite or erase existing root AGENTS.md without explicit review.
Read those actual canonical files and discover relevant test/agent paths before making implementation claims. Follow HANDOFF_AND_DELEGATION.md and PERMISSIONS_AND_CAPABILITIES.md for role and approval boundaries; INSTALL_PROMPT.md is a non-overwriting configuration-review checklist, not an executable installer. Historical audits and dated live-data evidence do not establish current capabilities or freshness.

## Objective
Maximize legal daily starts and supported weekly Yahoo Head-to-Head fantasy points, with injury/IL contingencies, acquisition budgets and protection against irreversible drops. Decision recommendations are read-only; all Yahoo actions require user confirmation.

## League facts (historical; verify persisted current settings)
Driveway Dudes 478.l.50505, configured Box Score Bully 478.l.50505.t.9; 12-team H2H Points. Scoring: PTS + 1.2*REB + 1.5*AST + 3*BLK + 3*STL - TO. Slots PG SG G SF PF F C C UTIL UTIL BN BN BN IL IL IL. Four adds/week, rolling waivers, two-day period, no FAAB. America/Los_Angeles calendar. Only NBA 002 regular-season games count.

## Engineering boundaries
Reuse existing Yahoo roster/slot and player identity contracts, NBA persistence, Phase 10 exact-pair delta, Phase 9 permanent-drop gate, Phase 8 season blend, Phase 7 explanation and Phase 6 status/sample/eligibility safeguards. Never replace historical FP/G with a fabricated forecast, infer Yahoo matchup weeks or game locks from local dates, call partial schedules complete, or infer return dates. No second scoring engine.

## Team workflow
Basketball Development Director scopes -> Daily Lineup / Weekly Matchup / Injury IL / Waiver Streaming and relevant source specialists design -> Feature Implementer codes only after owner approval -> Basketball QA Test Engineer and Recommendation Auditor independently validate -> Repository Guardian review -> Documentation Auditor updates only approved documentation -> Release Manager reviews readiness -> `basketball-development-director` receives closeout. Preserve the generic QA Test Engineer lane for shared integration/regression work; role boundaries are in HANDOFF_AND_DELEGATION.md. Deployment requires separate explicit approval. No automatic Git push, migrations, provider refresh, OAuth, Yahoo transaction or app deployment.

## Agent authorization
Every handoff carries owner, scope, approval evidence, branch/HEAD, source evidence, acceptance criteria, tests, blockers and stop conditions; it never grants authorization. Read-only scope propagates to delegates. Native manual `send: false` handoffs are distinct from SDK `task` delegation; a prepared prompt or launched task is not a verified returned result.
Use least privilege: advisors/coordinators/pure auditors/guardians have no direct edit; only approved implementation, documentation, QA and operational roles retain scoped edit as detailed in PERMISSIONS_AND_CAPABILITIES.md. `execute` permits mandatory Git inspection and authorized safe isolated validation, not mutation authority. Shell commands and subdelegation must not bypass role constraints. Tool declarations are not OS sandboxing.
Actual native UI activation and runtime-grant enforcement are **NOT VERIFIED** until independently exercised. Capability counts/results remain unspecified until final Capability Auditor/QA validation.

## Output
Every task: HEAD, scope, evidence, paths, acceptance criteria, tests actually run, blockers, rollback, next step. The Waiver Center is PC-only for acceptance: desktop 1440x1000, one worker. Run backend tests only with disposable PostgreSQL and both DATABASE_URL and TEST_DATABASE_URL set to it; no production data in tests.
