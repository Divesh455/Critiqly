from operator import add
from typing import Annotated, TypedDict


class TaskState(TypedDict, total=False):
    task_id: str
    user_id: str
    repository_id: str | None
    repo_root: str
    is_remote_github: bool
    task_type: str
    request: str
    run_tests: bool
    history: list[dict]
    planned_tools: list[dict]
    chat_reply: str
    source_mode: str
    evidence: list[dict]
    plan: dict
    causes: list[dict]
    proposal: dict
    patch: dict
    validation_error: str
    revisions: int
    approval_id: str
    approved: bool
    tests: dict
    result: dict
    steps: Annotated[list[str], add]
