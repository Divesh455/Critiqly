# 03 — Technology Stack

## 1. Baseline

Pin exact versions in lock files when implementation begins. The versions below are compatibility targets, not a promise that every latest release is mutually compatible.

| Area | Choice | Reason |
|---|---|---|
| Runtime | Python 3.12 | Broad library compatibility |
| API | FastAPI + Pydantic | Typed HTTP API |
| Workflow | LangGraph | Explicit stateful graph orchestration |
| LLM utilities | LangChain | Model/tool/retriever abstractions |
| MCP | Official MCP Python SDK | Standard tool protocol |
| Local inference | Ollama | Local model serving |
| Coding model | Qwen2.5-Coder 3B quantised variant, if available | Small local coding model |
| Embeddings | nomic-embed-text | Local embeddings |
| Database | PostgreSQL | Durable relational data |
| Vector extension | pgvector | Vector similarity in PostgreSQL |
| Frontend | React + TypeScript + Vite | Typed interactive UI |
| Styling | Tailwind CSS | Consistent UI styling |
| Containers | Docker Compose | Reproducible local infrastructure |
| Tests | pytest | Python test suite |
| Lint/format | Ruff | Fast Python quality checks |
| Type checking | MyPy or Pyright | Static type checking |
| Security checks | Bandit, pip-audit | Static checks and dependency audit |
| Telemetry | OpenTelemetry | Traces and metrics |

## 2. Model strategy

- Use a small local chat/coding model for development.
- Use a separate embedding model for vector indexing.
- Do not load several models concurrently on an 8 GB laptop.
- Keep temperature low for structured planning and patch generation.
- Validate structured model output with Pydantic.
- Make model name and runtime settings configurable.
- Keep an optional model adapter boundary, but do not depend on a cloud API.

Suggested initial Ollama pulls, subject to local availability:
- `ollama pull qwen2.5-coder:3b`
- `ollama pull nomic-embed-text`

If the chosen tag is unavailable, inspect `ollama list` and the official Ollama library, then update this document and `.env.example`.

## 3. Database strategy

Use PostgreSQL and pgvector in one database. Keep relational records authoritative; vector records are derived and can be rebuilt from source files.

## 4. Cost strategy

The application, local inference, database, and development tools can be run locally without per-request API charges. Internet access, hardware, electricity, GitHub rate limits, and optional hosted deployment are not guaranteed to be free.

## 5. Dependency policy

- Pin dependencies.
- Prefer maintained packages with clear licenses.
- Avoid unnecessary framework overlap.
- Review transitive dependencies.
- Run `pip-audit` and frontend dependency audits.
- Update lock files and test after upgrades.
