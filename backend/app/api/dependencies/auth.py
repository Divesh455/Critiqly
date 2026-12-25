from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_token
from app.database.models import User
from app.database.session import get_session

DB = Annotated[Session, Depends(get_session)]
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def require_csrf_header(request: Request) -> None:
    """Cross-site pages cannot set this header without passing CORS."""
    if request.headers.get("x-requested-with") != "critiqly":
        raise Forbidden("Missing X-Requested-With header")


def current_user(request: Request, session: DB) -> User:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        token = header[7:]
    else:
        token = request.cookies.get("access_token", "")
        if request.method not in SAFE_METHODS:
            require_csrf_header(request)
    if not token:
        raise Unauthorized("Sign in first")
    user_id, version = decode_token(token, "access")
    user = session.get(User, user_id)
    if not user or user.token_version != version:
        raise Unauthorized("Session has ended")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
