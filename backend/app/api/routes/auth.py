import hmac
import logging
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies.auth import DB, CurrentUser, require_csrf_header
from app.core.config import get_settings
from app.core.errors import (
    AppError,
    Conflict,
    NotConfigured,
    NotFound,
    Unauthorized,
    UpstreamError,
)
from app.core.security import (
    create_token,
    decode_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    verify_password,
)
from app.database.models import User
from app.schemas.api import (
    AuthConfigOut,
    Credentials,
    GitHubCredentials,
    GitHubVerifyOut,
    TokenOut,
    UserOut,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])
_attempts: dict[str, deque] = defaultdict(deque)
GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_API_URL = "https://api.github.com"
OAUTH_STATE_COOKIE = "github_oauth_state"
GITHUB_USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


class TooMany(AppError):
    status_code = 429
    code = "RATE_LIMITED"


def throttle(request: Request) -> None:
    """In-memory per-IP limiter suitable for a single local process."""
    host = request.client.host if request.client else "?"
    current = time.monotonic()
    if len(_attempts) > 10_000:
        stale = [k for k, v in _attempts.items() if not v or current - v[-1] > 60]
        for k in stale:
            del _attempts[k]
    seen = _attempts[host]
    while seen and current - seen[0] > 60:
        seen.popleft()
    if len(seen) >= 20:
        raise TooMany("Too many attempts. Wait a minute.")
    seen.append(current)


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        github_login=user.github_login,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        has_github=bool(user.github_id),
        github_token_connected=bool(user.github_access_token_enc),
    )


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _store_github_tokens(user: User, token_data: dict) -> None:
    access_token = token_data.get("access_token")
    if access_token:
        user.github_access_token_enc = encrypt_secret(access_token)
    refresh_token = token_data.get("refresh_token")
    if refresh_token:
        user.github_refresh_token_enc = encrypt_secret(refresh_token)
    now_utc = datetime.now(UTC)
    expires_in = token_data.get("expires_in")
    user.github_token_expires_at = (
        now_utc + timedelta(seconds=int(expires_in)) if expires_in else None
    )
    refresh_expires_in = token_data.get("refresh_token_expires_in")
    if refresh_expires_in:
        user.github_refresh_token_expires_at = now_utc + timedelta(seconds=int(refresh_expires_in))


def _clear_github_tokens(user: User) -> None:
    user.github_access_token_enc = None
    user.github_refresh_token_enc = None
    user.github_token_expires_at = None
    user.github_refresh_token_expires_at = None


def get_valid_github_token(session: DB, user: User) -> str | None:
    """Return a usable decrypted GitHub token, refreshing automatically when expired."""
    token = decrypt_secret(user.github_access_token_enc)
    if not token:
        return None
    expires_at = _as_utc(user.github_token_expires_at)
    if expires_at is None or expires_at > datetime.now(UTC) + timedelta(seconds=60):
        return token

    refresh_token = decrypt_secret(user.github_refresh_token_enc)
    refresh_exp = _as_utc(user.github_refresh_token_expires_at)
    settings = get_settings()
    if (
        not refresh_token
        or not settings.github_oauth_enabled
        or (refresh_exp is not None and refresh_exp <= datetime.now(UTC))
    ):
        _clear_github_tokens(user)
        session.commit()
        return None

    try:
        with httpx.Client(timeout=15) as client:
            resp = client.post(
                GITHUB_TOKEN_URL,
                headers={"Accept": "application/json"},
                data={
                    "client_id": settings.github_client_id,
                    "client_secret": settings.github_client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )
        data = resp.json() if resp.status_code == 200 else {}
    except httpx.HTTPError:
        return None

    if not data.get("access_token"):
        _clear_github_tokens(user)
        session.commit()
        return None
    _store_github_tokens(user, data)
    session.commit()
    return str(data["access_token"])


def issue(response: Response, user: User) -> TokenOut:
    settings = get_settings()
    access = create_token(user.id, user.token_version, "access")
    refresh = create_token(user.id, user.token_version, "refresh")
    common = {"httponly": True, "samesite": "strict", "secure": settings.app_env == "production"}
    response.set_cookie(
        "access_token", access, max_age=settings.access_token_expire_minutes * 60, **common
    )
    response.set_cookie(
        "refresh_token",
        refresh,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/api/v1/auth",
        **common,
    )
    return TokenOut(access_token=access)


def _github_redirect_uri() -> str:
    settings = get_settings()
    if settings.github_redirect_uri:
        return settings.github_redirect_uri
    return f"{settings.frontend_origin.rstrip('/')}/api/v1/auth/github/callback"


def _error_redirect(reason: str) -> RedirectResponse:
    settings = get_settings()
    target = f"{settings.frontend_origin.rstrip('/')}/?{urlencode({'auth_error': reason})}"
    response = RedirectResponse(url=target, status_code=302)
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/api/v1/auth/github")
    return response


def _fetch_github_profile(
    access_token: str,
) -> tuple[str, str, str, bool, str | None, str | None]:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
    }
    with httpx.Client(timeout=15) as client:
        profile_resp = client.get(f"{GITHUB_API_URL}/user", headers=headers)
        if profile_resp.status_code != 200:
            raise UpstreamError("Could not read GitHub profile")
        profile = profile_resp.json()
        github_id = str(profile["id"])
        github_login = str(profile["login"])
        display_name = profile.get("name") or github_login
        avatar_url = profile.get("avatar_url")
        email = profile.get("email")
        email_verified = False

        emails_resp = client.get(f"{GITHUB_API_URL}/user/emails", headers=headers)
        if emails_resp.status_code == 200:
            emails = emails_resp.json()
            if isinstance(emails, list):
                primary = next(
                    (e["email"] for e in emails if e.get("primary") and e.get("verified")),
                    None,
                )
                verified = next((e["email"] for e in emails if e.get("verified")), None)
                if primary or verified:
                    email = primary or verified
                    email_verified = True
        if not email:
            email = f"{github_id}+{github_login}@users.noreply.github.com"
            email_verified = True
        return github_id, github_login, email.lower(), email_verified, display_name, avatar_url


