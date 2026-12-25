import uuid
from datetime import UTC, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIMENSION = 768  # changing this needs a migration and a re-index


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Row:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(default=now)


def fk(target: str) -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey(target, ondelete="CASCADE"), index=True)


class User(Row, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text, default=None)
    github_id: Mapped[str | None] = mapped_column(String(64), unique=True, default=None, index=True)
    github_login: Mapped[str | None] = mapped_column(String(100), default=None)
    display_name: Mapped[str | None] = mapped_column(String(120), default=None)
    avatar_url: Mapped[str | None] = mapped_column(Text, default=None)
    github_access_token_enc: Mapped[str | None] = mapped_column(Text, default=None)
    github_refresh_token_enc: Mapped[str | None] = mapped_column(Text, default=None)
    github_token_expires_at: Mapped[datetime | None] = mapped_column(default=None)
    github_refresh_token_expires_at: Mapped[datetime | None] = mapped_column(default=None)
    token_version: Mapped[int] = mapped_column(default=0)


class Workspace(Row, Base):
    __tablename__ = "workspaces"
    owner_id: Mapped[uuid.UUID] = fk("users.id")
    name: Mapped[str] = mapped_column(String(100))


class Repository(Row, Base):
    __tablename__ = "repositories"
    workspace_id: Mapped[uuid.UUID] = fk("workspaces.id")
    provider: Mapped[str] = mapped_column(String(20), default="local")
    name: Mapped[str] = mapped_column(String(100))
    relative_path: Mapped[str] = mapped_column(Text)  # inside the user's workspace folder
    github_repo_id: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    github_owner: Mapped[str | None] = mapped_column(String(100), default=None)
    github_repo: Mapped[str | None] = mapped_column(String(100), default=None)
    repository_full_name: Mapped[str | None] = mapped_column(String(201), default=None)
    default_branch: Mapped[str | None] = mapped_column(String(100), default=None)
    last_indexed_commit: Mapped[str | None] = mapped_column(String(64), default=None)
    is_private: Mapped[bool] = mapped_column(default=False)
    index_status: Mapped[str] = mapped_column(String(20), default="not_indexed")
    index_error: Mapped[str | None] = mapped_column(Text, default=None)
    embedding_model: Mapped[str | None] = mapped_column(String(100), default=None)
    last_indexed_at: Mapped[datetime | None] = mapped_column(default=None)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class IndexedFile(Row, Base):
    __tablename__ = "indexed_files"
    __table_args__ = (UniqueConstraint("repository_id", "relative_path"),)
    repository_id: Mapped[uuid.UUID] = fk("repositories.id")
    relative_path: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(30))
    size_bytes: Mapped[int]


class CodeChunk(Row, Base):
    __tablename__ = "code_chunks"
    indexed_file_id: Mapped[uuid.UUID] = fk("indexed_files.id")
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None
    )
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), index=True, default=None
    )
    chunk_index: Mapped[int]
    start_line: Mapped[int]
    end_line: Mapped[int]
    symbol: Mapped[str | None] = mapped_column(String(200), default=None)
    commit_sha: Mapped[str | None] = mapped_column(String(64), default=None)
    content_type: Mapped[str] = mapped_column(String(30), default="source_code")
    embedding_model: Mapped[str | None] = mapped_column(String(100), default=None)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(
        JSON().with_variant(Vector(EMBEDDING_DIMENSION), "postgresql")
    )


class Conversation(Row, Base):
    __tablename__ = "conversations"
    user_id: Mapped[uuid.UUID] = fk("users.id")
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), index=True, default=None
    )
    title: Mapped[str] = mapped_column(String(140), default="New chat")


class Task(Row, Base):
    __tablename__ = "tasks"
    user_id: Mapped[uuid.UUID] = fk("users.id")
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), index=True, default=None
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True, default=None
    )
    task_type: Mapped[str] = mapped_column(String(30))
    input_text: Mapped[str] = mapped_column(Text)
    run_tests: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(30), default="queued")
    result: Mapped[dict | None] = mapped_column(JSON, default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    workflow_version: Mapped[str] = mapped_column(String(20))
    chat_model: Mapped[str] = mapped_column(String(100))
    completed_at: Mapped[datetime | None] = mapped_column(default=None)


class TaskEvent(Row, Base):
    __tablename__ = "task_events"
    __table_args__ = (UniqueConstraint("task_id", "sequence_number"),)
    task_id: Mapped[uuid.UUID] = fk("tasks.id")
    sequence_number: Mapped[int]
    event_type: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)


class Approval(Row, Base):
    __tablename__ = "approvals"
    task_id: Mapped[uuid.UUID] = fk("tasks.id")
    action_type: Mapped[str] = mapped_column(String(40))
    action_summary: Mapped[str] = mapped_column(Text)
    action_hash: Mapped[str] = mapped_column(String(64))  # binds approval to one exact patch
    status: Mapped[str] = mapped_column(String(20), default="pending")
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)


class Artifact(Row, Base):
    __tablename__ = "artifacts"
    task_id: Mapped[uuid.UUID] = fk("tasks.id")
    artifact_type: Mapped[str] = mapped_column(String(30))
    storage_path: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
