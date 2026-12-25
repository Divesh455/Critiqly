from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.core.errors import AppError, ModelError
from app.database.models import CodeChunk, Repository, User, Workspace
from app.database.session import session_factory
from app.rag.indexer import index_repository
from app.rag.retriever import retrieve
from app.services import repository_service
from tests.fakes import FakeEmbedder


def _make_user_repo(db, email: str, name: str, provider: str = "github"):
    user = User(email=email, password_hash=None)
    db.add(user)
    db.flush()
    ws = Workspace(owner_id=user.id, name=f"{name}-ws")
    db.add(ws)
    db.flush()
    repo = Repository(
        workspace_id=ws.id,
        provider=provider,
        name=name,
        relative_path=f"github:{name}" if provider == "github" else name,
        github_owner="org" if provider == "github" else None,
        github_repo=name if provider == "github" else None,
    )
    db.add(repo)
    db.commit()
    return user, repo


def test_phase3_chunk_metadata_idempotency_and_isolation(client, tmp_path):
    embedder = FakeEmbedder()
    repo_a_dir = tmp_path / "repo_a"
    repo_a_dir.mkdir()
    (repo_a_dir / "auth.py").write_text("def verify_login(token):\n    return token == 'ok'\n")
    (repo_a_dir / "README.md").write_text("# Repo A\nAuthentication guide\n")
    (repo_a_dir / ".env").write_text("SECRET=should_never_be_indexed\n")

    repo_b_dir = tmp_path / "repo_b"
    repo_b_dir.mkdir()
    (repo_b_dir / "billing.py").write_text("def charge_card(amount):\n    return amount * 100\n")

    with session_factory()() as db:
        alice, repo_a = _make_user_repo(db, "alice-p3@example.com", "repo-a", "local")
        bob, repo_b = _make_user_repo(db, "bob-p3@example.com", "repo-b", "local")

        stats1 = index_repository(
            db, repo_a, repo_a_dir, embedder, owner_id=alice.id, commit_sha="abc123def"
        )
        assert stats1["updated"] == 2
        assert stats1["commit_sha"] == "abc123def"
        assert repo_a.last_indexed_commit == "abc123def"

        # Sensitive .env file was NOT indexed, and local files were NOT deleted
        assert (repo_a_dir / "auth.py").is_file()
        assert (repo_a_dir / ".env").is_file()

        # Re-index is idempotent (0 updated, 2 skipped, no duplicate chunks)
        stats2 = index_repository(
            db, repo_a, repo_a_dir, embedder, owner_id=alice.id, commit_sha="abc123def"
        )
        assert stats2["updated"] == 0 and stats2["skipped"] == 2

        chunks_a = db.scalars(
            select(CodeChunk).where(CodeChunk.repository_id == repo_a.id)
        ).all()
        assert len(chunks_a) == 2
        assert all(c.user_id == alice.id for c in chunks_a)
        assert all(c.commit_sha == "abc123def" for c in chunks_a)
        assert all(c.embedding_model == embedder.name for c in chunks_a)
        assert {c.content_type for c in chunks_a} == {"source_code", "documentation"}

        index_repository(
            db, repo_b, repo_b_dir, embedder, owner_id=bob.id, commit_sha="bbb222"
        )

        # User/repo vector isolation
        alice_hits = retrieve(db, repo_a.id, "verify_login", embedder, 5, user_id=alice.id)
        assert any(h["path"] == "auth.py" for h in alice_hits)
        assert all(h["path"] != "billing.py" for h in alice_hits)

        cross_user_hits = retrieve(db, repo_a.id, "verify_login", embedder, 5, user_id=bob.id)
        assert cross_user_hits == []


def test_phase3_temp_clone_deleted_after_success_and_failure(client, tmp_path):
    created_dirs: list[Path] = []

    def make_fake_clone(owner, repo, github_token=None):
        temp_root = tmp_path / f"temp-{len(created_dirs)}"
        dest = temp_root / "repo"
        dest.mkdir(parents=True)
        (dest / "app.py").write_text(f"def hello_{len(created_dirs)}():\n    return 'world'\n")
        created_dirs.append(temp_root)

        @contextmanager
        def _cm():
            try:
                yield dest, "deadbeef1234"
            finally:
                repository_service._rmtree(temp_root)

        return _cm()

    with session_factory()() as db:
        user, repo = _make_user_repo(db, "cleanup@example.com", "temp-repo", "github")
        user_id, repo_id = user.id, repo.id

    # 1. Success path removes temp clone and stores commit SHA
    with (
        patch.object(repository_service, "temporary_github_clone", side_effect=make_fake_clone),
        patch.object(repository_service, "get_embedder", return_value=FakeEmbedder()),
    ):
        repository_service.run_index(repo_id, user_id)

    assert len(created_dirs) == 1
    assert not created_dirs[0].exists()
    with session_factory()() as db:
        refreshed = db.get(Repository, repo_id)
        assert refreshed.index_status == "ready"
        assert refreshed.last_indexed_commit == "deadbeef1234"

    # 2. Failure path (embedding error) STILL removes temp clone and marks failed
    class FailingEmbedder(FakeEmbedder):
        def embed_documents(self, texts):
            raise ModelError("Embedding boom")

    with (
        patch.object(repository_service, "temporary_github_clone", side_effect=make_fake_clone),
        patch.object(repository_service, "get_embedder", return_value=FailingEmbedder()),
    ):
        repository_service.run_index(repo_id, user_id)

    assert len(created_dirs) == 2
    assert not created_dirs[1].exists()
    with session_factory()() as db:
        refreshed = db.get(Repository, repo_id)
        assert refreshed.index_status == "failed"
        assert "Embedding boom" in (refreshed.index_error or "")


def test_phase3_temporary_github_clone_cleans_on_git_error(tmp_path):
    with patch("app.services.repository_service.subprocess.run") as fake_run:
        fake_run.return_value.returncode = 128
        fake_run.return_value.stderr = "repository not found"
        with patch("app.services.repository_service.tempfile.mkdtemp") as fake_mkdtemp:
            target = tmp_path / "critiqly-clone-test"
            target.mkdir()
            fake_mkdtemp.return_value = str(target)
            with pytest.raises(AppError):
                with repository_service.temporary_github_clone("bad", "repo"):
                    pass
            assert not target.exists()
