from unittest.mock import MagicMock, patch

from app.core.security import decrypt_secret, encrypt_secret
from tests.conftest import indexed_repo, signup


def test_secret_encryption_roundtrip():
    raw = "gho_super_secret_token_value"
    enc = encrypt_secret(raw)
    assert enc != raw
    assert raw not in enc
    assert decrypt_secret(enc) == raw
    assert decrypt_secret(None) is None
    assert decrypt_secret("not-a-valid-ciphertext") is None


def test_conversation_threads_and_sse_stream(client, llm):
    headers = signup(client, "thread@example.com")
    repo = indexed_repo(client, headers)

    conv = client.post(
        f"/api/v1/repositories/{repo}/conversations", headers=headers
    )
    assert conv.status_code == 201
    conv_id = conv.json()["id"]

    # First turn auto-titles conversation and invokes LLM router
    t1 = client.post(
        f"/api/v1/repositories/{repo}/tasks",
        headers=headers,
        json={
            "task_type": "auto",
            "conversation_id": conv_id,
            "input_text": "List files and explain parse_date",
        },
    )
    assert t1.status_code == 202
    assert "RouteDecision" in llm.calls
    assert t1.json()["conversation_id"] == conv_id

    # Follow-up turn stays in same conversation
    t2 = client.post(
        f"/api/v1/repositories/{repo}/tasks",
        headers=headers,
        json={
            "task_type": "auto",
            "conversation_id": conv_id,
            "input_text": "What docs mention csv?",
        },
    )
    assert t2.status_code == 202
    assert t2.json()["conversation_id"] == conv_id

    turns = client.get(f"/api/v1/conversations/{conv_id}/tasks", headers=headers).json()
    assert len(turns) == 2

    convs = client.get(f"/api/v1/repositories/{repo}/conversations", headers=headers).json()
    assert convs[0]["title"].startswith("List files")

    # SSE stream emits status and done for completed task
    stream = client.get(f"/api/v1/tasks/{t1.json()['id']}/stream", headers=headers)
    assert stream.status_code == 200
    assert "text/event-stream" in stream.headers["content-type"]
    assert "event: status" in stream.text
    assert "event: done" in stream.text

    # Delete conversation removes it and cascades tasks
    assert client.delete(f"/api/v1/conversations/{conv_id}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/conversations/{conv_id}/tasks", headers=headers).status_code == 404


def test_github_oauth_stores_encrypted_token_only(client):
    from sqlalchemy import select

    from app.core.config import get_settings
    from app.database.models import User
    from app.database.session import session_factory

    settings = get_settings()
    orig_id, orig_sec = settings.github_client_id, settings.github_client_secret
    settings.github_client_id = "test-id"
    settings.github_client_secret = "test-sec"
    try:
        login = client.get("/api/v1/auth/github/login", follow_redirects=False)
        state = login.cookies.get("github_oauth_state")
        fake_client = MagicMock()
        fake_client.__enter__.return_value = fake_client
        fake_client.post.return_value = MagicMock(
            status_code=200, json=lambda: {"access_token": "gho_private_oauth_token"}
        )
        fake_client.get.return_value = MagicMock(
            status_code=200,
            json=lambda: {
                "id": 777111,
                "login": "tokenuser",
                "name": "Token User",
                "email": "tokenuser@example.com",
                "avatar_url": None,
            },
        )
        with patch("app.api.routes.auth.httpx.Client", return_value=fake_client):
            cb = client.get(
                f"/api/v1/auth/github/callback?code=ok&state={state}",
                follow_redirects=False,
            )
        assert cb.status_code == 302
        with session_factory()() as db:
            user = db.scalar(select(User).where(User.github_id == "777111"))
            assert user is not None
            assert user.github_access_token_enc is not None
            assert "gho_private_oauth_token" not in user.github_access_token_enc
            assert decrypt_secret(user.github_access_token_enc) == "gho_private_oauth_token"

        # /auth/me must never expose the token
        me = client.get("/api/v1/auth/me", headers={"X-Requested-With": "critiqly"}).json()
        assert "gho_private_oauth_token" not in str(me)
        assert "github_access_token_enc" not in me
    finally:
        settings.github_client_id, settings.github_client_secret = orig_id, orig_sec


def test_folder_structure_uses_mcp_only_without_embeddings(client, monkeypatch):
    from tests.fakes import FakeEmbedder

    headers = signup(client, "mcp-only@example.com")
    repo = indexed_repo(client, headers)

    # After indexing, fail loudly if any embedding query runs for a folder-structure question
    def boom(self, text):
        raise AssertionError("Embeddings should not be called for folder structure MCP query")

    monkeypatch.setattr(FakeEmbedder, "embed_query", boom)

    resp = client.post(
        f"/api/v1/repositories/{repo}/tasks",
        headers=headers,
        json={"task_type": "auto", "input_text": "What is the folder structure of repo?"},
    )
    assert resp.status_code == 202
    task = client.get(f"/api/v1/tasks/{resp.json()['id']}", headers=headers).json()
    assert task["status"] == "completed", task
    events = client.get(f"/api/v1/tasks/{task['id']}/events", headers=headers).json()
    assert any(
        e["event_type"] == "tool.completed" and e["payload"].get("tool") == "filesystem.list_files"
        for e in events
    ), events

