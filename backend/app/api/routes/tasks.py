import json
import time
import uuid

from fastapi import APIRouter, BackgroundTasks, Query
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy import func, select, update

from app.agents.prompts import PROMPT_VERSION
from app.api.dependencies.auth import DB, CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.database.models import Approval, Artifact, Conversation, Task, TaskEvent, now
from app.database.session import session_factory
from app.graphs.workflow import WORKFLOW_VERSION
from app.schemas.api import (
    ApprovalOut,
    ArtifactOut,
    ChatQueryIn,
    ConversationOut,
    Decision,
    EventOut,
    TaskIn,
    TaskOut,
)
from app.services import stream_broker, task_service
from app.services.events import record_event
from app.services.repository_service import owned_repository

router = APIRouter(tags=["tasks"])
ACTIVE = ("queued", "running", "awaiting_approval")


def owned_task(session, user_id: uuid.UUID, task_id: uuid.UUID) -> Task:
    task = session.scalar(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    if not task:
        raise NotFound("Task not found")
    return task


def owned_conversation(session, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
    conv = session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
    )
    if not conv:
        raise NotFound("Conversation not found")
    return conv


@router.get("/chat/conversations", response_model=list[ConversationOut])
def list_general_conversations(user: CurrentUser, session: DB):
    return session.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id, Conversation.repository_id.is_(None))
        .order_by(Conversation.created_at.desc())
        .limit(50)
    ).all()


@router.post("/chat/conversations", status_code=201, response_model=ConversationOut)
def create_general_conversation(user: CurrentUser, session: DB):
    conv = Conversation(user_id=user.id, repository_id=None, title="New chat")
    session.add(conv)
    session.commit()
    session.refresh(conv)
    return conv


@router.post("/chat/query", status_code=202, response_model=TaskOut)
def chat_query(
    body: ChatQueryIn,
    background: BackgroundTasks,
    user: CurrentUser,
    session: DB,
):
    """Unified query endpoint: general LLM chat when repository_id is omitted."""
    if body.repository_id is not None:
        return create_task(
            body.repository_id,
            TaskIn(
                task_type=body.task_type,
                input_text=body.input_text,
                conversation_id=body.conversation_id,
                options=body.options,
            ),
            background,
            user,
            session,
        )
    active = session.scalar(
        select(func.count())
        .select_from(Task)
        .where(Task.user_id == user.id, Task.status.in_(("queued", "running")))
    )
    if active >= 3:
        raise Conflict("Too many tasks in progress")
    conv_id = body.conversation_id
    if conv_id is not None:
        conv = owned_conversation(session, user.id, conv_id)
        if conv.title == "New chat":
            conv.title = body.input_text.strip()[:80]
    else:
        conv = Conversation(
            user_id=user.id,
            repository_id=None,
            title=body.input_text.strip()[:80] or "New chat",
        )
        session.add(conv)
        session.flush()
        conv_id = conv.id
    task = Task(
        user_id=user.id,
        repository_id=None,
        conversation_id=conv_id,
        task_type="chat",
        input_text=body.input_text,
        run_tests=False,
        workflow_version=f"{WORKFLOW_VERSION}.{PROMPT_VERSION}",
        chat_model=get_settings().active_chat_model,
    )
    session.add(task)
    session.commit()
    record_event(session, task.id, "task.created", {"source_mode": "general_llm"})
    background.add_task(task_service.run_task, task.id)
    return task


@router.get("/repositories/{repository_id}/conversations", response_model=list[ConversationOut])
def list_conversations(repository_id: uuid.UUID, user: CurrentUser, session: DB):
    owned_repository(session, user.id, repository_id)
    return session.scalars(
        select(Conversation)
        .where(Conversation.repository_id == repository_id, Conversation.user_id == user.id)
        .order_by(Conversation.created_at.desc())
        .limit(50)
    ).all()


@router.post(
    "/repositories/{repository_id}/conversations", status_code=201, response_model=ConversationOut
)
def create_conversation(repository_id: uuid.UUID, user: CurrentUser, session: DB):
    owned_repository(session, user.id, repository_id)
    conv = Conversation(user_id=user.id, repository_id=repository_id, title="New chat")
    session.add(conv)
    session.commit()
    session.refresh(conv)
    return conv


@router.get("/conversations/{conversation_id}/tasks", response_model=list[TaskOut])
def list_conversation_tasks(conversation_id: uuid.UUID, user: CurrentUser, session: DB):
    owned_conversation(session, user.id, conversation_id)
    return session.scalars(
        select(Task)
        .where(Task.conversation_id == conversation_id, Task.user_id == user.id)
        .order_by(Task.created_at.asc())
        .limit(100)
    ).all()


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: uuid.UUID, user: CurrentUser, session: DB):
    conv = owned_conversation(session, user.id, conversation_id)
    session.delete(conv)
    session.commit()


