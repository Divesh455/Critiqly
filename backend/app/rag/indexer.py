import hashlib
import uuid
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ModelError
from app.database.models import CodeChunk, IndexedFile, Repository, Workspace, now
from app.rag.chunker import chunk_text
from app.rag.embeddings import Embedder
from app.rag.scanner import scan_repository

CHUNKING_VERSION = "2"
BATCH = 16
DOC_LANGUAGES = {"markdown", "rst", "text"}


def _content_type(language: str) -> str:
    return "documentation" if language in DOC_LANGUAGES else "source_code"


def index_repository(
    session: Session,
    repo: Repository,
    root: Path,
    embedder: Embedder,
    *,
    owner_id: uuid.UUID | None = None,
    commit_sha: str | None = None,
) -> dict:
    """Incremental, idempotent index with per-user and per-repository chunk isolation metadata."""
    settings = get_settings()
    resolved_owner_id = owner_id
    if resolved_owner_id is None:
        ws = session.get(Workspace, repo.workspace_id)
        resolved_owner_id = ws.owner_id if ws else None

    existing = {
        f.relative_path: f
        for f in session.scalars(select(IndexedFile).where(IndexedFile.repository_id == repo.id))
    }
    seen: set[str] = set()
    updated = skipped = 0
    for relative, language, text in scan_repository(
        root, settings.max_repository_file_bytes, settings.max_repository_files
    ):
        seen.add(relative)
        digest = hashlib.sha256(f"{CHUNKING_VERSION}:{embedder.name}:{text}".encode()).hexdigest()
        old = existing.get(relative)
        if old and old.content_hash == digest:
            skipped += 1
            continue
        if old:
            session.execute(delete(CodeChunk).where(CodeChunk.indexed_file_id == old.id))
            session.delete(old)
            session.flush()
        record = IndexedFile(
            repository_id=repo.id,
            relative_path=relative,
            content_hash=digest,
            language=language,
            size_bytes=len(text.encode()),
        )
        session.add(record)
        session.flush()
        chunks = chunk_text(text, language)
        ctype = _content_type(language)
        for offset in range(0, len(chunks), BATCH):
            batch = chunks[offset : offset + BATCH]
            vectors = embedder.embed_documents([f"{relative}\n{c.content}" for c in batch])
            if any(len(v) != settings.embedding_dimension for v in vectors):
                raise ModelError("Embedding size does not match EMBEDDING_DIMENSION")
            for position, (chunk, vector) in enumerate(zip(batch, vectors, strict=True)):
                session.add(
                    CodeChunk(
                        indexed_file_id=record.id,
                        user_id=resolved_owner_id,
                        repository_id=repo.id,
                        chunk_index=offset + position,
                        start_line=chunk.start_line,
                        end_line=chunk.end_line,
                        symbol=chunk.symbol,
                        commit_sha=commit_sha,
                        content_type=ctype,
                        embedding_model=embedder.name,
                        content=chunk.content,
                        embedding=vector,
                    )
                )
        updated += 1

    removed = [f for path, f in existing.items() if path not in seen]
    for stale in removed:
        session.execute(delete(CodeChunk).where(CodeChunk.indexed_file_id == stale.id))
        session.delete(stale)
    repo.index_status = "ready"
    repo.index_error = None
    repo.embedding_model = embedder.name
    if commit_sha:
        repo.last_indexed_commit = commit_sha
    repo.last_indexed_at = now()
    session.commit()
    return {
        "updated": updated,
        "skipped": skipped,
        "removed": len(removed),
        "commit_sha": commit_sha,
    }