def _upsert_github_user(
    session: DB,
    github_id: str,
    github_login: str,
    email: str,
    email_verified: bool,
    display_name: str | None,
    avatar_url: str | None,
    token_data: dict | None = None,
) -> User:
    # Always match on the stable immutable GitHub numeric ID first.
    user = session.scalar(select(User).where(User.github_id == github_id))
    if user is None:
        existing_email = session.scalar(select(User).where(User.email == email))
        if existing_email is not None:
            if not email_verified or (
                existing_email.github_id is not None and existing_email.github_id != github_id
            ):
                raise Conflict("email_already_linked")
            user = existing_email
            user.github_id = github_id
        else:
            user = User(email=email, password_hash=None, github_id=github_id)
            session.add(user)
    user.github_login = github_login
    user.display_name = display_name
    user.avatar_url = avatar_url
    if token_data:
        _store_github_tokens(user, token_data)
    session.commit()
    session.refresh(user)
    return user


@router.get("/config", response_model=AuthConfigOut)
def auth_config() -> AuthConfigOut:
    return AuthConfigOut(github_oauth_enabled=get_settings().github_oauth_enabled)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return _user_out(user)


@router.post("/github/disconnect", response_model=UserOut)
def github_disconnect(user: CurrentUser, session: DB) -> UserOut:
    """Clear stored encrypted GitHub OAuth tokens for the authenticated user."""
    _clear_github_tokens(user)
    session.commit()
    session.refresh(user)
    return _user_out(user)


@router.get("/github/login")
def github_login() -> RedirectResponse:
    settings = get_settings()
    if not settings.github_oauth_enabled:
        raise NotConfigured(
            "GitHub OAuth is not configured. Set GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET."
        )
    state = secrets.token_urlsafe(32)
    params = urlencode(
        {
            "client_id": settings.github_client_id,
            "redirect_uri": _github_redirect_uri(),
            "scope": "read:user user:email",
            "state": state,
        }
    )
    response = RedirectResponse(url=f"{GITHUB_AUTHORIZE_URL}?{params}", status_code=302)
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        path="/api/v1/auth/github",
    )
    return response


@router.get("/github/callback")
def github_callback(
    request: Request,
    session: DB,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    settings = get_settings()
    if not settings.github_oauth_enabled:
        return _error_redirect("github_not_configured")
    if error:
        return _error_redirect("github_denied")
    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE, "")
    if not code or not state or not cookie_state or not hmac.compare_digest(cookie_state, state):
        return _error_redirect("invalid_state")

    try:
        with httpx.Client(timeout=15) as client:
            token_resp = client.post(
                GITHUB_TOKEN_URL,
                headers={"Accept": "application/json"},
                data={
                    "client_id": settings.github_client_id,
                    "client_secret": settings.github_client_secret,
                    "code": code,
                    "redirect_uri": _github_redirect_uri(),
                },
            )
        if token_resp.status_code != 200:
            return _error_redirect("token_exchange_failed")
        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            return _error_redirect("token_missing")
        github_id, github_login, email, email_verified, display_name, avatar_url = (
            _fetch_github_profile(access_token)
        )
        user = _upsert_github_user(
            session,
            github_id,
            github_login,
            email,
            email_verified,
            display_name,
            avatar_url,
            token_data,
        )
    except Conflict:
        return _error_redirect("email_already_linked")
    except Exception:
        log.exception("github oauth callback failed")
        return _error_redirect("github_auth_failed")

    response = RedirectResponse(url=f"{settings.frontend_origin.rstrip('/')}/", status_code=302)
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/api/v1/auth/github")
    issue(response, user)
    return response