@router.post("/repositories/{repository_id}/tasks", status_code=202, response_model=TaskOut)
def create_task(
    repository_id: uuid.UUID,
    body: TaskIn,
    background: BackgroundTasks,
    user: CurrentUser,
    session: DB,
):
    repo = owned_repository(session, user.id, repository_id)
    if repo.index_status != "ready":
        raise Conflict("Index the repository first")
    active = session.scalar(
        select(func.count())
        .select_from(Task)
        .where(Task.user_id == user.id, Task.status.in_(("queued", "running")))
    )
    if active >= 3:
        raise Conflict("Too many tasks in progress")
    conv_id = body.conversation_id
    if conv_id is not None:
        conv = owned_conversation(session, user.id, conv_id)
        if conv.title == "New chat":
            conv.title = body.input_text.strip()[:80]
    else:
        conv = Conversation(
            user_id=user.id,
            repository_id=repo.id,
            title=body.input_text.strip()[:80] or "New chat",
        )
        session.add(conv)
        session.flush()
        conv_id = conv.id
    task = Task(
        user_id=user.id,
        repository_id=repo.id,
        conversation_id=conv_id,
        task_type=body.task_type,
        input_text=body.input_text,
        run_tests=body.options.run_tests,
        workflow_version=f"{WORKFLOW_VERSION}.{PROMPT_VERSION}",
        chat_model=get_settings().active_chat_model,
    )
    session.add(task)
    session.commit()
    record_event(session, task.id, "task.created", {})
    background.add_task(task_service.run_task, task.id)
    return task


@router.get("/repositories/{repository_id}/tasks", response_model=list[TaskOut])
def list_tasks(repository_id: uuid.UUID, user: CurrentUser, session: DB):
    owned_repository(session, user.id, repository_id)
    return session.scalars(
        select(Task)
        .where(Task.repository_id == repository_id, Task.user_id == user.id)
        .order_by(Task.created_at.desc())
        .limit(50)
    ).all()


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: uuid.UUID, user: CurrentUser, session: DB):
    return owned_task(session, user.id, task_id)


@router.get("/tasks/{task_id}/events", response_model=list[EventOut])
def events(task_id: uuid.UUID, user: CurrentUser, session: DB, after: int = Query(0, ge=0)):
    owned_task(session, user.id, task_id)
    return session.scalars(
        select(TaskEvent)
        .where(TaskEvent.task_id == task_id, TaskEvent.sequence_number > after)
        .order_by(TaskEvent.sequence_number)
        .limit(200)
    ).all()


@router.get("/tasks/{task_id}/stream")
def stream_task(task_id: uuid.UUID, user: CurrentUser, session: DB):
    """Server-Sent Events stream for live task status, MCP tool events, and token deltas."""
    owned_task(session, user.id, task_id)
    stream_key = str(task_id)

    def event_stream():
        last_seq = 0
        last_status = ""
        token_offset = 0
        token_gen = 0
        next_db_poll = 0.0
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            now_mono = time.monotonic()
            # Flush live in-memory token deltas immediately (zero DB load per token).
            delta, token_offset, token_gen, was_reset = stream_broker.read(
                stream_key, token_offset, token_gen
            )
            if was_reset:
                yield "event: token_reset\ndata: {}\n\n"
            if delta:
                yield f"event: token\ndata: {json.dumps({'text': delta})}\n\n"

            if now_mono >= next_db_poll:
                next_db_poll = now_mono + 0.35
                with session_factory()() as db:
                    task = db.get(Task, task_id)
                    if task is None:
                        status = None
                        batch = []
                    else:
                        status = task.status
                        new_events = db.scalars(
                            select(TaskEvent)
                            .where(
                                TaskEvent.task_id == task_id,
                                TaskEvent.sequence_number > last_seq,
                            )
                            .order_by(TaskEvent.sequence_number)
                            .limit(100)
                        ).all()
                        batch = [
                            {
                                "sequence_number": ev.sequence_number,
                                "event_type": ev.event_type,
                                "payload": ev.payload,
                                "created_at": ev.created_at.isoformat(),
                            }
                            for ev in new_events
                        ]
                # DB session is now closed before yielding or sleeping.
                if status is None:
                    yield "event: done\ndata: {}\n\n"
                    return
                for payload in batch:
                    last_seq = payload["sequence_number"]
                    yield f"event: tool\ndata: {json.dumps(payload)}\n\n"
                if status != last_status:
                    last_status = status
                    yield f"event: status\ndata: {json.dumps({'status': status})}\n\n"
                if status in ("completed", "failed", "cancelled", "awaiting_approval"):
                    # Drain any final tokens produced right before status flipped.
                    final_delta, token_offset, token_gen, _ = stream_broker.read(
                        stream_key, token_offset, token_gen
                    )
                    if final_delta:
                        yield f"event: token\ndata: {json.dumps({'text': final_delta})}\n\n"
                    yield f"event: done\ndata: {json.dumps({'status': status})}\n\n"
                    return
            time.sleep(0.06)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
