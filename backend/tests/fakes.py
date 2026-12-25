"""Deterministic stand-ins for the model and embedder."""

import hashlib

from app.schemas.agents import (
    Answer,
    Cause,
    Causes,
    Edit,
    PatchProposal,
    Plan,
    Review,
    RouteDecision,
    ToolChoice,
)

FIX = Edit(
    path="importer/csv_import.py",
    search="    return date.fromisoformat(value.strip())",
    replace=(
        "    if not value.strip():\n        return None\n"
        "    return date.fromisoformat(value.strip())"
    ),
)


class FakeEmbedder:
    name = "fake-embedder"

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * 768
        for word in text.lower().split():
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 768] += 1.0
        vector[0] += 0.01
        return vector

    def embed_documents(self, texts):
        return [self._vector(t) for t in texts]

    def embed_query(self, text):
        return self._vector(text)


class FakeLLM:
    def __init__(self, edits=None):
        self.edits = edits or [FIX]
        self.calls: list[str] = []

    def _route(self, user: str) -> RouteDecision:
        import re

        latest = user.rsplit("Latest user message:", 1)[-1].strip().lower()
        if re.match(r"^(hi+|hello+|hey+|thanks?|thank you|bye)[\s!?.]*$", latest):
            return RouteDecision(intent="chat", reply="Hi! How can I help with this repository?")
        low = latest
        if any(w in low for w in ("bug", "fail", "crash", "fix", "error", "patch")):
            return RouteDecision(intent="investigate_issue")
        tools: list[ToolChoice] = []
        if "doc" in low or "readme" in low or "setup" in low:
            tools.append(ToolChoice(tool="documentation.search_docs", arguments={"query": "setup"}))
        if "file" in low or "folder" in low or "structure" in low or "list" in low:
            tools.append(ToolChoice(tool="filesystem.list_files"))
        if "issue" in low:
            tools.append(ToolChoice(tool="github.list_issues"))
        if not tools or "explain" in low or "parse_date" in low:
            tools.insert(0, ToolChoice(tool="rag.search"))
        return RouteDecision(intent="tool_answer", tools=tools)

    def complete(self, system, user, schema):
        self.calls.append(schema.__name__)
        return {
            RouteDecision: lambda: self._route(user),
            Answer: lambda: Answer(answer="parse_date parses dates.", citations=["made/up.py:1-2"]),
            Plan: lambda: Plan(steps=["read parse_date"], files_to_inspect=[]),
            Causes: lambda: Causes(
                causes=[
                    Cause(
                        description="empty string is not an ISO date",
                        confidence="high",
                        evidence="parse_date",
                    )
                ]
            ),
            PatchProposal: lambda: PatchProposal(explanation="Handle empty date", edits=self.edits),
            Review: lambda: Review(summary="Looks fine"),
        }[schema]()
