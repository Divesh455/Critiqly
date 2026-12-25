from typing import Literal

from pydantic import BaseModel, Field


class ToolChoice(BaseModel):
    tool: Literal[
        "rag.search",
        "filesystem.list_files",
        "filesystem.read_file",
        "filesystem.search",
        "documentation.search_docs",
        "github.get_repository",
        "github.list_issues",
        "github.get_issue",
    ]
    arguments: dict = Field(default_factory=dict)


class RouteDecision(BaseModel):
    intent: Literal["chat", "tool_answer", "investigate_issue"]
    reply: str = ""
    tools: list[ToolChoice] = Field(default_factory=list)


class Answer(BaseModel):
    answer: str
    citations: list[str] = Field(default_factory=list)


class Plan(BaseModel):
    steps: list[str]
    files_to_inspect: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    acceptance_checks: list[str] = Field(default_factory=list)


class Cause(BaseModel):
    description: str
    confidence: Literal["low", "medium", "high"]
    evidence: str


class Causes(BaseModel):
    causes: list[Cause]


class Edit(BaseModel):
    path: str
    search: str = ""
    replace: str


class PatchProposal(BaseModel):
    explanation: str
    edits: list[Edit]


class Review(BaseModel):
    summary: str
    risks: list[str] = Field(default_factory=list)
    missing_tests: list[str] = Field(default_factory=list)
