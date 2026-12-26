# Permissions and Capabilities

## Least-privilege policy target
This is the intended policy, not a verified effective permission matrix. For this already-approved correction only, Capability Auditor exclusively authors `.github/agents/*.agent.md` corrections under the initial runtime grants; this is not a standing future privilege. Capability Auditor normally reviews/proposes fixes read-only; future configuration edits belong to an explicitly authorized edit-capable maintainer or Feature Implementer. Capability Auditor/QA must validate actual definitions and runtime behavior. Counts/results remain unspecified until final QA.

- Advisors, coordinators, pure auditors and guardians: read/search, no direct edit. Documentation Auditor is the scoped-documentation exception below, not a product-code editor.
- Retain scoped edit only for Feature Implementer, Documentation Auditor, Basketball QA Test Engineer, generic QA Test Engineer, Browser Accessibility QA, CI Test Automation Engineer, Automation Engineer and DevOps Runtime Operator. Declaring edit never grants approval: implementation, documentation, tests/fixtures, CI, automation and runtime changes each require their own approved paths/actions. QA edits tests in scope, not unapproved application fixes.
- Retain `execute` for mandatory non-mutating Git checks and explicitly authorized safe isolated validation. It is not permission for filesystem, Git index, database, provider or runtime mutation; even tests can write and must be approved and isolated.
- Retain SDK `agent` only where concrete coordination/delegation needs justify it, not by default for every role. Native handoff declarations are separate from SDK tool grants. Delegates inherit read-only scope and all prohibitions; neither shell execution nor subdelegation can launder permissions.

## Separate authorization gates
Read-only audits and non-destructive tests are default within approved scope. Edits require scoped approval. Installation/overwriting, Git staging/commits/push or history changes, database writes/migrations, provider refresh, OAuth, deployment/runtime changes, Yahoo lineup edits, waiver adds/drops, draft picks and trades require separate explicit owner authorization; none may occur as a review/validation side effect. No automatic fantasy transactions.

Tool declarations are not OS sandboxing and do not prove enforcement. Effective tools may vary by runtime grants and user approvals; a role's restrictions still apply when a broad shell or delegate is available. Actual native UI activation and runtime-grant enforcement are **NOT VERIFIED** until independently exercised in an owner-authorized safe scope. Report configured, recognized, granted, tested and blocked separately; historical audits are not current permission evidence.

The configured team is not proof of Yahoo login ownership. Missing evidence blocks executable recommendations. Do not expose secrets or private provider payloads. Preserve unrelated working-tree changes; stop and escalate conflicts or insufficient authority.
