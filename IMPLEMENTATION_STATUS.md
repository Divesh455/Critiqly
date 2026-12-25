# Implementation status

## Built
- Email/password auth (Argon2, HttpOnly cookies, CSRF header), ownership checks
- Workspaces, local repositories, incremental indexing, secret/binary exclusion
- Hybrid retrieval (keyword + pgvector), answers with verified sources
- LangGraph workflow with PostgreSQL checkpoints and a human approval interrupt
- Patch validation; patches applied to a copy only
- Docker sandbox with no network, non-root, read-only mounts and resource limits
- MCP servers: filesystem and testing (used by the workflow); documentation and
  read-only GitHub (standalone, not yet used by the workflow)
- Task events, React UI, retrieval benchmark, CI workflow

## Differences from the documents
- The model returns search/replace edits and the app builds the unified diff
  (docs/06 allows structured edits). Small models produce broken diffs often.
- Patch is applied to a plain copy, not a git worktree, so non-git folders work.
- Repositories live in one shared `workspace/` folder (single-developer release).

## Not built yet
- GitHub OAuth, repository import from GitHub, pull request creation (Phase 6)
- Repair loop after failing tests; repository memory and preferences (FR-017)
- OpenTelemetry, evaluation dashboard, settings screen, file tree
- Task-creation rate limit beyond a cap on tasks in progress; idempotency keys
- Retention/cleanup of `artifacts/`; MyPy, Bandit and pip-audit in CI

## Verification limits
- Tested on Linux (Python 3.12 and 3.13), not on Windows.
- No real Ollama model was run: a fake model and a stand-in Ollama server were used.
- The sandbox was tested with a locally assembled image, not `sandbox.Dockerfile`.
- `docker-compose.yml`, `backend/Dockerfile` and the CI workflow were not run.
- No LICENSE was chosen (see LICENSE.md).
