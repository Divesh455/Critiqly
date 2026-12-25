from unittest.mock import MagicMock, patch

import pytest

from app.core.config import get_settings
from mcp_servers.common import safe_path
from tests.conftest import indexed_repo, signup


def test_auth_config_and_me(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "github_client_id", None)
    monkeypatch.setattr(get_settings(), "github_client_secret", None)
    cfg = client.get("/api/v1/auth/config")
    assert cfg.status_code == 200
    assert cfg.json()["github_oauth_enabled"] is False
    assert client.get("/api/v1/auth/me").status_code == 401

    headers = signup(client, "alice@example.com")
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"
    assert me.json()["has_github"] is False


def test_github_login_unconfigured_returns_503(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "github_client_id", None)
    monkeypatch.setattr(get_settings(), "github_client_secret", None)
    resp = client.get("/api/v1/auth/github/login", follow_redirects=False)
    assert resp.status_code == 503


def test_github_oauth_full_flow(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "github_client_id", "test-client-id")
    monkeypatch.setattr(settings, "github_client_secret", "test-client-secret")
    login = client.get("/api/v1/auth/github/login", follow_redirects=False)
    assert login.status_code == 302
    location = login.headers["location"]
    assert "github.com/login/oauth/authorize" in location
    state = login.cookies.get("github_oauth_state")
    assert state

    # Bad state is rejected safely and clears the state cookie
    bad = client.get(
        "/api/v1/auth/github/callback?code=abc&state=wrong-state",
        follow_redirects=False,
    )
    assert bad.status_code == 302
    assert "auth_error=invalid_state" in bad.headers["location"]

    # Start a fresh login flow for the valid callback check
    login = client.get("/api/v1/auth/github/login", follow_redirects=False)
    state = login.cookies.get("github_oauth_state")
    assert state

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_token = MagicMock(status_code=200)
    fake_token.json.return_value = {"access_token": "gho_fake_token"}
    fake_profile = MagicMock(status_code=200)
    fake_profile.json.return_value = {
        "id": 987654,
        "login": "octocat",
        "name": "Octo Cat",
        "email": "octocat@github.example",
        "avatar_url": "https://avatars.githubusercontent.com/u/987654",
    }
    fake_client.post.return_value = fake_token
    fake_client.get.return_value = fake_profile

    with patch("app.api.routes.auth.httpx.Client", return_value=fake_client):
        cb = client.get(
            f"/api/v1/auth/github/callback?code=valid-code&state={state}",
            follow_redirects=False,
        )
    assert cb.status_code == 302
    assert "auth_error" not in cb.headers["location"]
    assert cb.cookies.get("access_token")

    me = client.get("/api/v1/auth/me", headers={"X-Requested-With": "critiqly"})
    assert me.status_code == 200
    body = me.json()
    assert body["github_login"] == "octocat"
    assert body["has_github"] is True
    assert body["display_name"] == "Octo Cat"

    # GitHub-only user cannot log in with password
    pw_login = client.post(
        "/api/v1/auth/login",
        json={"email": "octocat@github.example", "password": "any-password-123"},
    )
    assert pw_login.status_code == 401


def test_mcp_servers_endpoint_and_auto_routing(client):
    headers = signup(client)
    servers = client.get("/api/v1/mcp/servers", headers=headers)
    assert servers.status_code == 200
    ids = {s["id"] for s in servers.json()}
    assert ids == {"filesystem", "documentation", "github", "testing"}

    repo = indexed_repo(client, headers)

    # Auto mode routes a documentation question to ask_question and runs MCP docs/files tools
    ask = client.post(
        f"/api/v1/repositories/{repo}/tasks",
        headers=headers,
        json={"task_type": "auto", "input_text": "Search the README docs and explain setup"},
    )
    assert ask.status_code == 202
    ask_id = ask.json()["id"]
    ask_task = client.get(f"/api/v1/tasks/{ask_id}", headers=headers).json()
    assert ask_task["status"] == "completed", ask_task
    events = client.get(f"/api/v1/tasks/{ask_id}/events", headers=headers).json()
    classified = next(e for e in events if e["event_type"] == "task.classified")
    assert classified["payload"]["task_type"] == "ask_question"
    assert "documentation" in classified["payload"]["servers"]
    assert any(
        e["event_type"] == "tool.completed" and e["payload"].get("server") == "documentation"
        for e in events
    ), events

    # Auto mode routes a bug query to investigate_issue
    bug = client.post(
        f"/api/v1/repositories/{repo}/tasks",
        headers=headers,
        json={
            "task_type": "auto",
            "input_text": "Bug: CSV import fails on an empty date",
            "options": {"run_tests": False},
        },
    )
    assert bug.status_code == 202
    bug_task = client.get(f"/api/v1/tasks/{bug.json()['id']}", headers=headers).json()
    assert bug_task["status"] == "awaiting_approval", bug_task


def test_mcp_common_blocks_extra_secret_files(tmp_path, monkeypatch):
    monkeypatch.setenv("CRITIQLY_ALLOWED_ROOT", str(tmp_path))
    for bad in (".netrc", ".npmrc", ".pypirc", "cert.p12", "env/vars.py", "build/out.txt"):
        with pytest.raises(ValueError):
            safe_path(bad)


