import logging
import threading
import time
import uuid
from collections import defaultdict
from contextlib import ExitStack

from langgraph.types import Command
from sqlalchemy import select

from app.agents.llm import get_llm
from app.core.config import get_settings
from app.core.errors import AppError
from app.database.models import Repository, Task, User, now
from app.database.session import session_factory
from app.graphs.checkpoints import get_checkpointer
from app.graphs.workflow import Deps, build_graph
from app.rag.embeddings import get_embedder
from app.services import stream_broker
from app.services.events import record_event
from app.services.repository_service import resolve_root, temporary_github_clone

log = logging.getLogger(__name__)
# Per-user lock: prevents one user's parallel runs from colliding without blocking other users.
_locks_guard = threading.Lock()
_user_locks: dict[uuid.UUID, threading.Lock] = defaultdict(threading.Lock)


def _lock_for(user_id: uuid.UUID) -> threading.Lock:
    with _locks_guard:
        return _user_locks[user_id]


def get_graph():
    deps = Deps(sessions=session_factory(), llm=get_llm(), embedder=get_embedder())
    return build_graph(deps, get_checkpointer())


def _load_history(session, task: Task, limit: int = 6) -> list[dict]:
    if not task.conversation_id:
        return []
    prior = session.scalars(
        select(Task)
        .where(
            Task.conversation_id == task.conversation_id,
            Task.id != task.id,
            Task.created_at <= task.created_at,
        )
        .order_by(Task.created_at.desc())
        .limit(limit)
    ).all()
    history: list[dict] = []
    for item in reversed(prior):
        history.append({"role": "user", "text": item.input_text})
        if item.result:
            reply = item.result.get("answer") or item.result.get("explanation")
            if reply:
                history.append({"role": "assistant", "text": str(reply)[:800]})
    return history[-limit * 2 :]


def run_task(task_id: uuid.UUID, resume: bool = False) -> None:
    sessions = session_factory()
    with sessions() as session:
        task = session.get(Task, task_id)
        if task is None:
            return
        user_id = task.user_id
    with _lock_for(user_id):
        _run(task_id, resume)


def _run(task_id: uuid.UUID, resume: bool) -> None:
    settings = get_settings()
    sessions = session_factory()
    with sessions() as session:
        task = session.get(Task, task_id)
        if task is None or task.status in ("cancelled", "completed", "failed"):
            return
        repo = session.get(Repository, task.repository_id) if task.repository_id else None
        history = _load_history(session, task)
        task.status = "running"
        session.commit()

    config = {"configurable": {"thread_id": str(task_id)}, "recursion_limit": 30}
    stream_broker.reset(str(task_id))
    with ExitStack() as stack:
        try:
            graph = get_graph()
            is_remote_github = bool(
                repo and repo.provider == "github" and repo.relative_path.startswith("github:")
            )
            needs_temp_clone = bool(
                is_remote_github
                and repo is not None
                and repo.github_owner
                and repo.github_repo
                and (task.task_type == "investigate_issue" or resume)
            )
            temp_repo_root: str | None = None
            if needs_temp_clone and repo is not None:
                from app.api.routes.auth import get_valid_github_token

                with sessions() as session:
                    user = session.get(User, task.user_id)
                    gh_token = get_valid_github_token(session, user) if user else None
                clone_path, _ = stack.enter_context(
                    temporary_github_clone(
                        repo.github_owner or "",
                        repo.github_repo or "",
                        github_token=gh_token,
                    )
                )
                temp_repo_root = str(clone_path)

            if resume:
                if temp_repo_root:
                    graph.update_state(config, {"repo_root": temp_repo_root})
                graph_input = Command(resume=True)
            elif repo is None:
                graph_input = {
                    "task_id": str(task.id),
                    "user_id": str(task.user_id),
                    "repository_id": None,
                    "repo_root": str(settings.workspace_root),
                    "is_remote_github": False,
                    "task_type": "chat",
                    "request": task.input_text,
                    "run_tests": False,
                    "history": history,
                    "steps": [],
                }
            else:
                repo_root = (
                    temp_repo_root
                    if temp_repo_root
                    else (
                        str(settings.workspace_root)
                        if is_remote_github
                        else str(resolve_root(task.user_id, repo.relative_path))
                    )
                )
                graph_input = {
                    "task_id": str(task.id),
                    "user_id": str(task.user_id),
                    "repository_id": str(repo.id),
                    "repo_root": repo_root,
                    "is_remote_github": is_remote_github,
                    "task_type": task.task_type,
                    "request": task.input_text,
                    "run_tests": task.run_tests,
                    "history": history,
                    "steps": [],
                }
            deadline = time.monotonic() + settings.task_timeout_seconds
            for _ in graph.stream(graph_input, config):
                with sessions() as session:
                    current = session.get(Task, task_id)
                    if current is None or current.status == "cancelled":
                        return
                if time.monotonic() > deadline:
                    raise AppError("Task exceeded its time limit")
            snapshot = graph.get_state(config)
            with sessions() as session:
                task = session.get(Task, task_id)
                if task is None or task.status == "cancelled":
                    return
                if snapshot.next:
                    task.status = "awaiting_approval"
                    task.result = {
                        "diff": snapshot.values["patch"]["diff"],
                        "explanation": snapshot.values["proposal"]["explanation"],
                    }
                else:
                    task.status = "completed"
                    task.result = snapshot.values.get("result")
                    task.completed_at = now()
                session.commit()
                record_event(session, task_id, f"task.{task.status}", {})
        except Exception as exc:
            log.exception("task failed")
            message = exc.message if isinstance(exc, AppError) else "Unexpected workflow error"
            with sessions() as session:
                task = session.get(Task, task_id)
                if task is None or task.status == "cancelled":
                    return
                task.status, task.error, task.completed_at = "failed", message, now()
                session.commit()
                record_event(session, task_id, "task.failed", {"message": message})
        finally:
            stream_broker.finish(str(task_id))
