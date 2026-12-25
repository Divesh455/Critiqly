# 13 — Testing Strategy

## 1. Test pyramid

1. Unit tests for pure functions, schemas, policy, parsers, and routing.
2. Integration tests for database, retrieval, API, MCP clients, and sandbox adapters.
3. Workflow tests for complete LangGraph paths using deterministic fake models/tools.
4. End-to-end tests for key user journeys.
5. Security tests for path traversal, permission bypass, prompt injection handling, and sandbox policy.

## 2. Required test areas

### Backend
- authentication and ownership checks
- request validation
- task lifecycle
- event persistence
- retry and timeout behaviour
- error mapping

### RAG
- ignore rules
- secret and binary exclusion
- chunk boundaries
- hash-based re-index
- retrieval relevance
- citation metadata

### Agents and graph
- structured output validation
- conditional routing
- bounded loops
- checkpoint/resume
- approval interrupt
- cancellation and failure states

### MCP
- schema validation
- permission enforcement
- timeout and malformed result handling
- no unintended write tools

### Sandbox
- network disabled
- non-root user
- resource limits
- path isolation
- timeout cleanup
- output truncation
- no host secret access

### Frontend
- loading, empty, error, and success states
- approval confirmation
- diff rendering
- keyboard navigation

## 3. Local quality commands

The exact commands will be defined in project configuration. Expected tools include:

```powershell
pytest
ruff check .
ruff format --check .
mypy .
pip-audit
```

## 4. CI

A GitHub Actions pipeline should run:
- dependency installation from lock files
- lint and format checks
- type checking
- unit tests
- selected integration tests
- dependency audit

Do not run untrusted pull-request code with privileged secrets.

## 5. Test data

Use small synthetic repositories and seeded bugs. Never commit private repositories, real credentials, or sensitive user code as fixtures.

## 6. Definition of done

A feature is not done until tests, documentation, error handling, security review, and acceptance criteria are complete.