def test_github_username_verify_register_and_login(client):
    def fake_lookup(username: str):
        if username.lower() == "octocat":
            return {
                "github_id": "583231",
                "github_login": "octocat",
                "display_name": "The Octocat",
                "avatar_url": "https://avatars.githubusercontent.com/u/583231",
            }
        return None

    with patch("app.api.routes.auth._lookup_github_user", side_effect=fake_lookup):
        # Verify rejects non-existent username
        missing = client.get("/api/v1/auth/github/verify?username=no-such-user-xyz")
        assert missing.status_code == 200
        assert missing.json()["exists"] is False

        # Verify accepts real username
        found = client.get("/api/v1/auth/github/verify?username=octocat")
        assert found.status_code == 200
        assert found.json()["exists"] is True
        assert found.json()["github_login"] == "octocat"

        # Register rejects fake GitHub username
        bad_reg = client.post(
            "/api/v1/auth/github-account/register",
            json={"github_username": "no-such-user-xyz", "password": "strong-password-123"},
        )
        assert bad_reg.status_code == 404

        # Register succeeds for real username
        reg = client.post(
            "/api/v1/auth/github-account/register",
            json={"github_username": "octocat", "password": "strong-password-123"},
        )
        assert reg.status_code == 201
        me = client.get("/api/v1/auth/me", headers={"X-Requested-With": "critiqly"})
        assert me.status_code == 200
        assert me.json()["github_login"] == "octocat"

        # Duplicate registration fails
        dup = client.post(
            "/api/v1/auth/github-account/register",
            json={"github_username": "octocat", "password": "strong-password-123"},
        )
        assert dup.status_code == 409

        # Login rejects fake username before password check
        bad_user = client.post(
            "/api/v1/auth/github-account/login",
            json={"github_username": "no-such-user-xyz", "password": "strong-password-123"},
        )
        assert bad_user.status_code == 404

        # Login rejects wrong password
        bad_pw = client.post(
            "/api/v1/auth/github-account/login",
            json={"github_username": "octocat", "password": "wrong-password-123"},
        )
        assert bad_pw.status_code == 401

        # Login succeeds with real username + right password
        ok = client.post(
            "/api/v1/auth/github-account/login",
            json={"github_username": "octocat", "password": "strong-password-123"},
        )
        assert ok.status_code == 200


def test_parse_github_repo_and_import_delete(client):
    from app.core.errors import AppError
    from app.services import repository_service as rs

    assert rs.parse_github_repo("octocat/hello-world") == ("octocat", "hello-world")
    assert rs.parse_github_repo("Kino", default_owner="Divesh455") == ("Divesh455", "Kino")
    assert rs.parse_github_repo("Kino.git", default_owner="Divesh455") == ("Divesh455", "Kino")
    assert rs.parse_github_repo("https://github.com/octocat/hello-world.git") == (
        "octocat",
        "hello-world",
    )
    for bad in (
        "http://github.com/octocat/repo",
        "https://evil.example/octocat/repo",
        "file:///etc/passwd",
        "../escape",
        "only-one-part",
    ):
        with pytest.raises(AppError):
            rs.parse_github_repo(bad)

    headers = signup(client, "importer@example.com")
    ws = client.post("/api/v1/workspaces", json={"name": "main"}, headers=headers).json()

    with (
        patch(
            "app.services.repository_service.fetch_github_repo_metadata",
            return_value={
                "github_repo_id": "123456",
                "github_owner": "octocat",
                "github_repo": "hello-world",
                "repository_full_name": "octocat/hello-world",
                "default_branch": "main",
                "is_private": False,
            },
        ),
        patch(
            "app.services.repository_service.clone_github_repo",
            return_value="demo_repo",
        ),
    ):
        imported = client.post(
            f"/api/v1/workspaces/{ws['id']}/repositories/github",
            json={"repo": "https://github.com/octocat/hello-world", "auto_index": False},
            headers=headers,
        )
        assert imported.status_code == 201, imported.text
        data = imported.json()
        assert data["provider"] == "github"
        assert data["name"] == "octocat/hello-world"
        assert data["github_owner"] == "octocat"
        assert data["github_repo"] == "hello-world"

        # Duplicate import rejected cleanly
        dup = client.post(
            f"/api/v1/workspaces/{ws['id']}/repositories/github",
            json={"repo": "octocat/hello-world", "auto_index": False},
            headers=headers,
        )
        assert dup.status_code == 409

    deleted = client.delete(f"/api/v1/repositories/{data['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/repositories/{data['id']}", headers=headers).status_code == 404


def test_greeting_skips_mcp_and_answers_simply(client):
    headers = signup(client, "chat@example.com")
    repo = indexed_repo(client, headers)

    for greeting in ("hi", "hii", "thanks"):
        resp = client.post(
            f"/api/v1/repositories/{repo}/tasks",
            headers=headers,
            json={"task_type": "auto", "input_text": greeting},
        )
        assert resp.status_code == 202, resp.text
        task_id = resp.json()["id"]
        task = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()
        assert task["status"] == "completed", task
        assert task["result"]["outcome"] == "chat"
        assert task["result"]["answer"]

        events = client.get(f"/api/v1/tasks/{task_id}/events", headers=headers).json()
        classified = next(e for e in events if e["event_type"] == "task.classified")
        assert classified["payload"]["task_type"] == "chat"
        assert classified["payload"]["servers"] == []
        assert not any(e["event_type"].startswith("tool.") for e in events), events


def test_windows_readonly_rmtree_and_healthy_clone_check(tmp_path):
    import os
    import stat

    from app.services.repository_service import _is_healthy_clone, _rmtree

    corrupt = tmp_path / "corrupt_repo"
    pack_dir = corrupt / ".git" / "objects" / "pack"
    pack_dir.mkdir(parents=True)
    ro_file = pack_dir / "pack-test.pack"
    ro_file.write_bytes(b"data")
    os.chmod(ro_file, stat.S_IREAD)
    assert _is_healthy_clone(corrupt) is False

    _rmtree(corrupt)
    assert not corrupt.exists()

    healthy = tmp_path / "healthy_repo"
    (healthy / ".git").mkdir(parents=True)
    (healthy / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (healthy / "README.md").write_text("# Hello\n")
    assert _is_healthy_clone(healthy) is True




