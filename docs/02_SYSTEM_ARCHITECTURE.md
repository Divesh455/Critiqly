# 02 — System Architecture

## 1. Architecture style

Use a **modular monolith** for the application backend, with separately runnable MCP server processes and disposable sandbox containers. This keeps local setup manageable while maintaining clear module boundaries.

Do not begin with a distributed microservice architecture. Extract services only when there is a measured operational need.

## 2. Logical components

1. React web client.
2. FastAPI application and authentication.
3. Application services and persistence layer.
4. LangGraph workflow runtime.
5. LangChain model and retrieval adapters.
6. MCP client connections to controlled tool servers.
7. PostgreSQL and pgvector.
8. Ollama local model service.
9. Docker-based execution sandbox.
10. Observability and evaluation components.

## 3. Request flow

1. User submits a task from the web UI.
2. FastAPI authenticates the user and validates the request.
3. A task record is created.
4. The workflow runtime loads repository context and task state.
5. Retrieval returns candidate source snippets and metadata.
6. The planner produces a bounded plan.
7. Specialist nodes call approved tools as needed.
8. The workflow generates a proposed patch and validation report.
9. A human approval checkpoint pauses the workflow.
10. On approval, the patch is applied to an isolated working branch/worktree.
11. Tests run in a disposable sandbox.
12. The UI displays the diff, test output, and trace.
13. Remote GitHub writes remain a separate approval-gated action.

## 4. Trust boundaries

- Browser to API: untrusted client input.
- API to workflow: validated task and identity context.
- Workflow to LLM: repository data is untrusted context, not instructions.
- Workflow to MCP: allowlisted tools with scoped arguments.
- Sandbox to host: strict isolation boundary; no host secrets or Docker socket.
- Application to GitHub: scoped OAuth token, stored securely and never passed to the model.

## 5. Deployment topology

For local development, run the frontend and FastAPI on the host, PostgreSQL in Docker, Ollama as a local service, MCP servers as local processes, and execution jobs in disposable Docker containers.

A later deployment may use a dedicated worker host or VM for sandbox execution. Do not expose the Docker daemon or sandbox control API publicly.

## 6. Architectural constraints

- Use async APIs where I/O benefits from it; do not force all code to be async.
- Keep LLM calls behind an adapter interface.
- Keep persistence and vector retrieval behind repository/service abstractions.
- Avoid sharing mutable global workflow state between users or tasks.
- Use explicit timeouts and retry budgets.
- Use idempotency keys for actions that may be retried.
- Record workflow version and model configuration with each task.

## 7. Architecture diagram

```mermaid
flowchart TB
    U[Developer] --> FE[React + TypeScript]
    FE --> API[FastAPI]
    API --> AUTH[Authentication and Policy]
    API --> TASK[Task Service]
    TASK --> PG[(PostgreSQL + pgvector)]
    TASK --> LG[LangGraph Runtime]
    LG --> RAG[Repository Retrieval]
    RAG --> PG
    LG --> LLM[Ollama Model Adapter]
    LG --> MCP[MCP Client]
    MCP --> GH[GitHub MCP]
    MCP --> FS[Workspace MCP]
    MCP --> TEST[Test MCP]
    LG --> APPROVAL[Human Approval Gate]
    APPROVAL --> PATCH[Patch Validator]
    PATCH --> SANDBOX[Disposable Docker Sandbox]
    SANDBOX --> RESULT[Test Results and Artifacts]
    RESULT --> PG
    RESULT --> FE
```

## 8. Scaling path

First optimise indexing, queueing, and model-call sequencing. If needed, introduce a background worker and job queue. Only later consider separate API, workflow, indexing, and execution services.
