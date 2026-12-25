# 04 — Folder Structure

The root structure is the project contract. Add files within the existing modules; do not reorganise folders without an ADR.

```text
Critiqly/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── routes/
│   │   │   └── dependencies/
│   │   ├── core/
│   │   ├── agents/
│   │   ├── graphs/
│   │   ├── rag/
│   │   ├── memory/
│   │   ├── services/
│   │   ├── database/
│   │   ├── schemas/
│   │   └── main.py
│   ├── migrations/
│   ├── tests/
│   ├── pyproject.toml
│   └── Dockerfile
├── mcp_servers/
│   ├── github_server/
│   ├── filesystem_server/
│   ├── testing_server/
│   └── documentation_server/
├── frontend/
│   └── src/
│       ├── app/
│       ├── components/
│       ├── features/
│       ├── hooks/
│       ├── services/
│       └── types/
├── infrastructure/
│   ├── docker/
│   ├── database/
│   └── monitoring/
├── evaluation/
│   ├── datasets/
│   ├── benchmarks/
│   └── reports/
├── docs/
│   └── decisions/
├── scripts/
├── .env.example
├── .gitignore
├── docker-compose.yml
├── README.md
├── CONTRIBUTING.md
├── SECURITY.md
├── CHANGELOG.md
└── LICENSE
```

## Module responsibilities

- `api`: HTTP routes, request/response schemas, dependency injection.
- `core`: settings, security primitives, logging, exceptions.
- `agents`: specialist agent prompts and node-level logic.
- `graphs`: LangGraph state, graph construction, routing, checkpoints.
- `rag`: file scanning, parsing, chunking, embeddings, retrieval.
- `memory`: task memory and user-approved persistent preferences.
- `services`: business use cases and orchestration entry points.
- `database`: ORM models, sessions, repositories, migrations.
- `mcp_servers`: independently runnable MCP server packages.
- `evaluation`: fixed tasks, scoring scripts, and reports.
- `infrastructure`: local container and monitoring configuration.

## Import rules

- API routes may call services.
- Services may call graph, RAG, and repository abstractions.
- Agent nodes may call typed tools, not raw database sessions.
- Database modules must not import API routes.
- Frontend must communicate through documented API contracts.
- MCP servers must not import private backend internals; use explicit contracts.
