import os
import shutil
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_tmp = Path(tempfile.mkdtemp(prefix="critiqly-test-"))
# TEST_DATABASE_URL points the suite at a throwaway PostgreSQL database instead of SQLite
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_tmp}/app.db")
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-0123456789-abcdefgh"
os.environ["WORKSPACE_ROOT"] = str(_tmp / "workspace")
os.environ["ARTIFACT_ROOT"] = str(_tmp / "artifacts")

from fastapi.testclient import TestClient  # noqa: E402

from app.api.routes import auth  # noqa: E402
from app.database.models import Base  # noqa: E402
from app.database.session import get_engine, session_factory  # noqa: E402
from app.graphs.checkpoints import get_checkpointer  # noqa: E402
from app.graphs.workflow import Deps, build_graph  # noqa: E402
from app.main import app  # noqa: E402
from app.services import repository_service, task_service  # noqa: E402
from tests.fakes import FakeEmbedder, FakeLLM  # noqa: E402


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def client(llm, monkeypatch):
    with get_engine().begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    auth._attempts.clear()
    workspace = _tmp / "workspace" / "demo_repo"
    shutil.rmtree(workspace, ignore_errors=True)
    shutil.copytree(ROOT / "workspace" / "demo_repo", workspace)
    monkeypatch.setattr(repository_service, "get_embedder", FakeEmbedder)
    monkeypatch.setattr(
        task_service,
        "get_graph",
        lambda: build_graph(Deps(session_factory(), llm, FakeEmbedder()), get_checkpointer()),
    )
    with TestClient(app) as test_client:
        yield test_client


def signup(client, email="dev@example.com") -> dict:
    reply = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "a-long-password"}
    )
    assert reply.status_code == 201, reply.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


def indexed_repo(client, headers) -> str:
    workspace = client.post("/api/v1/workspaces", json={"name": "w"}, headers=headers).json()
    repo = client.post(
        f"/api/v1/workspaces/{workspace['id']}/repositories",
        json={"name": "demo", "path": "demo_repo"},
        headers=headers,
    ).json()
    client.post(f"/api/v1/repositories/{repo['id']}/index", headers=headers)
    status = client.get(f"/api/v1/repositories/{repo['id']}/index-status", headers=headers).json()
    assert status["status"] == "ready", status
    return repo["id"]
