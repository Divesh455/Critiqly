from unittest.mock import patch

from app.database.models import Repository, User, Workspace
from app.database.session import session_factory
from app.rag.indexer import index_repository
from tests.conftest import indexed_repo, signup
from tests.fakes import FakeEmbedder


def test_phase4_general_chat_without_repo(client, monkeypatch):
    def boom(self, text):
        raise AssertionError("Embeddings must not run for general chat without a repo")

    monkeypatch.setattr(FakeEmbedder, "embed_query", boom)
    headers = signup(client, "general@example.com")

    resp = client.post(
        "/api/v1/chat/query",
        headers=headers,
        json={"input_text": "Explain Python decorators"},
    )
    assert resp.status_code == 202, resp.text
    task = client.get(f"/api/v1/tasks/{resp.json()['id']}", headers=headers).json()
    assert task["status"] == "completed", task
    assert task["repository_id"] is None
    assert task["result"]["source_mode"] == "general_llm"

    events = client.get(f"/api/v1/tasks/{task['id']}/events", headers=headers).json()
    assert not any(e["event_type"].startswith("tool.") for e in events)

    convs = client.get("/api/v1/chat/conversations", headers=headers).json()
    assert len(convs) == 1
    assert convs[0]["repository_id"] is None


def test_phase4_mcp_only_rag_only_and_hybrid_modes(client, tmp_path):
    headers = signup(client, "router@example.com")
    local_repo = indexed_repo(client, headers)

    # 1. Pure RAG query
    rag_resp = client.post(
        "/api/v1/chat/query",
        headers=headers,
        json={"repository_id": local_repo, "input_text": "explain parse_date"},
    )
    assert rag_resp.status_code == 202
    rag_task = client.get(f"/api/v1/tasks/{rag_resp.json()['id']}", headers=headers).json()
    assert rag_task["result"]["source_mode"] == "rag", rag_task

    # 2. Remote GitHub repo (no local clone): tree MCP + hybrid RAG+MCP
    me = client.get("/api/v1/auth/me", headers=headers).json()
    with session_factory()() as db:
        user = db.get(User, __import__("uuid").UUID(me["id"]))
        ws = Workspace(owner_id=user.id, name="gh-ws")
        db.add(ws)
        db.flush()
        gh_repo = Repository(
            workspace_id=ws.id,
            provider="github",
            name="octocat/demo",
            relative_path="github:12345",
            github_repo_id="12345",
            github_owner="octocat",
            github_repo="demo",
            repository_full_name="octocat/demo",
            index_status="ready",
        )
        db.add(gh_repo)
        db.commit()
        repo_dir = tmp_path / "demo"
        repo_dir.mkdir()
        (repo_dir / "auth.py").write_text("def verify_auth(tok):\n    return bool(tok)\n")
        index_repository(db, gh_repo, repo_dir, FakeEmbedder(), owner_id=user.id, commit_sha="111")
        gh_repo_id = str(gh_repo.id)

    called_tools = []

    def fake_mcp(server, tool, arguments, root, **kwargs):
        called_tools.append((server, tool))
        if tool == "get_tree":
            return {"files": ["README.md", "auth.py"]}
        if tool == "list_issues":
            return {"items": [{"number": 7, "title": "Auth bug", "is_pull_request": False}]}
        return {}

    from app.graphs.checkpoints import get_checkpointer
    from app.graphs.workflow import Deps, build_graph
    from app.services import task_service
    from tests.fakes import FakeLLM

    with patch.object(
        task_service,
        "get_graph",
        lambda: build_graph(
            Deps(session_factory(), FakeLLM(), FakeEmbedder(), call_tool=fake_mcp),
            get_checkpointer(),
        ),
    ):
        # MCP-only via GitHub get_tree (no local clone needed!)
        mcp_resp = client.post(
            "/api/v1/chat/query",
            headers=headers,
            json={"repository_id": gh_repo_id, "input_text": "folder structure of repo"},
        )
        assert mcp_resp.status_code == 202
        mcp_task = client.get(f"/api/v1/tasks/{mcp_resp.json()['id']}", headers=headers).json()
        assert mcp_task["result"]["source_mode"] == "mcp", mcp_task
        assert ("github", "get_tree") in called_tools

        # Hybrid RAG + live GitHub MCP issues
        hybrid_resp = client.post(
            "/api/v1/chat/query",
            headers=headers,
            json={
                "repository_id": gh_repo_id,
                "input_text": "explain auth and list open GitHub issues",
            },
        )
        assert hybrid_resp.status_code == 202
        hyb_task = client.get(f"/api/v1/tasks/{hybrid_resp.json()['id']}", headers=headers).json()
        assert hyb_task["result"]["source_mode"] == "hybrid", hyb_task
        assert ("github", "list_issues") in called_tools
