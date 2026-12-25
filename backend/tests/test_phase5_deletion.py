import json
import uuid
from unittest.mock import patch

from sqlalchemy import select

from app.core.config import get_settings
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
from app.rag.indexer import index_repository
from app.rag.retriever import retrieve
from app.services import repository_service
from tests.conftest import signup
from tests.fakes import FakeEmbedder


def _seed_repo_with_vectors_and_artifacts(db, user_id: uuid.UUID, name: str, rel_path: str):
    ws = Workspace(owner_id=user_id, name=f"{name}-ws")
    db.add(ws)
    db.flush()
    repo = Repository(
        workspace_id=ws.id,
        provider="github",
        name=name,
        relative_path=rel_path,
        github_owner="org",
        github_repo=name,
        index_status="ready",
    )
    db.add(repo)
    db.flush()

    settings = get_settings()
    src_dir = settings.workspace_root / rel_path
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "module.py").write_text(f"def {name}_fn():\n    return '{name}'\n")
    index_repository(db, repo, src_dir, FakeEmbedder(), owner_id=user_id, commit_sha="abc123")

    conv = Conversation(user_id=user_id, repository_id=repo.id, title=f"{name} chat")
    db.add(conv)
    db.flush()
    task = Task(
        user_id=user_id,
        repository_id=repo.id,
        conversation_id=conv.id,
        task_type="ask_question",
        input_text=f"explain {name}",
        workflow_version="5.2",
        chat_model="test-model",
        status="completed",
    )
    db.add(task)
    db.flush()
    db.add(TaskEvent(task_id=task.id, sequence_number=1, event_type="task.created", payload={}))
    db.add(
        Approval(
            task_id=task.id,
            action_type="apply_patch",
            action_summary="test",
            action_hash="0" * 64,
            status="approved",
        )
    )
    db.add(
        Artifact(
            task_id=task.id,
            artifact_type="diff",
            storage_path=f"tasks/{task.id}/diff.txt",
            content_hash="1" * 64,
        )
    )
    db.commit()

    task_dir = settings.artifact_root / "tasks" / str(task.id)
    worktree_dir = settings.artifact_root / "worktrees" / str(task.id)
    task_dir.mkdir(parents=True, exist_ok=True)
    worktree_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "diff.txt").write_text("diff --git")
    (worktree_dir / "copy.py").write_text("# copy")
    return repo.id, task.id, conv.id, src_dir, task_dir, worktree_dir


def test_phase5_delete_cleans_vectors_records_artifacts_and_preserves_other_user(client):
    alice_h = signup(client, "alice-p5@example.com")
    bob_h = signup(client, "bob-p5@example.com")
    alice_id = uuid.UUID(client.get("/api/v1/auth/me", headers=alice_h).json()["id"])
    bob_id = uuid.UUID(client.get("/api/v1/auth/me", headers=bob_h).json()["id"])

    with session_factory()() as db:
        a_repo, a_task, a_conv, a_src, a_tdir, a_wdir = _seed_repo_with_vectors_and_artifacts(
            db, alice_id, "alpha", f"{alice_id}/org__alpha"
        )
        b_repo, b_task, b_conv, b_src, b_tdir, b_wdir = _seed_repo_with_vectors_and_artifacts(
            db, bob_id, "beta", f"{bob_id}/org__beta"
        )

    # Bob cannot delete Alice's repository
    assert client.delete(f"/api/v1/repositories/{a_repo}", headers=bob_h).status_code == 404
    assert a_src.exists() and a_tdir.exists()

    # Alice deletes her repository
    resp = client.delete(f"/api/v1/repositories/{a_repo}", headers=alice_h)
    assert resp.status_code == 204
    # Re-deleting is safe and returns 404
    assert client.delete(f"/api/v1/repositories/{a_repo}", headers=alice_h).status_code == 404

    # All Alice's DB records, vectors, and disk artifacts are gone
    with session_factory()() as db:
        assert db.get(Repository, a_repo) is None
        assert db.scalars(select(CodeChunk).where(CodeChunk.repository_id == a_repo)).all() == []
        assert (
            db.scalars(select(IndexedFile).where(IndexedFile.repository_id == a_repo)).all() == []
        )
        assert db.get(Task, a_task) is None
        assert db.get(Conversation, a_conv) is None
        assert db.scalars(select(TaskEvent).where(TaskEvent.task_id == a_task)).all() == []
        assert db.scalars(select(Approval).where(Approval.task_id == a_task)).all() == []
        assert db.scalars(select(Artifact).where(Artifact.task_id == a_task)).all() == []
        assert retrieve(db, a_repo, "alpha_fn", FakeEmbedder(), 5, user_id=alice_id) == []

        # Bob's repository, vectors, and files are completely untouched
        assert db.get(Repository, b_repo) is not None
        assert db.get(Task, b_task) is not None
        assert db.get(Conversation, b_conv) is not None
        bob_hits = retrieve(db, b_repo, "beta_fn", FakeEmbedder(), 5, user_id=bob_id)
        assert len(bob_hits) == 1

    assert not a_src.exists()
    assert not a_tdir.exists()
    assert not a_wdir.exists()
    assert b_src.exists() and b_tdir.exists() and b_wdir.exists()


