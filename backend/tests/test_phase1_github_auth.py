from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from sqlalchemy import select

from app.api.routes.auth import get_valid_github_token
from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret, hash_password
from app.database.models import User
from app.database.session import session_factory


def _mock_oauth_httpx(token_payload: dict, profile: dict, emails: list[dict] | None = None):
    fake_client = MagicMock()
    fake_client.__enter__.return_value = fake_client
    fake_client.post.return_value = MagicMock(status_code=200, json=lambda: token_payload)

    def fake_get(url, headers=None):
        if url.endswith("/user/emails"):
            return MagicMock(status_code=200, json=lambda: emails or [])
        return MagicMock(status_code=200, json=lambda: profile)

    fake_client.get.side_effect = fake_get
    return fake_client


def _enable_oauth(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "github_client_id", "phase1-client-id")
    monkeypatch.setattr(settings, "github_client_secret", "phase1-client-secret")


def test_phase1_oauth_register_refresh_and_rename_by_github_id(client, monkeypatch):
    _enable_oauth(monkeypatch)
    login = client.get("/api/v1/auth/github/login", follow_redirects=False)
    state = login.cookies.get("github_oauth_state")
    assert login.status_code == 302 and state

    fake = _mock_oauth_httpx(
        token_payload={
            "access_token": "ghu_initial_access",
            "refresh_token": "ghr_initial_refresh",
            "expires_in": 28800,
            "refresh_token_expires_in": 15897600,
        },
        profile={
            "id": 424242,
            "login": "first-handle",
            "name": "Dev One",
            "email": "dev1@example.com",
            "avatar_url": "https://avatars.githubusercontent.com/u/424242",
        },
        emails=[{"email": "dev1@example.com", "primary": True, "verified": True}],
    )
    with patch("app.api.routes.auth.httpx.Client", return_value=fake):
        cb = client.get(
            f"/api/v1/auth/github/callback?code=c1&state={state}",
            follow_redirects=False,
        )
    assert cb.status_code == 302
    assert "auth_error" not in cb.headers["location"]

    # /auth/me shows profile and never leaks tokens
    me = client.get("/api/v1/auth/me", headers={"X-Requested-With": "critiqly"})
    assert me.status_code == 200
    body = me.json()
    assert body["github_login"] == "first-handle"
    assert body["has_github"] is True
    assert body["github_token_connected"] is True
    assert "ghu_initial_access" not in str(body)
    assert "ghr_initial_refresh" not in str(body)

    # DB stores encrypted access + refresh tokens and expiry timestamps
    with session_factory()() as db:
        user = db.scalar(select(User).where(User.github_id == "424242"))
        assert user is not None
        assert decrypt_secret(user.github_access_token_enc) == "ghu_initial_access"
        assert decrypt_secret(user.github_refresh_token_enc) == "ghr_initial_refresh"
        assert user.github_token_expires_at is not None
        assert user.github_refresh_token_expires_at is not None

        # Force expiry and verify automatic token refresh
        user.github_token_expires_at = datetime.now(UTC) - timedelta(seconds=10)
        db.commit()
        refresh_client = MagicMock()
        refresh_client.__enter__.return_value = refresh_client
        refresh_client.post.return_value = MagicMock(
            status_code=200,
            json=lambda: {
                "access_token": "ghu_refreshed_access",
                "refresh_token": "ghr_refreshed_refresh",
                "expires_in": 28800,
            },
        )
        with patch("app.api.routes.auth.httpx.Client", return_value=refresh_client):
            fresh = get_valid_github_token(db, user)
        assert fresh == "ghu_refreshed_access"
        assert decrypt_secret(user.github_access_token_enc) == "ghu_refreshed_access"
        assert decrypt_secret(user.github_refresh_token_enc) == "ghr_refreshed_refresh"

    # Existing user logs in again with renamed GitHub handle -> matched by stable github_id
    login2 = client.get("/api/v1/auth/github/login", follow_redirects=False)
    state2 = login2.cookies.get("github_oauth_state")
    fake2 = _mock_oauth_httpx(
        token_payload={"access_token": "ghu_second_access", "expires_in": 28800},
        profile={
            "id": 424242,
            "login": "renamed-handle",
            "name": "Dev One Renamed",
            "email": "dev1@example.com",
            "avatar_url": None,
        },
        emails=[{"email": "dev1@example.com", "primary": True, "verified": True}],
    )
    with patch("app.api.routes.auth.httpx.Client", return_value=fake2):
        cb2 = client.get(
            f"/api/v1/auth/github/callback?code=c2&state={state2}",
            follow_redirects=False,
        )
    assert cb2.status_code == 302
    with session_factory()() as db:
        users = db.scalars(select(User)).all()
        assert len(users) == 1
        assert users[0].github_login == "renamed-handle"

    # Disconnect clears stored encrypted tokens
    disc = client.post("/api/v1/auth/github/disconnect", headers={"X-Requested-With": "critiqly"})
    assert disc.status_code == 200
    assert disc.json()["github_token_connected"] is False


