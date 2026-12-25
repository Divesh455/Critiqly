import hashlib
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import redact
from app.database.models import Artifact, TaskEvent


def _redact_value(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redact_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(v) for v in value]
    return value


def record_event(session: Session, task_id: uuid.UUID, kind: str, payload: dict) -> None:
    last = session.scalar(
        select(func.max(TaskEvent.sequence_number)).where(TaskEvent.task_id == task_id)
    )
    safe = _redact_value(payload)
    session.add(
        TaskEvent(task_id=task_id, sequence_number=(last or 0) + 1, event_type=kind, payload=safe)
    )
    session.commit()


def record_artifact(session: Session, task_id: uuid.UUID, kind: str, content: str) -> None:
    folder = get_settings().artifact_root / "tasks" / str(task_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{kind}.txt"
    path.write_bytes(content.encode())
    path.chmod(0o600)
    session.add(
        Artifact(
            task_id=task_id,
            artifact_type=kind,
            storage_path=str(path.relative_to(get_settings().artifact_root)),
            content_hash=hashlib.sha256(content.encode()).hexdigest(),
        )
    )
    session.commit()
