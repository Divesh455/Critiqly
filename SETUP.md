# Run Critiqly on Windows (PowerShell)

Install first: Python 3.12, Node.js LTS (22+), Docker Desktop (Linux containers), Ollama, Git.

## 1. Models
```powershell
ollama pull qwen2.5-coder:3b
ollama pull nomic-embed-text
```
If a tag is not available, pick another from the Ollama library and set it in `.env`.

## 2. Backend (from the Critiqly folder)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.lock
python scripts\generate_env.py          # creates .env with random secrets
docker compose up -d db
docker build -t critiqly-sandbox:latest -f infrastructure\docker\sandbox.Dockerfile infrastructure\docker
$env:PYTHONPATH = "$PWD\backend;$PWD"
alembic -c backend\alembic.ini upgrade head
uvicorn app.main:app --port 8000
```
API docs: http://127.0.0.1:8000/docs

## 3. Frontend (second terminal)
```powershell
cd frontend
npm ci
npm run dev
```
Open http://localhost:5173.

## 4. Try the demo
1. Create an account, then click **Add repository** (`demo_repo`) and **Index**.
2. Choose **Investigate a bug**: `CSV import fails when a row has an empty date`.
3. Read the diff, click **Approve patch**, and check the test result.

To use your own project, copy it into `workspace\` and add it by folder name.

## Checks
```powershell
ruff check .
cd backend; python -m pytest -q; cd ..
python evaluation\benchmarks\retrieval.py
```
Tests use a fake model and SQLite, so they do not need Ollama. To test against PostgreSQL,
set `TEST_DATABASE_URL` to an **empty throwaway** database: the tests drop all tables.

## Common problems
- `JWT_SECRET_KEY must be ...`: run `scripts\generate_env.py`.
- `Is Ollama running`: run `ollama list` and check the model names in `.env`.
- Tests show `error` / "No such image": build the sandbox image (step 2).
- Port 5432 busy: change the port in `docker-compose.yml` and `DATABASE_URL`.
- Out of memory: close other apps; use a smaller model.
