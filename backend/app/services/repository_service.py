import base64
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import httpx
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, NotFound, UpstreamError
from app.database.models import (
    Approval,
    Artifact,
    CodeChunk,
    Conversation,
    IndexedFile,
    Repository,
    Task,
    TaskEvent,
    User,
    Workspace,
)
from app.database.session import session_factory
from app.rag.embeddings import get_embedder
from app.rag.indexer import index_repository

log = logging.getLogger(__name__)
GITHUB_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
CLONE_TIMEOUT_SECONDS = 180
_cleanup_lock = threading.Lock()


def parse_github_repo(raw: str, default_owner: str | None = None) -> tuple[str, str]:
    """Parse a bare repo name (with `default_owner`), `owner/repo`, or GitHub HTTPS URL."""
    value = raw.strip().rstrip("/")
    if not value:
        raise AppError(
            "Enter a repository name"
            if default_owner
            else "Enter a GitHub repository like owner/repo or https://github.com/owner/repo"
        )

    if "://" in value:
        parsed = urlparse(value)
        if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
            raise AppError("Only https://github.com/owner/repo URLs are allowed")
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) < 2:
            raise AppError("Invalid GitHub repository URL")
        owner, repo = parts[0], parts[1]
    else:
        parts = [p for p in value.split("/") if p]
        if len(parts) == 1 and default_owner and "/" not in value:
            owner, repo = default_owner.strip(), parts[0]
        elif len(parts) != 2:
            raise AppError("Enter a GitHub repository as owner/repo or a full GitHub URL")
        else:
            owner, repo = parts[0], parts[1]

    if repo.endswith(".git"):
        repo = repo[:-4]
    if (
        not GITHUB_NAME_RE.match(owner)
        or not GITHUB_NAME_RE.match(repo)
        or set(owner) == {"."}
        or set(repo) == {"."}
    ):
        raise AppError("Invalid GitHub owner or repository name")
    return owner, repo


def _git_env_for_github(token_override: str | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "PATH",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "PROGRAMDATA",
            "PROGRAMFILES",
            "COMSPEC",
        }
    }
    env["GIT_TERMINAL_PROMPT"] = "0"
    token = token_override or get_settings().github_token
    if token:
        # Pass auth via git env config so the token is never written to .git/config or argv.
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.https://github.com/.extraheader"
        env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: basic {basic}"
    return env


