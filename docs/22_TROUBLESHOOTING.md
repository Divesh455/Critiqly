# 22 — Troubleshooting

## Python version mismatch

Check:

```powershell
py -0p
py -3.12 --version
python --version
```

Activate the project virtual environment and confirm `where.exe python` points inside `.venv`.

## Ollama model unavailable

```powershell
ollama list
ollama --version
```

Verify the exact model tag in the official Ollama library. Do not assume a model tag exists because it appears in an old tutorial.

## Ollama is slow or runs out of memory

- Close other large applications.
- Use a smaller quantised model.
- Reduce context length.
- Reduce retrieved chunk count.
- Run agents sequentially.
- Avoid loading multiple models simultaneously.
- Check Task Manager for memory pressure.

## Docker issues

```powershell
docker info
docker compose ps
docker system df
```

Check Docker Desktop is using Linux containers and that the database port is not already occupied. Do not delete volumes unless you understand that database data may be lost.

## PostgreSQL connection failure

- Confirm the container is running.
- Confirm the host port mapping.
- Check database name, username, and password.
- Inspect container logs.
- Verify the SQLAlchemy URL uses the correct driver.

## Frontend cannot reach backend

- Confirm FastAPI is running.
- Check the API base URL.
- Check CORS allowed origins.
- Inspect browser network and console errors.
- Do not solve CORS by allowing every origin in production.

## Vector dimension mismatch

The pgvector column dimension must match the embedding model output. If changing embedding models, create a new index generation or migration and re-embed the corpus.

## MCP tool failure

- Confirm the server process starts.
- Check transport configuration.
- Validate tool input schema.
- Inspect bounded server logs.
- Check timeout and permissions.
- Never fix a tool error by granting unrestricted filesystem or shell access.

## Sandbox failure

Fail closed. Inspect container status, resource limits, mounted paths, command profile, and captured output. Do not run the same untrusted command directly on the host as a workaround.
