# 17 — Development Roadmap

## Delivery approach

Build vertical slices and verify each phase before moving forward. The timeline is an estimate for focused learning and implementation, not a guarantee.

## Phase 0 — Documentation and design
- Review and freeze initial docs.
- Create ADRs for key choices.
- Confirm machine capacity and tool versions.
- Define acceptance tests.

**Exit:** Architecture and setup decisions are recorded.

## Phase 1 — Foundation
- Create fixed directory structure.
- Create Python environment.
- Initialise FastAPI and React.
- Start PostgreSQL + pgvector.
- Add health endpoints and configuration.
- Add linting, tests, and Git workflow.

**Exit:** Frontend, backend, and database run locally.

## Phase 2 — Repository intelligence
- Register local repository.
- Scan and filter files.
- Chunk and embed files.
- Store vectors and metadata.
- Implement lexical/vector retrieval.
- Return grounded repository answers.

**Exit:** Questions return relevant source references.

## Phase 3 — LangGraph
- Define typed state.
- Build task classification and planning.
- Add repository analyst and bug investigator.
- Add bounded routing, checkpoints, and events.
- Test interrupt/resume.

**Exit:** A seeded issue can be investigated reproducibly.

## Phase 4 — MCP
- Implement read-only filesystem and docs tools.
- Add testing profiles.
- Add GitHub read-only integration.
- Add permissions, validation, and audit logs.

**Exit:** Graph can use approved MCP tools safely.

## Phase 5 — Patch and sandbox
- Generate patch artifacts.
- Validate paths and diff scope.
- Add approval checkpoint.
- Apply patch to isolated worktree.
- Execute tests in disposable containers.
- Present diff and test evidence.

**Exit:** Seeded issue workflow produces a reviewable result.

## Phase 6 — GitHub workflow
- Implement GitHub OAuth.
- Add branch and PR creation behind explicit approval.
- Add token storage and revocation.
- Test permission boundaries.

**Exit:** User can create a PR after reviewing exact changes.

## Phase 7 — Production readiness
- Complete frontend.
- Add observability and evaluation.
- Perform security tests.
- Document limitations and deployment.
- Prepare demo repository and walkthrough.

**Exit:** Reproducible portfolio release with evidence.

## Change control

Any change to core architecture, database, model strategy, or security boundary requires an ADR and updates to affected docs.