def _rmtree(path: Path) -> None:
    """Remove a directory tree on Windows even when git marks pack/object files read-only."""
    if not path.exists():
        return

    def on_error(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    shutil.rmtree(path, onexc=on_error)


def _is_healthy_clone(dest: Path) -> bool:
    if not dest.is_dir() or not (dest / ".git" / "HEAD").is_file():
        return False
    return any(entry.name != ".git" for entry in dest.iterdir())


def clone_github_repo(
    owner_id: uuid.UUID, owner: str, repo: str, github_token: str | None = None
) -> str:
    """Shallow-clone a GitHub repo into WORKSPACE_ROOT/<owner_id>/<owner>__<repo>."""
    if not shutil.which("git"):
        raise AppError("Git is not installed on the server. Install Git to import repositories.")

    settings = get_settings()
    user_root = (settings.workspace_root / str(owner_id)).resolve()
    if not user_root.is_relative_to(settings.workspace_root):
        raise AppError("Invalid workspace path")
    user_root.mkdir(parents=True, exist_ok=True)

    folder_name = f"{owner}__{repo}"
    relative = f"{owner_id}/{folder_name}"
    dest = (user_root / folder_name).resolve()
    if not dest.is_relative_to(user_root):
        raise AppError("Invalid destination path")

    if dest.exists():
        if _is_healthy_clone(dest):
            return relative
        # Recover from a half-deleted/corrupt previous clone (e.g. read-only git pack files)
        _rmtree(dest)
        if dest.exists():
            # Fallback unique directory if OS temporarily holds a lock on the old folder
            folder_name = f"{owner}__{repo}_{uuid.uuid4().hex[:6]}"
            relative = f"{owner_id}/{folder_name}"
            dest = (user_root / folder_name).resolve()

    clone_url = f"https://github.com/{owner}/{repo}.git"
    cmd = [
        "git",
        "-c",
        "core.symlinks=false",
        "-c",
        "protocol.file.allow=never",
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "--no-recurse-submodules",
        "--",
        clone_url,
        str(dest),
    ]
    try:
        proc = subprocess.run(
            cmd,
            env=_git_env_for_github(github_token),
            capture_output=True,
            text=True,
            timeout=CLONE_TIMEOUT_SECONDS,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        _rmtree(dest)
        raise AppError("Cloning took too long and was cancelled") from exc
    if proc.returncode != 0:
        _rmtree(dest)
        stderr = (proc.stderr or "").lower()
        if "not found" in stderr or "could not read username" in stderr:
            raise NotFound(
                f"Could not access {owner}/{repo}. Check the name or set GITHUB_TOKEN "
                "for private repositories."
            )
        raise AppError(f"Failed to clone {owner}/{repo}. Check the URL and network connection.")
    return relative


def _pending_cleanup_file() -> Path:
    return get_settings().artifact_root / ".pending_cleanup.json"


def _is_safe_cleanup_target(path: Path) -> bool:
    """Only allow deleting inside artifact_root/(tasks|worktrees) or workspace_root/<uuid>."""
    settings = get_settings()
    resolved = path.resolve()
    artifact_root = settings.artifact_root.resolve()
    for sub in ("tasks", "worktrees"):
        parent = (artifact_root / sub).resolve()
        if resolved.is_relative_to(parent) and resolved != parent:
            return True
    workspace_root = settings.workspace_root.resolve()
    if resolved.is_relative_to(workspace_root) and resolved != workspace_root:
        rel_parts = resolved.relative_to(workspace_root).parts
        # Require at least <user_id>/<repo_folder> so a user root or demo_repo is never wiped.
        if len(rel_parts) >= 2:
            try:
                uuid.UUID(rel_parts[0])
                return True
            except ValueError:
                return False
    return False


def _record_pending_cleanup(paths: list[Path]) -> None:
    if not paths:
        return
    with _cleanup_lock:
        manifest = _pending_cleanup_file()
        manifest.parent.mkdir(parents=True, exist_ok=True)
        existing: list[str] = []
        if manifest.is_file():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    existing = [str(p) for p in data]
            except (OSError, json.JSONDecodeError):
                existing = []
        merged = list(dict.fromkeys([*existing, *(str(p.resolve()) for p in paths)]))
        manifest.write_text(json.dumps(merged, indent=2), encoding="utf-8")


def process_pending_cleanups() -> list[str]:
    """Retry any previously locked artifact or managed-clone deletions safely."""
    with _cleanup_lock:
        manifest = _pending_cleanup_file()
        if not manifest.is_file():
            return []
        try:
            raw = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []

        still_pending: list[str] = []
        for entry in raw:
            target = Path(str(entry))
            if not target.exists():
                continue
            if not _is_safe_cleanup_target(target):
                log.warning("skipping unsafe pending cleanup path: %s", target)
                continue
            _rmtree(target)
            if target.exists():
                still_pending.append(str(target))

        if still_pending:
            manifest.write_text(json.dumps(still_pending, indent=2), encoding="utf-8")
        else:
            manifest.unlink(missing_ok=True)
        return still_pending


def remove_managed_repo_dir(owner_id: uuid.UUID, relative_path: str) -> bool:
    """Remove a cloned repository folder only if it lives inside the user's managed folder.

    Returns True when the folder is gone (or did not exist), False if deletion failed/locked.
    """
    base = get_settings().workspace_root
    user_root = (base / str(owner_id)).resolve()
    pure = PurePosixPath(relative_path.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts or ":" in relative_path:
        return True
    target = (base / pure).resolve()
    if target.is_relative_to(user_root) and target != user_root and target.exists():
        _rmtree(target)
        return not target.exists()
    return True


def cleanup_repository_artifacts(
    task_ids: list[uuid.UUID],
    owner_id: uuid.UUID,
    relative_path: str,
) -> list[str]:
    """Remove task artifacts, worktrees, checkpoints, and any managed clone directory."""
    settings = get_settings()
    pending: list[Path] = []

    if task_ids:
        try:
            from app.graphs.checkpoints import get_checkpointer

            checkpointer = get_checkpointer()
            if hasattr(checkpointer, "delete_thread"):
                for tid in task_ids:
                    try:
                        checkpointer.delete_thread(str(tid))
                    except Exception:
                        log.warning("could not delete checkpoint thread %s", tid, exc_info=True)
        except Exception:
            log.warning("checkpointer unavailable during repository cleanup", exc_info=True)

    artifact_root = settings.artifact_root.resolve()
    for tid in task_ids:
        for sub in ("tasks", "worktrees"):
            folder = (artifact_root / sub / str(tid)).resolve()
            if folder.is_relative_to(artifact_root) and folder.exists():
                _rmtree(folder)
                if folder.exists():
                    pending.append(folder)

    if relative_path and not relative_path.startswith("github:"):
        if not remove_managed_repo_dir(owner_id, relative_path):
            base = settings.workspace_root
            pure = PurePosixPath(relative_path.replace("\\", "/"))
            target = (base / pure).resolve()
            if _is_safe_cleanup_target(target) and target.exists():
                pending.append(target)

    if pending:
        _record_pending_cleanup(pending)
    return [str(p) for p in pending]


def delete_repository_completely(
    session: Session, user_id: uuid.UUID, repository_id: uuid.UUID
) -> dict:
    """Atomically delete a repository, all its vectors, metadata, and related records.

    Safe to retry: DB rollback preserves state on failure; locked disk paths are queued
    for automatic retry via process_pending_cleanups(). Never touches GitHub or other users.
    """
    repo = owned_repository(session, user_id, repository_id)
    relative_path = repo.relative_path

    # Collect IDs before deletion for explicit scoped cleanup and post-commit disk purge.
    task_ids = list(
        session.scalars(
            select(Task.id).where(Task.repository_id == repository_id, Task.user_id == user_id)
        )
    )
    file_ids = list(
        session.scalars(select(IndexedFile.id).where(IndexedFile.repository_id == repository_id))
    )

    chunk_filters = [
        (CodeChunk.repository_id == repository_id) & (CodeChunk.user_id == user_id)
    ]
    if file_ids:
        chunk_filters.append(CodeChunk.indexed_file_id.in_(file_ids))
    deleted_chunks = (
        session.execute(delete(CodeChunk).where(or_(*chunk_filters))).rowcount or 0
    )
    deleted_files = (
        session.execute(
            delete(IndexedFile).where(IndexedFile.repository_id == repository_id)
        ).rowcount
        or 0
    )

    if task_ids:
        session.execute(delete(TaskEvent).where(TaskEvent.task_id.in_(task_ids)))
        session.execute(delete(Approval).where(Approval.task_id.in_(task_ids)))
        session.execute(delete(Artifact).where(Artifact.task_id.in_(task_ids)))
        deleted_tasks = (
            session.execute(delete(Task).where(Task.id.in_(task_ids))).rowcount or 0
        )
    else:
        deleted_tasks = 0

    deleted_conversations = (
        session.execute(
            delete(Conversation).where(
                Conversation.repository_id == repository_id,
                Conversation.user_id == user_id,
            )
        ).rowcount
        or 0
    )

    session.delete(repo)
    session.commit()

    # Best-effort post-commit disk and checkpoint cleanup; queued on lock for retry.
    pending = cleanup_repository_artifacts(task_ids, user_id, relative_path)
    process_pending_cleanups()
    return {
        "repository_id": str(repository_id),
        "deleted_chunks": deleted_chunks,
        "deleted_files": deleted_files,
        "deleted_tasks": deleted_tasks,
        "deleted_conversations": deleted_conversations,
        "pending_paths": pending,
    }


def fetch_github_repo_metadata(
    owner: str, repo: str, user_token: str | None = None
) -> dict:
    """Validate access and fetch stable metadata for a GitHub repository."""
    if (
        not GITHUB_NAME_RE.match(owner)
        or not GITHUB_NAME_RE.match(repo)
        or set(owner) == {"."}
        or set(repo) == {"."}
    ):
        raise AppError("Invalid GitHub owner or repository name")

    def _get(token: str | None) -> httpx.Response:
        headers = {"Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        with httpx.Client(timeout=15) as client:
            return client.get(f"https://api.github.com/repos/{owner}/{repo}", headers=headers)

    server_token = get_settings().github_token
    primary_token = user_token or server_token
    try:
        resp = _get(primary_token)
        # GitHub App user tokens without repo install return 401/403/404 even on public repos.
        if user_token and resp.status_code in (401, 403, 404):
            fallback = server_token if server_token and server_token != user_token else None
            resp = _get(fallback)
    except httpx.HTTPError as exc:
        raise UpstreamError("Could not reach GitHub right now") from exc
    if resp.status_code in (404, 401):
        raise NotFound(
            f"Cannot access {owner}/{repo}. Confirm it exists and you have granted access."
        )
    if resp.status_code == 403:
        raise UpstreamError("GitHub access denied or rate limit reached.")
    if resp.status_code != 200:
        raise UpstreamError("Could not fetch repository metadata from GitHub")
    data = resp.json()
    return {
        "github_repo_id": str(data["id"]),
        "github_owner": str(data["owner"]["login"]),
        "github_repo": str(data["name"]),
        "repository_full_name": str(data["full_name"]),
        "default_branch": data.get("default_branch"),
        "is_private": bool(data.get("private")),
    }


def _serialize_github_repos(items: list[dict]) -> list[dict]:
    return [
        {
            "github_repo_id": str(item["id"]),
            "full_name": item["full_name"],
            "owner": item["owner"]["login"],
            "name": item["name"],
            "default_branch": item.get("default_branch"),
            "description": item.get("description"),
            "language": item.get("language"),
            "private": bool(item.get("private")),
            "html_url": item["html_url"],
        }
        for item in items
        if isinstance(item, dict) and item.get("id") and item.get("full_name")
    ]


def list_user_github_repos(github_login: str, user_token: str | None = None) -> list[dict]:
    """List repositories accessible to the authenticated GitHub user.

    Never uses the server's shared GITHUB_TOKEN on `/user/repos`, which would expose
    another user's repositories. Falls back to public `/users/{login}/repos` when a
    GitHub App user token has no installed repos or lacks repo scopes.
    """
    server_token = get_settings().github_token
    clean_login = github_login.strip().lstrip("@")
    can_query_public = bool(
        clean_login and GITHUB_NAME_RE.match(clean_login) and set(clean_login) != {"."}
    )

    def _fetch(url: str, params: dict, token: str | None) -> httpx.Response:
        headers = {"Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        with httpx.Client(timeout=15) as client:
            return client.get(url, headers=headers, params=params)

    try:
        if user_token:
            resp = _fetch(
                "https://api.github.com/user/repos",
                {
                    "sort": "updated",
                    "per_page": 50,
                    "affiliation": "owner,collaborator,organization_member",
                },
                user_token,
            )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list) and (data or not can_query_public):
                    return _serialize_github_repos(data)
            elif resp.status_code not in (401, 403) or not can_query_public:
                if resp.status_code == 403:
                    raise UpstreamError("GitHub rate limit reached. Try again later.")
                raise UpstreamError("Could not load repositories from GitHub")

        if not can_query_public:
            raise AppError("Invalid GitHub username")

        # Public repos for THIS user only (use server token only for higher API rate limit).
        public_resp = _fetch(
            f"https://api.github.com/users/{clean_login}/repos",
            {"sort": "updated", "per_page": 50, "type": "owner"},
            server_token if server_token != user_token else None,
        )
    except httpx.HTTPError as exc:
        raise UpstreamError("Could not reach GitHub right now") from exc

    if public_resp.status_code == 403:
        raise UpstreamError("GitHub rate limit reached. Try again later.")
    if public_resp.status_code != 200:
        raise UpstreamError("Could not load repositories from GitHub")
    data = public_resp.json()
    return _serialize_github_repos(data if isinstance(data, list) else [])


def resolve_root(owner_id: uuid.UUID, relative: str) -> Path:
    """Resolve a repository folder strictly inside WORKSPACE_ROOT."""
    base = get_settings().workspace_root
    pure = PurePosixPath(relative.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts or ":" in relative or not pure.parts:
        raise AppError("Give a valid repository folder inside storage")
    target = (base / pure).resolve()
    if not target.is_relative_to(base) or target == base or not target.is_dir():
        raise AppError("Repository folder not found")
    return target


def owned_workspace(session: Session, user_id: uuid.UUID, workspace_id: uuid.UUID) -> Workspace:
    found = session.scalar(
        select(Workspace).where(Workspace.id == workspace_id, Workspace.owner_id == user_id)
    )
    if not found:
        raise NotFound("Workspace not found")
    return found


def owned_repository(session: Session, user_id: uuid.UUID, repository_id: uuid.UUID) -> Repository:
    found = session.scalar(
        select(Repository)
        .join(Workspace, Repository.workspace_id == Workspace.id)
        .where(Repository.id == repository_id, Workspace.owner_id == user_id)
    )
    if not found:
        raise NotFound("Repository not found")
    return found


def _git_head_sha(repo_dir: Path) -> str | None:
    if not shutil.which("git"):
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
        )
        if proc.returncode == 0:
            sha = proc.stdout.strip()
            return sha[:64] if sha else None
    except (subprocess.TimeoutExpired, OSError):
        return None
    return None


@contextmanager
def temporary_github_clone(
    owner: str, repo: str, github_token: str | None = None
) -> Iterator[tuple[Path, str | None]]:
    """Shallow-clone a GitHub repo into an isolated temp directory and ALWAYS delete it."""
    if not shutil.which("git"):
        raise AppError("Git is not installed on the server. Install Git to index repositories.")
    temp_root = Path(tempfile.mkdtemp(prefix="critiqly-clone-")).resolve()
    dest = temp_root / "repo"
    clone_url = f"https://github.com/{owner}/{repo}.git"
    cmd = [
        "git",
        "-c",
        "core.symlinks=false",
        "-c",
        "protocol.file.allow=never",
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "--no-recurse-submodules",
        "--",
        clone_url,
        str(dest),
    ]
    try:
        try:
            proc = subprocess.run(
                cmd,
                env=_git_env_for_github(github_token),
                capture_output=True,
                text=True,
                timeout=CLONE_TIMEOUT_SECONDS,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AppError("Cloning took too long and was cancelled") from exc
        if proc.returncode != 0:
            stderr = (proc.stderr or "").lower()
            if "not found" in stderr or "could not read username" in stderr:
                raise NotFound(
                    f"Could not access {owner}/{repo}. Confirm permissions or reconnect GitHub."
                )
            raise AppError(f"Failed to clone {owner}/{repo}. Check the URL and network connection.")
        yield dest, _git_head_sha(dest)
    finally:
        # Guaranteed cleanup on success, failure, timeout, or cancellation.
        _rmtree(temp_root)


def run_index(repository_id: uuid.UUID, user_id: uuid.UUID) -> None:
    from app.api.routes.auth import get_valid_github_token

    with session_factory()() as session:
        repo = session.get(Repository, repository_id)
        if repo is None:
            return
        try:
            if repo.provider == "github" and repo.github_owner and repo.github_repo:
                user = session.get(User, user_id)
                user_token = get_valid_github_token(session, user) if user else None
                with temporary_github_clone(
                    repo.github_owner, repo.github_repo, github_token=user_token
                ) as (temp_path, commit_sha):
                    index_repository(
                        session,
                        repo,
                        temp_path,
                        get_embedder(),
                        owner_id=user_id,
                        commit_sha=commit_sha,
                    )
            else:
                root = resolve_root(user_id, repo.relative_path)
                index_repository(
                    session,
                    repo,
                    root,
                    get_embedder(),
                    owner_id=user_id,
                    commit_sha=_git_head_sha(root),
                )
        except Exception as exc:
            session.rollback()
            log.exception("indexing failed")
            repo = session.get(Repository, repository_id)
            if repo is None:
                return
            repo.index_status = "failed"
            repo.index_error = exc.message if isinstance(exc, AppError) else "Indexing failed"
            session.commit()
