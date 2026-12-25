# 01 — Product Requirements Document (PRD)

## 1. Purpose

Define the initial product scope, users, requirements, constraints, and acceptance criteria for Critiqly.

## 2. User stories

- As a developer, I want to add a repository so the assistant can understand its structure.
- As a developer, I want to ask questions about code and receive source references.
- As a developer, I want to submit a bug description and receive a reproducible investigation plan.
- As a developer, I want a proposed patch that I can inspect before it is applied.
- As a developer, I want tests to run in an isolated environment.
- As a developer, I want to approve or reject external GitHub write operations.
- As a developer, I want to inspect agent steps, tool calls, errors, and token/runtime estimates.

## 3. Functional requirements

### P0 — Required for first usable release

- FR-001: Create and manage a local project workspace.
- FR-002: Scan repository files while respecting ignore rules and size limits.
- FR-003: Exclude secrets, binaries, generated files, and configured sensitive paths.
- FR-004: Chunk and embed supported source/documentation files.
- FR-005: Answer repository questions with file path and line-range references where available.
- FR-006: Persist tasks and workflow checkpoints.
- FR-007: Run a bounded investigation workflow.
- FR-008: Produce a structured plan and proposed patch.
- FR-009: Validate patch paths and diff size before application.
- FR-010: Run allowlisted test commands in a restricted sandbox.
- FR-011: Require human approval before applying patches or creating remote changes.
- FR-012: Record task status, events, tool results, and errors.

### P1 — Follow-up release

- FR-013: GitHub OAuth and repository metadata integration.
- FR-014: Read GitHub issues and pull requests.
- FR-015: Create a pull request only after explicit approval.
- FR-016: Custom MCP servers for GitHub, filesystem, and testing.
- FR-017: Persistent user preferences and repository-specific instructions.
- FR-018: Evaluation dashboard and regression benchmark.

### P2 — Future

- Multi-user workspaces and role-based collaboration.
- Additional programming languages.
- Additional model providers.
- Team-level policy configuration.
- Remote isolated execution workers.

## 4. Non-functional requirements

- NFR-001: Core development workflow must operate without paid model APIs.
- NFR-002: All external write actions require explicit approval.
- NFR-003: All code execution is isolated from the host.
- NFR-004: API inputs and tool arguments are validated.
- NFR-005: Long-running tasks expose status and structured events.
- NFR-006: Logs must not contain credentials.
- NFR-007: Components must have unit and integration tests.
- NFR-008: The application must run on a resource-constrained 8 GB RAM development laptop with sequential model calls and modest model sizes.

## 5. Out of scope

- Automatic merge to protected branches.
- Automatic production deployment.
- Unrestricted autonomous shell usage.
- Claims that the model can guarantee absence of vulnerabilities.
- Training a foundation model from scratch.

## 6. Acceptance criteria for the first vertical slice

Given a small Python repository with a known seeded issue:
1. The repository can be indexed.
2. A question returns relevant files and grounded excerpts.
3. The investigation workflow produces a structured plan.
4. The patch is displayed before application.
5. The patch validator rejects path traversal and disallowed files.
6. Tests execute in a restricted container.
7. The user can approve or reject the patch.
8. The task trace records each stage and outcome.

## 7. Product risks

- Small local models may produce incorrect or incomplete patches.
- Large repositories may exceed local RAM or indexing time budgets.
- Embeddings may retrieve semantically similar but incorrect code.
- Sandbox configuration may be weaker than expected.
- GitHub API quotas and OAuth configuration may change.

Mitigations are defined in the architecture, security, and evaluation documents.