def test_phase1_oauth_failures_and_unverified_email_blocked(client, monkeypatch):
    _enable_oauth(monkeypatch)

    # Seed existing local user with email
    with session_factory()() as db:
        db.add(User(email="victim@example.com", password_hash=hash_password("a-long-password")))
        db.commit()

    # 1. User denied authorization
    denied = client.get(
        "/api/v1/auth/github/callback?error=access_denied", follow_redirects=False
    )
    assert denied.status_code == 302 and "auth_error=github_denied" in denied.headers["location"]

    # 2. Invalid CSRF state
    bad_state = client.get(
        "/api/v1/auth/github/callback?code=abc&state=bad", follow_redirects=False
    )
    assert (
        bad_state.status_code == 302
        and "auth_error=invalid_state" in bad_state.headers["location"]
    )

    # 3. Token exchange failure
    login = client.get("/api/v1/auth/github/login", follow_redirects=False)
    state = login.cookies.get("github_oauth_state")
    fail_client = MagicMock()
    fail_client.__enter__.return_value = fail_client
    fail_client.post.return_value = MagicMock(status_code=500, json=lambda: {})
    with patch("app.api.routes.auth.httpx.Client", return_value=fail_client):
        cb_fail = client.get(
            f"/api/v1/auth/github/callback?code=abc&state={state}", follow_redirects=False
        )
    assert "auth_error=token_exchange_failed" in cb_fail.headers["location"]

    # 4. Unverified GitHub email must NOT take over existing local account
    login2 = client.get("/api/v1/auth/github/login", follow_redirects=False)
    state2 = login2.cookies.get("github_oauth_state")
    takeover = _mock_oauth_httpx(
        token_payload={"access_token": "ghu_attacker"},
        profile={"id": 999999, "login": "attacker", "email": "victim@example.com"},
        emails=[{"email": "victim@example.com", "primary": True, "verified": False}],
    )
    with patch("app.api.routes.auth.httpx.Client", return_value=takeover):
        cb_block = client.get(
            f"/api/v1/auth/github/callback?code=abc&state={state2}", follow_redirects=False
        )
    assert "auth_error=email_already_linked" in cb_block.headers["location"]

    # 5. Revoked refresh token clears stored tokens cleanly
    with session_factory()() as db:
        user = User(
            email="revoked@example.com",
            github_id="555555",
            github_access_token_enc=encrypt_secret("ghu_old"),
            github_refresh_token_enc=encrypt_secret("ghr_revoked"),
            github_token_expires_at=datetime.now(UTC) - timedelta(minutes=5),
        )
        db.add(user)
        db.commit()
        revoked_client = MagicMock()
        revoked_client.__enter__.return_value = revoked_client
        revoked_client.post.return_value = MagicMock(
            status_code=200, json=lambda: {"error": "bad_refresh_token"}
        )
        with patch("app.api.routes.auth.httpx.Client", return_value=revoked_client):
            assert get_valid_github_token(db, user) is None
        assert user.github_access_token_enc is None
        assert user.github_refresh_token_enc is None
