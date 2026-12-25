import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class GitHubCredentials(BaseModel):
    github_username: str = Field(
        min_length=1,
        max_length=39,
        pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$",
    )
    password: str = Field(min_length=10, max_length=128)


class GitHubVerifyOut(BaseModel):
    exists: bool
    github_login: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None
    message: str | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class AuthConfigOut(BaseModel):
    github_oauth_enabled: bool
    password_auth_enabled: bool = True


class UserOut(Out):
    id: uuid.UUID
    email: str
    github_login: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None
    has_github: bool = False
    github_token_connected: bool = False


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class WorkspaceOut(Out):
    id: uuid.UUID
    name: str


class RepositoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    path: str = Field(min_length=1, max_length=300, description="Folder inside workspace/")
    github_owner: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    github_repo: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.-]{1,100}$")

    @field_validator("github_owner", "github_repo")
    @classmethod
    def not_all_dots(cls, value: str | None) -> str | None:
        if value is not None and set(value) == {"."}:
            raise ValueError("Invalid GitHub name")
        return value


class GitHubRepoIn(BaseModel):
    repo: str = Field(
        min_length=3,
        max_length=300,
        description="GitHub URL or owner/repo (e.g. octocat/hello-world)",
    )
    auto_index: bool = True


class GitHubRepoItem(BaseModel):
    github_repo_id: str | None = None
    full_name: str
    owner: str
    name: str
    default_branch: str | None = None
    description: str | None = None
    language: str | None = None
    private: bool = False
    html_url: str


class RepositoryOut(Out):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    provider: str
    github_repo_id: str | None = None
    github_owner: str | None = None
    github_repo: str | None = None
    repository_full_name: str | None = None
    default_branch: str | None = None
    last_indexed_commit: str | None = None
    is_private: bool = False
    index_status: str
    index_error: str | None
    last_indexed_at: datetime | None


class TaskOptions(BaseModel):
    run_tests: bool = True


class TaskIn(BaseModel):
    task_type: Literal["auto", "ask_question", "investigate_issue"] = "auto"
    input_text: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    options: TaskOptions = TaskOptions()


class ChatQueryIn(BaseModel):
    input_text: str = Field(min_length=1, max_length=4000)
    repository_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    task_type: Literal["auto", "ask_question", "investigate_issue"] = "auto"
    options: TaskOptions = TaskOptions()


class ConversationOut(Out):
    id: uuid.UUID
    repository_id: uuid.UUID | None = None
    title: str
    created_at: datetime


class TaskOut(Out):
    id: uuid.UUID
    repository_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    task_type: str
    input_text: str
    run_tests: bool = True
    status: str
    result: dict | None
    error: str | None
    workflow_version: str
    chat_model: str
    created_at: datetime
    completed_at: datetime | None = None


class EventOut(Out):
    sequence_number: int
    event_type: str
    payload: dict
    created_at: datetime


class ApprovalOut(Out):
    id: uuid.UUID
    task_id: uuid.UUID
    action_type: str
    action_summary: str
    action_hash: str
    status: str
    created_at: datetime
    decided_at: datetime | None = None


class Decision(BaseModel):
    decision: Literal["approved", "rejected"]


class ArtifactOut(Out):
    id: uuid.UUID
    artifact_type: str
    content_hash: str