def test_phase5_pending_cleanup_retries_and_blocks_unsafe_paths(client, tmp_path):
    headers = signup(client, "retry-p5@example.com")
    user_id = uuid.UUID(client.get("/api/v1/auth/me", headers=headers).json()["id"])

    with session_factory()() as db:
        repo_id, task_id, _, src_dir, tdir, wdir = _seed_repo_with_vectors_and_artifacts(
            db, user_id, "locked", f"{user_id}/org__locked"
        )

    # Simulate temporary file lock during delete
    with patch.object(repository_service, "_rmtree", lambda _p: None):
        resp = client.delete(f"/api/v1/repositories/{repo_id}", headers=headers)
    assert resp.status_code == 204
    manifest = repository_service._pending_cleanup_file()
    assert manifest.is_file()
    pending = json.loads(manifest.read_text(encoding="utf-8"))
    assert str(tdir.resolve()) in pending
    assert str(src_dir.resolve()) in pending

    # Inject an unsafe path outside artifact/workspace roots and confirm it is never deleted
    sentinel = tmp_path / "keep_me"
    sentinel.mkdir()
    pending.append(str(sentinel.resolve()))
    manifest.write_text(json.dumps(pending), encoding="utf-8")

    remaining = repository_service.process_pending_cleanups()
    assert remaining == []
    assert not manifest.exists()
    assert not tdir.exists()
    assert not wdir.exists()
    assert not src_dir.exists()
    assert sentinel.exists()


def test_phase5_delete_local_demo_repo_keeps_user_folder(client):
    headers = signup(client, "local-p5@example.com")
    ws = client.post("/api/v1/workspaces", json={"name": "local"}, headers=headers).json()
    repo = client.post(
        f"/api/v1/workspaces/{ws['id']}/repositories",
        json={"name": "demo", "path": "demo_repo"},
        headers=headers,
    ).json()
    demo_dir = get_settings().workspace_root / "demo_repo"
    assert demo_dir.is_dir()

    resp = client.delete(f"/api/v1/repositories/{repo['id']}", headers=headers)
    assert resp.status_code == 204
    # Non-managed local folder must never be deleted
    assert demo_dir.is_dir()


def test_phase5_db_failure_rolls_back_leaving_retryable(client):
    headers = signup(client, "rollback-p5@example.com")
    user_id = uuid.UUID(client.get("/api/v1/auth/me", headers=headers).json()["id"])

    with session_factory()() as db:
        repo_id, _, _, src_dir, tdir, _ = _seed_repo_with_vectors_and_artifacts(
            db, user_id, "atomic", f"{user_id}/org__atomic"
        )
        # Ensure DB state still exists if session.commit fails
        user_row = db.get(User, user_id)
        assert user_row is not None
        with patch.object(db, "commit", side_effect=RuntimeError("db down")):
            try:
                repository_service.delete_repository_completely(db, user_id, repo_id)
            except RuntimeError:
                db.rollback()

    # Retry succeeds completely
    assert src_dir.exists() and tdir.exists()
    assert client.delete(f"/api/v1/repositories/{repo_id}", headers=headers).status_code == 204
    assert not src_dir.exists() and not tdir.exists()
