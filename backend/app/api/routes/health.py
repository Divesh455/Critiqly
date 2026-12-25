from fastapi import APIRouter
from sqlalchemy import text

from app.api.dependencies.auth import DB

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict:
    return {"status": "ok"}


@router.get("/ready")
def ready(session: DB) -> dict:
    session.execute(text("SELECT 1"))
    return {"status": "ready"}
