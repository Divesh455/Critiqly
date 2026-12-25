# 16 — Deployment Guide

## 1. Initial target

Local development and local demonstration on Windows with Docker Desktop, Ollama, PostgreSQL, backend, and frontend.

## 2. Local topology

- Ollama runs locally.
- PostgreSQL with pgvector runs in Docker.
- FastAPI runs in a Python virtual environment during development.
- React/Vite runs in development mode.
- MCP servers run as local processes.
- Each test execution uses a disposable restricted container.

## 3. Configuration

Use `.env.example` as the template. Never commit `.env`. Keep development and production settings separate.

## 4. Docker Compose

Compose should manage persistent infrastructure such as PostgreSQL. Do not automatically expose the Docker daemon or privileged sandbox controller. Database ports should bind to localhost for local development.

## 5. Production considerations

A public deployment requires:
- TLS termination
- managed secrets
- secure session configuration
- database backups and restore tests
- monitoring and alerting
- rate limiting
- worker isolation
- hardened execution infrastructure
- data retention and deletion policies
- dependency and image scanning

A single small laptop is not a production hosting environment for multiple users.

## 6. Cost

Local development can avoid paid API services. Public hosting, domains, storage, and stronger execution isolation may incur costs. Do not promise a permanently free public deployment.

## 7. Release checklist

- [ ] Configuration validated
- [ ] Database migrations applied
- [ ] Backups tested
- [ ] Secrets managed outside source control
- [ ] Authentication and authorisation tested
- [ ] Sandbox policy verified
- [ ] Logs redact sensitive data
- [ ] Health and readiness checks work
- [ ] Evaluation report published
- [ ] Rollback procedure documented
