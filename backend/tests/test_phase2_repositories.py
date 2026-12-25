from unittest.mock import MagicMock, patch

from app.core.security import encrypt_secret
from app.database.models import User
from app.database.session import session_factory
from tests.conftest import signup


def test_phase2_browse_repos_uses_user_oauth_token(client):
    headers = signup(client, "ghrepos@example.com")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    with session_factory()() as db:
        user = db.get(User, __import__("uuid").UUID(me["id"]))
        user.github_id = "888888"
        user.github_login = "phase2dev"
        user.github_access_token_enc = encrypt_secret("ghu_user_token_abc")
        db.commit()

    captured = {}

    def fake_get(url, headers=None, params=None):
        captured["url"] = url
        captured["auth"] = (headers or {}).get("Authorization")
        return MagicMock(
            status_code=200,
            json=lambda: [
                {
                    "id": 1001,
                    "full_name": "phase2dev/private-app",
                    "owner": {"login": "phase2dev"},
                    "name": "private-app",
                    "default_branch": "main",
                    "description": "Secret app",
                    "language": "Python",
                    "private": True,
                    "html_url": "https://github.com/phase2dev/private-app",
                }
            ],
        )

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.get.side_effect = fake_get

    with patch("app.services.repository_service.httpx.Client", return_value=fake_client):
        resp = client.get("/api/v1/github/repos", headers=headers)

    assert resp.status_code == 200
    assert captured["url"].endswith("/user/repos")
    assert captured["auth"] == "Bearer ghu_user_token_abc"
    items = resp.json()
    assert len(items) == 1
    assert items[0]["github_repo_id"] == "1001"
    assert items[0]["private"] is True
    assert items[0]["default_branch"] == "main"


def test_phase2_import_saves_metadata_blocks_private_and_enforces_ownership(client):
    alice = signup(client, "alice-p2@example.com")
    bob = signup(client, "bob-p2@example.com")
    ws = client.post("/api/v1/workspaces", json={"name": "alice-ws"}, headers=alice).json()

    # Private repo without access -> 404
    denied_client = MagicMock()
    denied_client.__enter__.return_value = denied_client
    denied_client.get.return_value = MagicMock(status_code=404, json=lambda: {})
    with patch("app.services.repository_service.httpx.Client", return_value=denied_client):
        denied = client.post(
            f"/api/v1/workspaces/{ws['id']}/repositories/github",
            json={"repo": "secret/private-repo", "auto_index": False},
            headers=alice,
        )
    assert denied.status_code == 404

    # Allowed repo -> saves stable github_repo_id, full name, branch, is_private
    meta = {
        "github_repo_id": "909090",
        "github_owner": "alice",
        "github_repo": "cool-api",
        "repository_full_name": "alice/cool-api",
        "default_branch": "develop",
        "is_private": True,
    }
    with (
        patch("app.services.repository_service.fetch_github_repo_metadata", return_value=meta),
        patch("app.services.repository_service.clone_github_repo", return_value="demo_repo"),
    ):
        created = client.post(
            f"/api/v1/workspaces/{ws['id']}/repositories/github",
            json={"repo": "alice/cool-api", "auto_index": False},
            headers=alice,
        )
        assert created.status_code == 201, created.text
        repo = created.json()
        assert repo["github_repo_id"] == "909090"
        assert repo["repository_full_name"] == "alice/cool-api"
        assert repo["default_branch"] == "develop"
        assert repo["is_private"] is True

        # Duplicate github_repo_id blocked even under a different slug
        dup = client.post(
            f"/api/v1/workspaces/{ws['id']}/repositories/github",
            json={"repo": "alice/renamed-api", "auto_index": False},
            headers=alice,
        )
        assert dup.status_code == 409

    # Bob cannot access, index, or delete Alice's repo
    rid = repo["id"]
    assert client.get(f"/api/v1/repositories/{rid}", headers=bob).status_code == 404
    assert client.post(f"/api/v1/repositories/{rid}/index", headers=bob).status_code == 404
    assert client.delete(f"/api/v1/repositories/{rid}", headers=bob).status_code == 404


def test_list_user_github_repos_falls_back_to_public_without_leaking_server_token(monkeypatch):
    from app.core.config import get_settings
    from app.services import repository_service as rs

    monkeypatch.setattr(get_settings(), "github_token", "ghp_server_owner_token")
    calls = []

    def fake_get(url, headers=None, params=None):
        calls.append((url, (headers or {}).get("Authorization")))
        if url.endswith("/user/repos"):
            return MagicMock(status_code=403, json=lambda: {})
        return MagicMock(
            status_code=200,
            json=lambda: [
                {
                    "id": 2002,
                    "full_name": "otheruser/public-app",
                    "owner": {"login": "otheruser"},
                    "name": "public-app",
                    "default_branch": "main",
                    "description": None,
                    "language": "TypeScript",
                    "private": False,
                    "html_url": "https://github.com/otheruser/public-app",
                }
            ],
        )

    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.get.side_effect = fake_get

    with patch("app.services.repository_service.httpx.Client", return_value=fake_client):
        # Case 1: GitHub App user token returns 403 -> falls back to /users/otheruser/repos
        repos = rs.list_user_github_repos("otheruser", user_token="ghu_no_install")
        assert len(repos) == 1
        assert repos[0]["full_name"] == "otheruser/public-app"
        assert calls[0] == ("https://api.github.com/user/repos", "Bearer ghu_no_install")
        assert calls[1][0] == "https://api.github.com/users/otheruser/repos"

        # Case 2: No user token -> NEVER calls /user/repos with the server owner's PAT
        calls.clear()
        repos2 = rs.list_user_github_repos("otheruser", user_token=None)
        assert len(repos2) == 1
        assert len(calls) == 1
        assert calls[0][0] == "https://api.github.com/users/otheruser/repos"
