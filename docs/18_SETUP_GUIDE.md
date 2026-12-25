# 18 — Setup Guide (Windows)

This is the planned local setup. Execute one phase at a time and verify each before continuing.

## 1. Prerequisites

- Windows 10/11 64-bit
- VS Code
- Git
- Python 3.12
- Node.js LTS
- Docker Desktop with Linux containers
- Ollama

Keep sufficient free disk space for Docker images, database volumes, and model files. On an 8 GB RAM laptop, avoid running unnecessary containers and large models concurrently.

## 2. Create the project

```powershell
mkdir Critiqly
cd Critiqly
git init
```

Create the documented folders before adding application code.

## 3. Python environment

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install --upgrade pip
```

If PowerShell blocks activation, use the documented Windows execution-policy guidance for the current user or invoke the environment's Python executable directly. Do not weaken machine-wide security settings unnecessarily.

## 4. Local models

Install Ollama from its official website, then:

```powershell
ollama --version
ollama pull qwen2.5-coder:3b
ollama pull nomic-embed-text
ollama list
```

Model tags can change. If a tag is unavailable, verify the current official model library and update `03_TECH_STACK.md`.

## 5. Docker verification

```powershell
docker --version
docker compose version
docker info
```

Use Linux containers. Do not mount the Docker socket into agent-controlled containers.

## 6. Node verification

```powershell
node --version
npm --version
```

## 7. Environment file

Copy `.env.example` to `.env` only after the template is created. Fill local development values. Never commit `.env`.

## 8. Verification

At the end of Phase 1:
- backend health endpoint responds
- frontend loads
- PostgreSQL accepts a local connection
- migrations apply
- tests run
- Ollama model responds
- no paid API key is required

## 9. Resource guidance

Use one model at a time, small context windows, limited retrieval chunks, and short tasks. Close other memory-heavy applications while indexing or running containers.