def cancel(task_id: uuid.UUID, user: CurrentUser, session: DB):
    task = owned_task(session, user.id, task_id)
    if task.status not in ACTIVE:
        raise Conflict("Task has already finished")
    task.status, task.completed_at = "cancelled", now()
    session.execute(
        update(Approval)
        .where(Approval.task_id == task.id, Approval.status == "pending")
        .values(status="expired")
    )
    session.commit()
    record_event(session, task.id, "task.cancelled", {})
    return task


@router.post("/tasks/{task_id}/resume", status_code=202, response_model=TaskOut)
def resume(task_id: uuid.UUID, background: BackgroundTasks, user: CurrentUser, session: DB):
    """Recovery for a decided task whose run was interrupted (for example a restart)."""
    task = owned_task(session, user.id, task_id)
    decided = session.scalar(
        select(Approval).where(
            Approval.task_id == task.id, Approval.status.in_(("approved", "rejected"))
        )
    )
    if task.status != "awaiting_approval" or not decided:
        raise Conflict("There is no decided approval to resume")
    background.add_task(task_service.run_task, task.id, True)
    return task


@router.get("/tasks/{task_id}/approvals", response_model=list[ApprovalOut])
def approvals(task_id: uuid.UUID, user: CurrentUser, session: DB):
    owned_task(session, user.id, task_id)
    return session.scalars(select(Approval).where(Approval.task_id == task_id)).all()


@router.post("/approvals/{approval_id}/decision", status_code=202, response_model=ApprovalOut)
def decide(
    approval_id: uuid.UUID,
    body: Decision,
    background: BackgroundTasks,
    user: CurrentUser,
    session: DB,
):
    record = session.scalar(
        select(Approval)
        .join(Task, Approval.task_id == Task.id)
        .where(Approval.id == approval_id, Task.user_id == user.id)
    )
    if not record:
        raise NotFound("Approval not found")
    task = session.get(Task, record.task_id)
    if task.status != "awaiting_approval":
        raise Conflict("The task is not waiting for approval")
    # conditional update: a decision can be made only once
    changed = session.execute(
        update(Approval)
        .where(Approval.id == approval_id, Approval.status == "pending")
        .values(status=body.decision, decided_at=now(), decided_by=user.id)
    ).rowcount
    if not changed:
        raise Conflict("This approval was already decided")
    session.commit()
    record_event(session, task.id, "approval.decided", {"decision": body.decision})
    background.add_task(task_service.run_task, task.id, True)
    session.refresh(record)
    return record


@router.get("/tasks/{task_id}/artifacts", response_model=list[ArtifactOut])
def artifacts(task_id: uuid.UUID, user: CurrentUser, session: DB):
    owned_task(session, user.id, task_id)
    return session.scalars(select(Artifact).where(Artifact.task_id == task_id)).all()


@router.get("/artifacts/{artifact_id}", response_class=PlainTextResponse)
def artifact(artifact_id: uuid.UUID, user: CurrentUser, session: DB) -> str:
    record = session.scalar(
        select(Artifact)
        .join(Task, Artifact.task_id == Task.id)
        .where(Artifact.id == artifact_id, Task.user_id == user.id)
    )
    if not record:
        raise NotFound("Artifact not found")
    base = get_settings().artifact_root
    path = (base / record.storage_path).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise AppError("Artifact is no longer available")
    return path.read_text(encoding="utf-8")


@router.get("/mcp/servers")
def list_mcp_servers(user: CurrentUser) -> list[dict]:
    _ = user
    settings = get_settings()
    official = settings.using_official_github_mcp
    return [
        {
            "id": "filesystem",
            "name": "Filesystem MCP",
            "mode": "read-only",
            "transport": "stdio",
            "client": "fastmcp",
            "enabled": True,
            "description": "Lists and reads indexed workspace files",
        },
        {
            "id": "documentation",
            "name": "Documentation MCP",
            "mode": "read-only",
            "transport": "stdio",
            "client": "fastmcp",
            "enabled": True,
            "description": "Searches README, markdown, and project docs",
        },
        {
            "id": "github",
            "name": "GitHub Official MCP" if official else "GitHub MCP (local fallback)",
            "mode": "read-only",
            "transport": "streamable-http" if official else "stdio",
            "client": "fastmcp",
            "enabled": True,
            "authenticated": bool(settings.github_token),
            "source": settings.github_mcp_url if official else "local",
            "description": (
                "GitHub official remote MCP server (X-MCP-Readonly: true)"
                if official
                else "Local read-only fallback — set GITHUB_TOKEN to use GitHub's official MCP"
            ),
        },
        {
            "id": "deepwiki",
            "name": "DeepWiki MCP",
            "mode": "read-only",
            "transport": "streamable-http",
            "client": "fastmcp",
            "enabled": bool(settings.deepwiki_mcp_enabled),
            "authenticated": False,
            "source": settings.deepwiki_mcp_url,
            "description": "Free public GitHub wiki docs & Q&A (no API key required)",
        },
        {
            "id": "testing",
            "name": "Testing Sandbox MCP",
            "mode": "isolated",
            "transport": "stdio",
            "client": "fastmcp",
            "enabled": True,
            "description": "Runs pytest/ruff/mypy inside a no-network Docker container",
        },
    ]
