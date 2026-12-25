# 21 — Environment Configuration

## 1. Principles

- `.env.example` is version-controlled and contains placeholders only.
- `.env` is local and ignored by Git.
- Validate settings at startup.
- Separate development and production configuration.
- Never pass the complete environment to an LLM or sandbox.

## 2. Planned variables

```dotenv
APP_ENV=development
APP_NAME=Critiqly
APP_HOST=127.0.0.1
APP_PORT=8000
LOG_LEVEL=INFO

DATABASE_URL=postgresql+psycopg://critiqly:change-me@127.0.0.1:5432/critiqly

OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_CHAT_MODEL=qwen2.5-coder:3b
OLLAMA_EMBEDDING_MODEL=nomic-embed-text

FRONTEND_ORIGIN=http://localhost:5173
JWT_SECRET_KEY=replace-with-a-long-random-local-secret
ACCESS_TOKEN_EXPIRE_MINUTES=30

WORKSPACE_ROOT=./workspace
MAX_REPOSITORY_FILE_BYTES=500000
MAX_RETRIEVAL_CHUNKS=8
TASK_TIMEOUT_SECONDS=900

GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
```

These are illustrative initial names. The implementation must define and validate the actual settings. Generate secrets locally; never use the example placeholder as a real secret.

## 3. Secret handling

- Use a cryptographically secure random generator for secrets.
- Do not reuse production secrets in development.
- Restrict file permissions where possible.
- Rotate exposed credentials immediately.
- Store OAuth tokens encrypted or in an appropriate OS secret store.
- Do not print settings objects wholesale in logs.

## 4. Configuration validation

Fail fast when required values are missing or invalid. Validate URL schemes, ports, timeout ranges, workspace root, and allowed origins.