def _lookup_github_user(username: str) -> dict | None:
    """Verify a GitHub username exists via the GitHub API."""
    cleaned = username.strip().lstrip("@")
    if not GITHUB_USERNAME_RE.match(cleaned):
        return None
    headers = {"Accept": "application/vnd.github+json"}
    settings = get_settings()
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    try:
        with httpx.Client(timeout=10) as client:
            resp = client.get(f"{GITHUB_API_URL}/users/{cleaned}", headers=headers)
    except httpx.HTTPError as exc:
        raise UpstreamError("Could not reach GitHub to verify that username") from exc
    if resp.status_code == 404:
        return None
    if resp.status_code == 403:
        raise UpstreamError("GitHub rate limit reached. Try again in a minute.")
    if resp.status_code != 200:
        raise UpstreamError("Could not verify GitHub username right now")
    data = resp.json()
    return {
        "github_id": str(data["id"]),
        "github_login": str(data["login"]),
        "display_name": data.get("name") or str(data["login"]),
        "avatar_url": data.get("avatar_url"),
    }


@router.get("/github/verify", response_model=GitHubVerifyOut, dependencies=[Depends(throttle)])
def verify_github_username(username: str = Query(min_length=1, max_length=40)) -> GitHubVerifyOut:
    cleaned = username.strip().lstrip("@")
    if not GITHUB_USERNAME_RE.match(cleaned):
        return GitHubVerifyOut(exists=False, message="Invalid GitHub username format.")
    profile = _lookup_github_user(cleaned)
    if profile is None:
        return GitHubVerifyOut(exists=False, message=f"GitHub user @{cleaned} does not exist.")
    return GitHubVerifyOut(
        exists=True,
        github_login=profile["github_login"],
        display_name=profile["display_name"],
        avatar_url=profile["avatar_url"],
    )


@router.post("/github-account/register", status_code=201, dependencies=[Depends(throttle)])
def register_with_github_id(body: GitHubCredentials, response: Response, session: DB) -> TokenOut:
    profile = _lookup_github_user(body.github_username)
    if profile is None:
        raise NotFound(f"GitHub user @{body.github_username} does not exist.")
    existing = session.scalar(select(User).where(User.github_id == profile["github_id"]))
    if existing is not None:
        if existing.password_hash is None:
            raise Conflict(
                "This GitHub account already uses GitHub OAuth. Click Continue with GitHub."
            )
        raise Conflict("That GitHub username is already registered.")
    email = f"{profile['github_id']}+{profile['github_login'].lower()}@users.noreply.github.com"
    user = User(
        email=email,
        password_hash=hash_password(body.password),
        github_id=profile["github_id"],
        github_login=profile["github_login"],
        display_name=profile["display_name"],
        avatar_url=profile["avatar_url"],
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        raise Conflict("That GitHub username is already registered.") from exc
    return issue(response, user)


@router.post("/github-account/login", dependencies=[Depends(throttle)])
def login_with_github_id(body: GitHubCredentials, response: Response, session: DB) -> TokenOut:
    # Check with GitHub first so fake/non-existent usernames are caught immediately.
    profile = _lookup_github_user(body.github_username)
    if profile is None:
        raise NotFound(f"GitHub user @{body.github_username} does not exist.")
    user = session.scalar(select(User).where(User.github_id == profile["github_id"]))
    if user is None:
        user = session.scalar(
            select(User).where(func.lower(User.github_login) == profile["github_login"].lower())
        )
    if user is None:
        raise Unauthorized("No Critiqly account found for that GitHub username.")
    if not user.password_hash:
        raise Unauthorized(
            "This account uses GitHub OAuth sign-in. Click Continue with GitHub."
        )
    if not verify_password(user.password_hash, body.password):
        raise Unauthorized("Wrong GitHub username or password.")
    # Keep profile metadata fresh
    user.github_login = profile["github_login"]
    user.display_name = profile["display_name"]
    user.avatar_url = profile["avatar_url"]
    session.commit()
    return issue(response, user)


@router.post("/register", status_code=201, dependencies=[Depends(throttle)])
def register(body: Credentials, response: Response, session: DB) -> TokenOut:
    user = User(email=body.email.lower(), password_hash=hash_password(body.password))
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        raise Conflict("That email is already registered") from exc
    return issue(response, user)


@router.post("/login", dependencies=[Depends(throttle)])
def login(body: Credentials, response: Response, session: DB) -> TokenOut:
    user = session.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not user.password_hash or not verify_password(user.password_hash, body.password):
        raise Unauthorized("Wrong email or password")
    return issue(response, user)


@router.post("/refresh", dependencies=[Depends(require_csrf_header)])
def refresh(request: Request, response: Response, session: DB) -> TokenOut:
    user_id, version = decode_token(request.cookies.get("refresh_token", ""), "refresh")
    user = session.get(User, user_id)
    if not user or user.token_version != version:
        raise Unauthorized("Session has ended")
    return issue(response, user)


@router.post("/logout", status_code=204)
def logout(response: Response, user: CurrentUser, session: DB) -> None:
    settings = get_settings()
    common = {"httponly": True, "samesite": "strict", "secure": settings.app_env == "production"}
    user.token_version += 1
    session.commit()
    response.delete_cookie("access_token", **common)
    response.delete_cookie("refresh_token", path="/api/v1/auth", **common)
