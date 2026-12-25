"""The bounded LangGraph workflow from docs/07."""

import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agents import prompts
from app.agents.llm import LLM
from app.core.config import get_settings
from app.core.errors import Forbidden, ModelError, PatchRejected, ToolError
from app.core.security import decrypt_secret
from app.database.models import Approval, IndexedFile, Repository, User
from app.graphs.state import TaskState
from app.rag.embeddings import Embedder
from app.rag.retriever import retrieve
from app.schemas.agents import Answer, Causes, PatchProposal, Plan, Review, RouteDecision
from app.services import mcp_client, stream_broker
from app.services.events import record_artifact, record_event
from app.services.patch_service import apply_to_worktree, build_patch

log = logging.getLogger(__name__)
WORKFLOW_VERSION = "6"
GREETING_RE = re.compile(
    r"^\s*(hi+|hello+|hey+|heya|yo|hola|sup|namaste|good\s+(morning|afternoon|evening|night)|"
    r"how\s+are\s+you|who\s+are\s+you|what\s+can\s+you\s+do|help|thanks?|thank\s+you|ty|"
    r"ok+|okay|cool|nice|great|awesome|bye+|goodbye)[\s!?.]*$",
    re.IGNORECASE,
)
OVERVIEW_KEYWORDS = re.compile(
    r"\b(what\s+about|what\s+is\s+this|about\s+(this|the)\s+repo|overview|summarize|"
    r"summary|describe|tell\s+me\s+about)\b",
    re.IGNORECASE,
)
BUG_KEYWORDS = re.compile(
    r"\b(fix|bug|broken|fail|fails|failing|error|crash|exception|patch|repair|regression|"
    r"traceback|issue\s*#?\d+)\b",
    re.IGNORECASE,
)
DOCS_KEYWORDS = re.compile(
    r"\b(doc|docs|documentation|readme|setup|install|guide|architecture|config|env|"
    r"how\s+to|run|api|spec)\b",
    re.IGNORECASE,
)
FILES_KEYWORDS = re.compile(
    r"\b(file|files|file\s*structure|folder\s*structure|repo\s*structure|structure|folder|"
    r"tree|layout|where\s+is|list|module|directory)\b",
    re.IGNORECASE,
)
GITHUB_KEYWORDS = re.compile(
    r"\b(github|issue|issues|pr|pull\s+request|repo\s+info|metadata)\b|#\d+",
    re.IGNORECASE,
)
ISSUE_NUMBER = re.compile(r"#(\d+)")
FILE_MENTION_RE = re.compile(
    r"\b([A-Za-z0-9_./-]+\.(?:py|js|jsx|ts|tsx|md|rst|txt|json|yml|yaml|toml|html|"
    r"css|scss|go|rs|java|kt|c|h|cpp|cs|php|rb|sql|sh|xml|ini|cfg))\b",
    re.IGNORECASE,
)
README_MENTION_RE = re.compile(r"\breadme(?:\.md|\.txt)?\b", re.IGNORECASE)


def _match_indexed_path(requested: str, indexed_paths: set[str]) -> str | None:
    """Resolve a user-supplied file path against indexed paths (case-insensitive fallback)."""
    clean = requested.strip().lstrip("/").replace("\\", "/")
    if not clean or ".." in clean.split("/"):
        return None
    if clean in indexed_paths:
        return clean
    lower_map = {p.lower(): p for p in indexed_paths}
    if clean.lower() in lower_map:
        return lower_map[clean.lower()]
    # Match basename uniquely (e.g. "readme.md" -> "README.md" or "api.py")
    base_matches = [p for p in indexed_paths if p.rsplit("/", 1)[-1].lower() == clean.lower()]
    return base_matches[0] if len(base_matches) == 1 else None


@dataclass
class Deps:
    sessions: sessionmaker[Session]
    llm: LLM
    embedder: Embedder
    call_tool: object = staticmethod(mcp_client.call_tool)


def _escape_evidence(text: str) -> str:
    return re.sub(r"</\s*evidence\s*>", "< /evidence>", text, flags=re.IGNORECASE)


def _evidence(items: list[dict]) -> str:
    blocks = [f"### {e['path']}:{e['start_line']}-{e['end_line']}\n{e['content']}" for e in items]
    body = _escape_evidence("\n\n".join(blocks))
    return f"<evidence>\n{body}\n</evidence>"


def _resolve_task_type(raw_type: str, query: str) -> str:
    if raw_type != "auto":
        return raw_type
    if GREETING_RE.match(query):
        return "chat"
    return "investigate_issue" if BUG_KEYWORDS.search(query) else "ask_question"


def _select_mcp_servers(query: str, task_type: str, has_github: bool) -> list[str]:
    if task_type == "chat":
        return []
    selected = ["filesystem"]
    if DOCS_KEYWORDS.search(query):
        selected.append("documentation")
    if has_github and (GITHUB_KEYWORDS.search(query) or OVERVIEW_KEYWORDS.search(query)):
        selected.append("github")
    if task_type == "investigate_issue":
        selected.append("testing")
    return selected


def _friendly_chat_reply(query: str, repo_name: str) -> str:
    lowered = query.strip().lower()
    if any(w in lowered for w in ("thank", "ty")):
        return (
            f"You're welcome! Ask me anything about **{repo_name}** whenever you're ready "
            "— code questions, docs, GitHub issues, or bug fixes."
        )
    if any(w in lowered for w in ("bye", "goodbye")):
        return f"See you later! Come back anytime you want to work on **{repo_name}**."
    if any(w in lowered for w in ("who are you", "what can you do", "help")):
        return (
            f"I'm **Critiqly**, your coding assistant for **{repo_name}**.\n\n"
            "I only run MCP tools when you ask about the repository:\n"
            "- **Files & architecture** (`filesystem` MCP)\n"
            "- **Docs & README** (`documentation` MCP)\n"
            "- **GitHub issues & repo info** (`github` MCP)\n"
            "- **Bug fixes & sandboxed tests** (`testing` MCP, with your approval)"
        )
    if "how are you" in lowered:
        return (
            f"Doing great and ready to help with **{repo_name}**! "
            "What would you like to explore or fix?"
        )
    return (
        f"Hi! I'm ready to help you with **{repo_name}**. "
        "Ask about the code, docs, or GitHub issues — or describe a bug to fix."
    )


def _format_history(history: list[dict] | None) -> str:
    if not history:
        return ""
    lines = [
        f"{'User' if h.get('role') == 'user' else 'Assistant'}: {str(h.get('text', ''))[:800]}"
        for h in history[-6:]
    ]
    return f"<history>\n{_escape_evidence(chr(10).join(lines))}\n</history>\n\n"


def _deterministic_tools(query: str, task_type: str, has_github: bool) -> list[dict]:
    chosen: list[dict] = []
    is_overview = bool(OVERVIEW_KEYWORDS.search(query))
    is_files = bool(FILES_KEYWORDS.search(query))
    is_docs = bool(DOCS_KEYWORDS.search(query))
    is_github = bool(has_github and (GITHUB_KEYWORDS.search(query) or is_overview))

    if is_files or is_overview:
        chosen.append({"tool": "filesystem.list_files", "arguments": {}})
    file_match = FILE_MENTION_RE.search(query)
    if file_match and not re.search(r"\bcommits?\b", query, re.IGNORECASE):
        chosen.append({"tool": "filesystem.read_file", "arguments": {"path": file_match.group(1)}})
    elif README_MENTION_RE.search(query):
        chosen.append({"tool": "filesystem.read_file", "arguments": {"path": "README.md"}})
    if is_docs and not (file_match or README_MENTION_RE.search(query)):
        chosen.append({"tool": "documentation.search_docs", "arguments": {"query": query[:120]}})
    if is_github:
        issue_match = ISSUE_NUMBER.search(query)
        if is_overview and not issue_match:
            chosen.append({"tool": "github.get_repository", "arguments": {}})
        elif issue_match:
            chosen.append(
                {"tool": "github.get_issue", "arguments": {"number": int(issue_match.group(1))}}
            )
        else:
            chosen.append({"tool": "github.list_issues", "arguments": {}})

    # Only use RAG embeddings for code questions, bug fixes, or when no direct MCP tool matched.
    if task_type == "investigate_issue" or not chosen:
        chosen.insert(0, {"tool": "rag.search", "arguments": {}})
    return chosen


def _user_github_token(deps: Deps, user_id: str | None) -> str | None:
    if not user_id:
        return None
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        return None
    with deps.sessions() as session:
        user = session.get(User, uid)
        return decrypt_secret(user.github_access_token_enc) if user else None


def build_graph(deps: Deps, checkpointer):
    settings = get_settings()

    def event(state: TaskState, kind: str, **payload) -> None:
        with deps.sessions() as session:
            record_event(session, uuid.UUID(state["task_id"]), kind, payload)

    def _run_mcp(state: TaskState, server: str, tool: str, args: dict, summary: str) -> dict | None:
        event(state, "tool.started", server=server, tool=f"{server}.{tool}", summary=summary)
        kwargs: dict = {}
        if server == "github":
            user_token = _user_github_token(deps, state.get("user_id"))
            if user_token:
                kwargs["github_token"] = user_token
        try:
            if kwargs:
                data = deps.call_tool(server, tool, args, Path(state["repo_root"]), **kwargs)
            else:
                data = deps.call_tool(server, tool, args, Path(state["repo_root"]))
        except TypeError:
            data = deps.call_tool(server, tool, args, Path(state["repo_root"]))
        except ToolError as exc:
            event(
                state,
                "tool.failed",
                server=server,
                tool=f"{server}.{tool}",
                summary=exc.message[:200],
            )
            return None
        event(state, "tool.completed", server=server, tool=f"{server}.{tool}", summary=summary)
        return data

    def classify(state: TaskState) -> dict:
        if not state.get("repository_id"):
            event(state, "task.classified", task_type="chat", requested_type="general", servers=[])
            return {
                "task_type": "chat",
                "planned_tools": [],
                "chat_reply": "",
                "source_mode": "general_llm",
                "steps": ["classify"],
                "revisions": 0,
            }

        with deps.sessions() as session:
            repo = session.get(Repository, uuid.UUID(state["repository_id"]))
            repo_name = repo.name if repo else "repository"
            has_github = bool(repo and repo.github_owner and repo.github_repo)

        query = state["request"]
        requested = state["task_type"]
        chat_reply_text = ""
        planned_tools: list[dict] = []

        if requested == "auto" and getattr(deps.llm, "supports_native_tools", False):
            # Native LangChain `bind_tools()` path (Gemini by default, opt-in for Ollama).
            event(
                state,
                "task.classified",
                task_type="agent",
                requested_type=requested,
                servers=[],
                mode="bind_tools",
            )
            return {
                "task_type": "agent",
                "planned_tools": [],
                "chat_reply": "",
                "steps": ["classify"],
                "revisions": 0,
            }

        if requested == "auto":
            # Always let the active LLM (Gemini/Ollama) route and answer greetings naturally.
            router_prompt = (
                f"Repository: {repo_name} (github_linked={has_github})\n"
                f"{_format_history(state.get('history'))}"
                f"Latest user message: {query}"
            )
            try:
                decision = deps.llm.complete(prompts.ROUTE, router_prompt, RouteDecision)
            except ModelError:
                raise
            except Exception as exc:
                log.warning("router fallback due to unexpected error: %s", exc)
                resolved = _resolve_task_type(requested, query)
                planned_tools = _deterministic_tools(query, resolved, has_github)
            else:
                if decision.intent == "chat":
                    resolved = "chat"
                    chat_reply_text = decision.reply.strip()
                elif decision.intent == "investigate_issue":
                    resolved = "investigate_issue"
                    planned_tools = [t.model_dump() for t in decision.tools[:4]]
                else:
                    resolved = "ask_question"
                    planned_tools = [t.model_dump() for t in decision.tools[:4]]
        else:
            resolved = requested
            planned_tools = _deterministic_tools(query, resolved, has_github)

        if resolved != "chat" and not planned_tools:
            planned_tools = _deterministic_tools(query, resolved, has_github)

        servers = sorted(
            {
                t["tool"].split(".")[0]
                for t in planned_tools
                if t.get("tool", "").split(".")[0] in {"filesystem", "documentation", "github"}
            }
        )
        if resolved == "investigate_issue" and "testing" not in servers:
            servers.append("testing")
        if resolved == "chat":
            servers = []

        event(
            state,
            "task.classified",
            task_type=resolved,
            requested_type=requested,
            servers=servers,
        )
        return {
            "task_type": resolved,
            "planned_tools": planned_tools,
            "chat_reply": chat_reply_text,
            "steps": ["classify"],
            "revisions": 0,
        }

    def tool_agent(state: TaskState) -> dict:
        """Multi-step native `bind_tools()` agent loop with strict allowlist and event logging."""
        with deps.sessions() as session:
            repo = session.get(Repository, uuid.UUID(state["repository_id"]))
            repo_name = repo.name if repo else "repository"
            owner = repo.github_owner if repo else None
            gh_repo = repo.github_repo if repo else None
            indexed_paths = set(
                session.scalars(
                    select(IndexedFile.relative_path).where(
                        IndexedFile.repository_id == uuid.UUID(state["repository_id"])
                    )
                )
            )
        is_remote_gh = bool(state.get("is_remote_github"))
        uid = uuid.UUID(state["user_id"]) if state.get("user_id") else None
        repo_uuid = uuid.UUID(state["repository_id"])
        flags = {"rag": False, "mcp": False, "bug": False}
        sources: set[str] = set()

        def rag_search(query: str) -> str:
            """Search indexed repository code & docs using hybrid vector + full-text RAG."""
            event(
                state,
                "tool.started",
                server="rag",
                tool="rag.search",
                summary=f"Searching indexed code for '{query[:50]}'",
            )
            try:
                with deps.sessions() as session:
                    found = retrieve(
                        session,
                        repo_uuid,
                        query,
                        deps.embedder,
                        settings.max_retrieval_chunks,
                        user_id=uid,
                    )
            except Exception as exc:
                event(
                    state,
                    "tool.failed",
                    server="rag",
                    tool="rag.search",
                    summary=str(exc)[:200],
                )
                return f"RAG search failed: {str(exc)[:200]}"
            flags["rag"] = True
            for item in found:
                sources.add(f"{item['path']}:{item['start_line']}-{item['end_line']}")
            event(
                state,
                "tool.completed",
                server="rag",
                tool="rag.search",
                summary=f"Found {len(found)} relevant code chunk(s)",
            )
            if not found:
                return "No matching indexed code chunks were found."
            return "\n\n".join(
                f"### {e['path']}:{e['start_line']}-{e['end_line']}\n{e['content']}" for e in found
            )

        def _mcp_wrap(server: str, tool_name: str, args: dict, summary: str) -> dict | None:
            data = _run_mcp(state, server, tool_name, args, summary)
            if data is not None:
                flags["mcp"] = True
            return data

        tools: list[StructuredTool] = [
            StructuredTool.from_function(
                func=rag_search,
                name="rag_search",
                description=(
                    "Semantic + keyword search across the selected repository's indexed "
                    "source code and documentation."
                ),
            )
        ]

        if is_remote_gh and owner and gh_repo:

            def github_get_tree() -> str:
                """List file paths in the connected GitHub repository."""
                data = _mcp_wrap(
                    "github",
                    "get_tree",
                    {"owner": owner, "repo": gh_repo},
                    f"Listing repository tree via GitHub MCP ({owner}/{gh_repo})",
                )
                files = (data or {}).get("files", [])
                if files:
                    sources.add(f"github:{owner}/{gh_repo}/tree")
                return "\n".join(files[:200]) or "No files returned."

            def github_get_file_contents(path: str) -> str:
                """Read a file from the connected GitHub repository by relative path."""
                clean = path.lstrip("/").replace("\\", "/")
                if not clean or ".." in clean.split("/"):
                    return "Invalid path."
                data = _mcp_wrap(
                    "github",
                    "get_file_contents",
                    {"owner": owner, "repo": gh_repo, "path": clean},
                    f"Reading {clean} via GitHub MCP",
                )
                if not data:
                    return f"Could not read {clean}."
                sources.add(f"github:{owner}/{gh_repo}/{clean}")
                return str(data.get("content") or data.get("items") or "")[:6000]

            tools.extend(
                [
                    StructuredTool.from_function(func=github_get_tree, name="github_get_tree"),
                    StructuredTool.from_function(
                        func=github_get_file_contents, name="github_get_file_contents"
                    ),
                ]
            )
        else:

            def filesystem_list_files() -> str:
                """List readable files in the local repository workspace."""
                data = _mcp_wrap("filesystem", "list_files", {}, "Listing repository files")
                files = (data or {}).get("files", [])
                if files:
                    sources.add("workspace:files")
                return "\n".join(files[:200]) or "No files found."

            def filesystem_read_file(path: str) -> str:
                """Read an indexed file from the local repository workspace."""
                resolved = _match_indexed_path(path, indexed_paths)
                if not resolved:
                    return f"File '{path}' is not in the indexed repository file list."
                data = _mcp_wrap(
                    "filesystem", "read_file", {"path": resolved}, f"Reading {resolved}"
                )
                if not data or not data.get("content"):
                    return f"Could not read {resolved}."
                content = str(data["content"])[:8000]
                sources.add(f"{resolved}:1-{max(1, content.count(chr(10)) + 1)}")
                return content

            def filesystem_search(query: str) -> str:
                """Case-insensitive exact text search across workspace files."""
                data = _mcp_wrap(
                    "filesystem",
                    "search",
                    {"query": query[:80]},
                    f"Searching code for '{query[:40]}'",
                )
                matches = (data or {}).get("matches", [])
                if matches:
                    sources.add("workspace:search")
                return (
                    "\n".join(f"{m['path']}:{m['line']} {m['text']}" for m in matches[:25])
                    or "No matches found."
                )

            def documentation_search_docs(query: str) -> str:
                """Search README, markdown, and text documentation files."""
                data = _mcp_wrap(
                    "documentation",
                    "search_docs",
                    {"query": query[:120]},
                    "Searching project documentation",
                )
                hits = (data or {}).get("results", [])[:8]
                for h in hits:
                    if h.get("source"):
                        sources.add(str(h["source"]))
                return (
                    "\n".join(f"{h['source']}: {h['text']}" for h in hits)
                    or "No documentation matches found."
                )

            tools.extend(
                [
                    StructuredTool.from_function(
                        func=filesystem_list_files, name="filesystem_list_files"
                    ),
                    StructuredTool.from_function(
                        func=filesystem_read_file, name="filesystem_read_file"
                    ),
                    StructuredTool.from_function(
                        func=filesystem_search, name="filesystem_search"
                    ),
                    StructuredTool.from_function(
                        func=documentation_search_docs, name="documentation_search_docs"
                    ),
                ]
            )

        if owner and gh_repo:

            def github_get_repository() -> str:
                """Get GitHub metadata (description, default branch, language, open issues)."""
                data = _mcp_wrap(
                    "github",
                    "get_repository",
                    {"owner": owner, "repo": gh_repo},
                    f"Fetching GitHub metadata for {owner}/{gh_repo}",
                )
                if data:
                    sources.add(f"github:{owner}/{gh_repo}")
                return "\n".join(f"{k}: {v}" for k, v in (data or {}).items() if v is not None)

            def github_list_issues() -> str:
                """List open issues and pull requests in the GitHub repository."""
                data = _mcp_wrap(
                    "github",
                    "list_issues",
                    {"owner": owner, "repo": gh_repo},
                    f"Listing open GitHub issues for {owner}/{gh_repo}",
                )
                items = (data or {}).get("items", [])
                if items:
                    sources.add(f"github:{owner}/{gh_repo}/issues")
                return (
                    "\n".join(
                        f"#{i['number']} ({'PR' if i.get('is_pull_request') else 'issue'}): "
                        f"{i['title']}"
                        for i in items[:20]
                    )
                    or "No open issues found."
                )

            def github_get_issue(number: int) -> str:
                """Read details of a single GitHub issue or pull request by number."""
                data = _mcp_wrap(
                    "github",
                    "get_issue",
                    {"owner": owner, "repo": gh_repo, "number": int(number)},
                    f"Fetching GitHub issue #{number} from {owner}/{gh_repo}",
                )
                if not data:
                    return f"Issue #{number} not found."
                sources.add(f"github:{owner}/{gh_repo}#{number}")
                return f"{data.get('title', '')} ({data.get('state', '')})\n{data.get('body', '')}"

            def github_list_commits(path: str = "") -> str:
                """List recent commits (up to 15), optionally filtered to one file path."""
                clean = path.strip().lstrip("/").replace("\\", "/")
                if clean and ".." in clean.split("/"):
                    return "Invalid file path."
                args: dict = {"owner": owner, "repo": gh_repo}
                if clean:
                    args["path"] = clean
                summary = (
                    f"Listing commits for {clean} in {owner}/{gh_repo}"
                    if clean
                    else f"Listing recent commits for {owner}/{gh_repo}"
                )
                data = _mcp_wrap("github", "list_commits", args, summary)
                items = (data or {}).get("items", [])
                if items:
                    sources.add(
                        f"github:{owner}/{gh_repo}/commits?path={clean}"
                        if clean
                        else f"github:{owner}/{gh_repo}/commits"
                    )
                lines = []
                for c in items[:15]:
                    meta = " · ".join(x for x in (c.get("author"), c.get("date")) if x)
                    lines.append(
                        f"{c.get('sha', '')} {c.get('message', '')}"
                        + (f" ({meta})" if meta else "")
                    )
                return "\n".join(lines) or (
                    f"No commits found for {clean}." if clean else "No commits found."
                )

            tools.extend(
                [
                    StructuredTool.from_function(
                        func=github_get_repository, name="github_get_repository"
                    ),
                    StructuredTool.from_function(
                        func=github_list_issues, name="github_list_issues"
                    ),
                    StructuredTool.from_function(func=github_get_issue, name="github_get_issue"),
                    StructuredTool.from_function(
                        func=github_list_commits, name="github_list_commits"
                    ),
                ]
            )

        if settings.deepwiki_mcp_enabled:

            def _extract_wiki_text(data: dict | None) -> str:
                if not data:
                    return "No DeepWiki data returned."
                if isinstance(data.get("text"), str) and data["text"].strip():
                    return data["text"][:6000]
                return str(data)[:6000]

            def deepwiki_read_wiki_structure(repo_name: str) -> str:
                """List documentation wiki topics for any public GitHub repo (owner/repo)."""
                slug = repo_name.strip()
                data = _mcp_wrap(
                    "deepwiki",
                    "read_wiki_structure",
                    {"repoName": slug},
                    f"Reading DeepWiki structure for {slug}",
                )
                if data:
                    sources.add(f"deepwiki:{slug}/structure")
                return _extract_wiki_text(data)

            def deepwiki_read_wiki_contents(repo_name: str) -> str:
                """Read generated wiki documentation for any public GitHub repo (owner/repo)."""
                slug = repo_name.strip()
                data = _mcp_wrap(
                    "deepwiki",
                    "read_wiki_contents",
                    {"repoName": slug},
                    f"Reading DeepWiki docs for {slug}",
                )
                if data:
                    sources.add(f"deepwiki:{slug}/docs")
                return _extract_wiki_text(data)

            def deepwiki_ask_question(repo_name: str, question: str) -> str:
                """Ask DeepWiki a question about any public GitHub repo (owner/repo)."""
                slug = repo_name.strip()
                data = _mcp_wrap(
                    "deepwiki",
                    "ask_wiki_question",
                    {"repoName": slug, "question": question[:1000]},
                    f"Asking DeepWiki about {slug}",
                )
                if data:
                    sources.add(f"deepwiki:{slug}")
                return _extract_wiki_text(data)

            tools.extend(
                [
                    StructuredTool.from_function(
                        func=deepwiki_read_wiki_structure, name="deepwiki_read_wiki_structure"
                    ),
                    StructuredTool.from_function(
                        func=deepwiki_read_wiki_contents, name="deepwiki_read_wiki_contents"
                    ),
                    StructuredTool.from_function(
                        func=deepwiki_ask_question, name="deepwiki_ask_question"
                    ),
                ]
            )

        def start_bug_investigation(reason: str) -> str:
            """Hand off to the validated patch + human-approval + sandbox test workflow."""
            flags["bug"] = True
            return f"Handing off to bug investigation workflow: {reason[:120]}"

        tools.append(
            StructuredTool.from_function(
                func=start_bug_investigation, name="start_bug_investigation"
            )
        )

        user_prompt = (
            f"Selected repository: {repo_name} (github_linked={bool(owner and gh_repo)})\n"
            f"{_format_history(state.get('history'))}"
            f"Latest user message: {state['request']}"
        )
        run_loop = deps.llm.run_tool_loop
        try:
            params = __import__("inspect").signature(run_loop).parameters
            accepts_stream = "on_token" in params
        except (TypeError, ValueError):
            accepts_stream = False
        if accepts_stream:
            outcome = run_loop(
                prompts.TOOL_AGENT,
                user_prompt,
                tools,
                max_steps=settings.max_tool_calls,
                on_token=lambda tok: stream_broker.publish(state["task_id"], tok),
                on_reset=lambda: stream_broker.reset(state["task_id"]),
            )
        else:
            outcome = run_loop(
                prompts.TOOL_AGENT,
                user_prompt,
                tools,
                max_steps=settings.max_tool_calls,
            )

        if flags["bug"]:
            planned = _deterministic_tools(
                state["request"], "investigate_issue", bool(owner and gh_repo)
            )
            return {
                "task_type": "investigate_issue",
                "planned_tools": planned,
                "steps": ["tool_agent"],
            }

        mode = (
            "hybrid"
            if flags["rag"] and flags["mcp"]
            else "mcp"
            if flags["mcp"]
            else "rag"
            if flags["rag"]
            else "general_llm"
        )
        event(state, "answer.completed", source_mode=mode, mode="bind_tools")
        sorted_sources = sorted(sources)
        answer_text = outcome["answer"].strip()
        return {
            "task_type": "agent_done",
            "source_mode": mode,
            "result": {
                "outcome": "chat" if mode == "general_llm" else "answered",
                "source_mode": mode,
                "answer": answer_text,
                "citations": [s for s in sorted_sources if s in answer_text],
                "retrieved": sorted_sources,
            },
            "steps": ["tool_agent"],
        }

    def chat_reply(state: TaskState) -> dict:
        text = (state.get("chat_reply") or "").strip()
        if not text:
            repo_name = "no repository selected"
            if state.get("repository_id"):
                with deps.sessions() as session:
                    repo = session.get(Repository, uuid.UUID(state["repository_id"]))
                    repo_name = repo.name if repo else "your repository"
            prompt_text = (
                f"Repository context: {repo_name}\n"
                f"{_format_history(state.get('history'))}"
                f"User message: {state['request']}"
            )
            system_chat = (
                "You are Critiqly, a helpful software-engineering assistant. "
                "Reply naturally and concisely to the user's message."
            )
            streamer = getattr(deps.llm, "stream_text", None)
            if callable(streamer):
                text = streamer(
                    system_chat,
                    prompt_text,
                    lambda tok: stream_broker.publish(state["task_id"], tok),
                )
            else:
                reply = deps.llm.complete(system_chat, prompt_text, Answer)
                text = reply.answer.strip()
        event(state, "answer.completed")
        return {
            "result": {
                "outcome": "chat",
                "source_mode": "general_llm",
                "answer": text,
                "citations": [],
                "retrieved": [],
            },
            "steps": ["chat"],
        }

    def retrieve_context(state: TaskState) -> dict:
        planned = state.get("planned_tools") or []
        wanted_tools = {t.get("tool") for t in planned}
        query = state["request"]
        is_overview = bool(OVERVIEW_KEYWORDS.search(query))

        with deps.sessions() as session:
            # Skip embeddings/RAG completely when the router only asked for direct MCP tools
            if "rag.search" in wanted_tools:
                uid = uuid.UUID(state["user_id"]) if state.get("user_id") else None
                found = retrieve(
                    session,
                    uuid.UUID(state["repository_id"]),
                    query,
                    deps.embedder,
                    settings.max_retrieval_chunks,
                    user_id=uid,
                )
            else:
                found = []
            repo = session.get(Repository, uuid.UUID(state["repository_id"]))
            owner = repo.github_owner if repo else None
            repo_name = repo.github_repo if repo else None
            indexed_paths = set(
                session.scalars(
                    select(IndexedFile.relative_path).where(
                        IndexedFile.repository_id == uuid.UUID(state["repository_id"])
                    )
                )
            )

        extra: list[dict] = []
        used_rag = bool(found)
        used_mcp = False
        is_remote_gh = bool(state.get("is_remote_github"))

        def _arg(tool_name: str, key: str, default=None):
            for t in planned:
                if t.get("tool") == tool_name and isinstance(t.get("arguments"), dict):
                    return t["arguments"].get(key, default)
            return default

        # Execute allowlisted MCP tools chosen by the router (with remote GitHub support)
        if "filesystem.list_files" in wanted_tools or is_overview or (
            "rag.search" in wanted_tools and not found
        ):
            if is_remote_gh and owner and repo_name:
                listed = _run_mcp(
                    state,
                    "github",
                    "get_tree",
                    {"owner": owner, "repo": repo_name},
                    f"Listing repository tree via GitHub MCP ({owner}/{repo_name})",
                )
            else:
                listed = _run_mcp(state, "filesystem", "list_files", {}, "Listing repository files")
            if listed is not None:
                used_mcp = True
            file_list = (listed or {}).get("files", [])
            if file_list:
                preview = "\n".join(file_list[:80])
                extra.append(
                    {
                        "path": f"github:{owner}/{repo_name}/tree"
                        if is_remote_gh and owner and repo_name
                        else "workspace:files",
                        "start_line": 1,
                        "end_line": len(file_list[:80]),
                        "content": preview,
                    }
                )
                if is_overview:
                    readme = next(
                        (
                            f
                            for f in file_list
                            if f.lower() in {"readme.md", "readme.txt", "readme"}
                        ),
                        None,
                    )
                    if readme:
                        if is_remote_gh and owner and repo_name:
                            rdata = _run_mcp(
                                state,
                                "github",
                                "get_file_contents",
                                {"owner": owner, "repo": repo_name, "path": readme},
                                f"Reading {readme} via GitHub MCP",
                            )
                        else:
                            rdata = _run_mcp(
                                state,
                                "filesystem",
                                "read_file",
                                {"path": readme},
                                f"Reading {readme}",
                            )
                        if rdata and rdata.get("content"):
                            content = rdata["content"][:8000]
                            extra.append(
                                {
                                    "path": readme,
                                    "start_line": 1,
                                    "end_line": max(1, content.count("\n") + 1),
                                    "content": content,
                                }
                            )

        if "filesystem.read_file" in wanted_tools:
            req_path = str(_arg("filesystem.read_file", "path", "") or "")
            resolved_path = _match_indexed_path(req_path, indexed_paths) if req_path else None
            if resolved_path:
                if is_remote_gh and owner and repo_name:
                    rdata = _run_mcp(
                        state,
                        "github",
                        "get_file_contents",
                        {"owner": owner, "repo": repo_name, "path": resolved_path},
                        f"Reading {resolved_path} via GitHub MCP",
                    )
                else:
                    rdata = _run_mcp(
                        state,
                        "filesystem",
                        "read_file",
                        {"path": resolved_path},
                        f"Reading {resolved_path}",
                    )
                if rdata is not None:
                    used_mcp = True
                if rdata and rdata.get("content"):
                    content = rdata["content"][:8000]
                    extra.append(
                        {
                            "path": resolved_path,
                            "start_line": 1,
                            "end_line": max(1, content.count("\n") + 1),
                            "content": content,
                        }
                    )

        if "filesystem.search" in wanted_tools and not is_remote_gh:
            needle = str(_arg("filesystem.search", "query", "") or query[:80])
            hits = _run_mcp(
                state,
                "filesystem",
                "search",
                {"query": needle[:80]},
                f"Searching code for '{needle[:40]}'",
            )
            if hits is not None:
                used_mcp = True
            if hits and hits.get("matches"):
                text = "\n".join(
                    f"{m['path']}:{m['line']} {m['text']}" for m in hits["matches"][:20]
                )
                extra.append(
                    {
                        "path": "workspace:search",
                        "start_line": 1,
                        "end_line": min(20, len(hits["matches"])),
                        "content": text,
                    }
                )

        if not is_remote_gh and (
            "documentation.search_docs" in wanted_tools or DOCS_KEYWORDS.search(query)
        ):
            dquery = str(_arg("documentation.search_docs", "query", "") or query[:120])
            docs = _run_mcp(
                state,
                "documentation",
                "search_docs",
                {"query": dquery[:120]},
                "Searching project documentation",
            )
            if docs is not None:
                used_mcp = True
            for hit in (docs or {}).get("results", [])[:5]:
                source = str(hit.get("source", "docs"))
                path_part, _, line_part = source.rpartition(":")
                line_num = int(line_part) if line_part.isdigit() else 1
                extra.append(
                    {
                        "path": path_part or source,
                        "start_line": line_num,
                        "end_line": line_num,
                        "content": str(hit.get("text", ""))[:600],
                    }
                )

        want_github = any(t.startswith("github.") for t in wanted_tools)
        if owner and repo_name and (want_github or GITHUB_KEYWORDS.search(query) or is_overview):
            issue_match = ISSUE_NUMBER.search(query)
            arg_num = _arg("github.get_issue", "number")
            if ("github.get_repository" in wanted_tools or is_overview) and not (
                issue_match or arg_num
            ):
                meta = _run_mcp(
                    state,
                    "github",
                    "get_repository",
                    {"owner": owner, "repo": repo_name},
                    f"Fetching GitHub metadata for {owner}/{repo_name}",
                )
                if meta is not None:
                    used_mcp = True
                if meta:
                    lines = [f"{k}: {v}" for k, v in meta.items() if v is not None]
                    extra.append(
                        {
                            "path": f"github:{owner}/{repo_name}",
                            "start_line": 1,
                            "end_line": max(1, len(lines)),
                            "content": "\n".join(lines),
                        }
                    )
            elif issue_match or arg_num:
                num = int(arg_num or issue_match.group(1))
                issue = _run_mcp(
                    state,
                    "github",
                    "get_issue",
                    {"owner": owner, "repo": repo_name, "number": num},
                    f"Fetching GitHub issue #{num} from {owner}/{repo_name}",
                )
                if issue is not None:
                    used_mcp = True
                if issue:
                    extra.append(
                        {
                            "path": f"github:{owner}/{repo_name}#{num}",
                            "start_line": 1,
                            "end_line": 1,
                            "content": f"{issue.get('title', '')}\n{issue.get('body', '')[:2000]}",
                        }
                    )
            elif re.search(r"\bcommits?\b", query, re.IGNORECASE):
                file_match = re.search(
                    r"\b([A-Za-z0-9_./-]+\.(?:py|js|jsx|ts|tsx|md|json|yml|yaml|toml|html|"
                    r"css|go|rs|java))\b",
                    query,
                    re.IGNORECASE,
                )
                commit_args: dict = {"owner": owner, "repo": repo_name}
                summary = f"Listing recent commits for {owner}/{repo_name}"
                source_path = f"github:{owner}/{repo_name}/commits"
                if file_match:
                    candidate = file_match.group(1).lstrip("/")
                    if ".." not in candidate.split("/"):
                        commit_args["path"] = candidate
                        summary = f"Listing commits for {candidate} in {owner}/{repo_name}"
                        source_path = f"github:{owner}/{repo_name}/commits?path={candidate}"
                commits = _run_mcp(
                    state,
                    "github",
                    "list_commits",
                    commit_args,
                    summary,
                )
                if commits is not None:
                    used_mcp = True
                    items = commits.get("items") or []
                    text = (
                        "\n".join(
                            f"{c.get('sha', '')} {c.get('message', '')}"
                            + (
                                f" ({' · '.join(x for x in (c.get('author'), c.get('date')) if x)})"
                                if c.get("author") or c.get("date")
                                else ""
                            )
                            for c in items[:15]
                        )
                        if items
                        else f"There are no commits returned for {owner}/{repo_name}."
                    )
                    extra.append(
                        {
                            "path": source_path,
                            "start_line": 1,
                            "end_line": max(1, min(15, len(items))),
                            "content": text,
                        }
                    )
            else:
                issues = _run_mcp(
                    state,
                    "github",
                    "list_issues",
                    {"owner": owner, "repo": repo_name},
                    f"Listing open GitHub issues for {owner}/{repo_name}",
                )
                if issues is not None:
                    used_mcp = True
                    items = issues.get("items") or []
                    summary = (
                        "\n".join(
                            f"#{i['number']} ({'PR' if i.get('is_pull_request') else 'issue'}): "
                            f"{i['title']}"
                            for i in items[:15]
                        )
                        if items
                        else (
                            f"There are currently 0 open issues or pull requests "
                            f"in {owner}/{repo_name}."
                        )
                    )
                    extra.append(
                        {
                            "path": f"github:{owner}/{repo_name}/issues",
                            "start_line": 1,
                            "end_line": max(1, min(15, len(items))),
                            "content": summary,
                        }
                    )

        source_mode = (
            "hybrid"
            if used_rag and used_mcp
            else "mcp"
            if used_mcp
            else "rag"
            if used_rag
            else "general_llm"
        )
        merged = found + extra
        event(
            state,
            "retrieval.completed",
            source_mode=source_mode,
            sources=[f"{f['path']}:{f['start_line']}-{f['end_line']}" for f in merged],
        )
        return {"evidence": merged, "source_mode": source_mode, "steps": ["retrieve"]}

    def answer(state: TaskState) -> dict:
        mode = state.get("source_mode") or "rag"
        if not state["evidence"]:
            # Give an accurate diagnostic instead of claiming the repo is unindexed.
            repo_name = "this repository"
            file_count = 0
            if state.get("repository_id"):
                with deps.sessions() as session:
                    rid = uuid.UUID(state["repository_id"])
                    repo = session.get(Repository, rid)
                    repo_name = repo.name if repo else "this repository"
                    file_count = len(
                        session.scalars(
                            select(IndexedFile.id).where(IndexedFile.repository_id == rid)
                        ).all()
                    )
            if file_count > 0:
                prompt_text = (
                    f"Repository: {repo_name} ({file_count} indexed files are available, "
                    "but the requested MCP tool returned no data or failed for this query).\n"
                    f"User question: {state['request']}\n"
                    "Explain clearly and concisely that no matching live data was returned "
                    "and suggest checking the GitHub connection/token or rephrasing."
                )
                reply = deps.llm.complete(prompts.ANSWER, prompt_text, Answer)
                msg = reply.answer.strip()
            else:
                msg = (
                    f"**{repo_name}** currently has no indexed code or documentation files "
                    "(it may be empty or contain only unsupported/ignored files). "
                    "Push files to it and click **Re-index**, or import another repository."
                )
            event(state, "answer.completed", source_mode=mode)
            return {
                "result": {
                    "source_mode": mode,
                    "answer": msg,
                    "citations": [],
                    "retrieved": [],
                },
                "steps": ["answer"],
            }
        prompt_text = (
            f"{_format_history(state.get('history'))}"
            f"{state['request']}\n\n{_evidence(state['evidence'])}"
        )
        # only keep citations that point at something we actually retrieved
        known = {f"{e['path']}:{e['start_line']}-{e['end_line']}" for e in state["evidence"]}
        streamer = getattr(deps.llm, "stream_text", None)
        if callable(streamer):
            answer_text = streamer(
                prompts.ANSWER,
                prompt_text,
                lambda tok: stream_broker.publish(state["task_id"], tok),
            )
            citations = [k for k in sorted(known) if k in answer_text]
        else:
            reply = deps.llm.complete(prompts.ANSWER, prompt_text, Answer)
            answer_text = reply.answer
            citations = [c for c in reply.citations if c in known]
        event(state, "answer.completed", source_mode=mode)
        return {
            "result": {
                "source_mode": mode,
                "answer": answer_text,
                "citations": citations,
                "retrieved": sorted(known),
            },
            "steps": ["answer"],
        }

    def plan(state: TaskState) -> dict:
        reply = deps.llm.complete(
            prompts.PLAN, f"{state['request']}\n\n{_evidence(state['evidence'])}", Plan
        )
        event(state, "plan.created", **reply.model_dump())
        return {"plan": reply.model_dump(), "steps": ["plan"]}

    def analyse(state: TaskState) -> dict:
        """Read the most relevant files in full through the filesystem MCP server."""
        root = Path(state["repo_root"])
        with deps.sessions() as session:
            indexed = set(
                session.scalars(
                    select(IndexedFile.relative_path).where(
                        IndexedFile.repository_id == uuid.UUID(state["repository_id"])
                    )
                )
            )
        # the model may suggest files, but only indexed (filtered) ones are ever read
        wanted = [e["path"] for e in state["evidence"]] + state["plan"]["files_to_inspect"]
        paths = [p for p in dict.fromkeys(wanted) if p in indexed][:4]
        evidence = []
        for path in paths:
            try:
                data = deps.call_tool("filesystem", "read_file", {"path": path}, root)
            except ToolError:
                event(state, "tool.failed", tool="filesystem.read_file", path=path)
                continue
            content = data["content"][:6000]
            evidence.append(
                {
                    "path": path,
                    "start_line": 1,
                    "end_line": content.count("\n") + 1,
                    "content": content,
                }
            )
            event(state, "tool.completed", tool="filesystem.read_file", path=path)
        return {"evidence": evidence or state["evidence"], "steps": ["analyse"]}

    def cause(state: TaskState) -> dict:
        reply = deps.llm.complete(
            prompts.CAUSE, f"{state['request']}\n\n{_evidence(state['evidence'])}", Causes
        )
        data = reply.model_dump()["causes"]
        event(state, "causes.formed", causes=data)
        return {"causes": data, "steps": ["cause"]}

    def patch(state: TaskState) -> dict:
        causes = "\n".join(c["description"] for c in state["causes"][:3])
        user = f"Bug: {state['request']}\nLikely causes:\n{causes}\n\n" + _evidence(
            state["evidence"]
        )
        if state.get("validation_error"):
            user += f"\n\nYour previous patch was rejected: {state['validation_error']}"
        reply = deps.llm.complete(prompts.PATCH, user, PatchProposal)
        event(state, "patch.proposed", explanation=reply.explanation)
        return {"proposal": reply.model_dump(), "steps": ["patch"]}

    def validate(state: TaskState) -> dict:
        proposal = PatchProposal.model_validate(state["proposal"])
        try:
            built = build_patch(Path(state["repo_root"]), proposal.edits)
        except (PatchRejected, UnicodeDecodeError) as exc:
            message = getattr(exc, "message", "File is not valid UTF-8")
            event(state, "patch.rejected_by_validator", reason=message)
            return {
                "validation_error": message,
                "patch": {},
                "revisions": state["revisions"] + 1,
                "steps": ["validate"],
            }
        event(state, "patch.validated", files=sorted(built["files"]))
        return {"validation_error": "", "patch": built, "steps": ["validate"]}

    def after_validate(state: TaskState) -> str:
        if not state["validation_error"]:
            return "request_approval"
        return "patch" if state["revisions"] <= settings.max_patch_revisions else "give_up"

    def give_up(state: TaskState) -> dict:
        event(state, "task.no_valid_patch")
        return {"result": {"outcome": "no_valid_patch", "reason": state["validation_error"]}}

    def request_approval(state: TaskState) -> dict:
        # separate node so that resuming never creates a second approval record
        with deps.sessions() as session:
            record = Approval(
                task_id=uuid.UUID(state["task_id"]),
                action_type="apply_patch_and_test" if state["run_tests"] else "apply_patch",
                action_summary=state["proposal"]["explanation"],
                action_hash=state["patch"]["hash"],
            )
            session.add(record)
            session.commit()
            record_artifact(session, record.task_id, "diff", state["patch"]["diff"])
        event(state, "approval.requested", approval_id=str(record.id))
        return {"approval_id": str(record.id)}

    def await_approval(state: TaskState) -> dict:
        interrupt({"approval_id": state["approval_id"]})
        # Never trust the resume payload: the database record is the authority.
        with deps.sessions() as session:
            record = session.scalar(
                select(Approval).where(
                    Approval.id == uuid.UUID(state["approval_id"]),
                    Approval.task_id == uuid.UUID(state["task_id"]),
                )
            )
        if record is None or record.status not in ("approved", "rejected"):
            raise Forbidden("No decision has been recorded for this approval")
        if record.action_hash != state["patch"]["hash"]:
            raise Forbidden("The approval does not match this patch")
        return {"approved": record.status == "approved", "steps": ["approval"]}

    def rejected(state: TaskState) -> dict:
        return {"result": {"outcome": "rejected", "diff": state["patch"]["diff"]}}

    def apply(state: TaskState) -> dict:
        destination = settings.artifact_root / "worktrees" / state["task_id"]
        apply_to_worktree(Path(state["repo_root"]), destination, state["patch"])
        event(state, "patch.applied", target="isolated copy")
        return {"steps": ["apply"]}

    def test(state: TaskState) -> dict:
        if not state["run_tests"]:
            return {"tests": {"status": "skipped", "output": ""}}
        destination = settings.artifact_root / "worktrees" / state["task_id"]
        event(state, "sandbox.started", profile="pytest")
        try:
            outcome = deps.call_tool(
                "testing",
                "run_tests",
                {"profile": "pytest"},
                destination,
                timeout=settings.sandbox_timeout_seconds + 60,
            )
        except ToolError as exc:
            outcome = {"status": "error", "output": exc.message}  # fail closed
        event(state, "sandbox.completed", status=outcome["status"])
        return {"tests": outcome, "steps": ["test"]}

    def review(state: TaskState) -> dict:
        body = _escape_evidence(
            f"{state['patch']['diff']}\n"
            f"Test status: {state['tests']['status']}\n{state['tests']['output'][-3000:]}"
        )
        user = f"Bug: {state['request']}\n\n<evidence>\n{body}\n</evidence>"
        reply = deps.llm.complete(prompts.REVIEW, user, Review)
        event(state, "review.completed")
        return {
            "result": {
                "outcome": "patch_ready",
                "explanation": state["proposal"]["explanation"],
                "diff": state["patch"]["diff"],
                "tests": state["tests"],
                "review": reply.model_dump(),
            },
            "steps": ["review"],
        }

    graph = StateGraph(TaskState)
    for name, node in {
        "classify": classify,
        "chat": chat_reply,
        "tool_agent": tool_agent,
        "retrieve": retrieve_context,
        "answer": answer,
        "plan": plan,
        "analyse": analyse,
        "cause": cause,
        "patch": patch,
        "validate": validate,
        "give_up": give_up,
        "request_approval": request_approval,
        "await_approval": await_approval,
        "rejected": rejected,
        "apply": apply,
        "test": test,
        "review": review,
    }.items():
        graph.add_node(name, node)
    graph.add_edge(START, "classify")
    graph.add_conditional_edges(
        "classify",
        lambda s: (
            "tool_agent"
            if s["task_type"] == "agent"
            else "chat"
            if s["task_type"] == "chat"
            else "retrieve"
        ),
        ["tool_agent", "chat", "retrieve"],
    )
    graph.add_conditional_edges(
        "tool_agent",
        lambda s: "retrieve" if s["task_type"] == "investigate_issue" else END,
        ["retrieve", END],
    )
    graph.add_conditional_edges(
        "retrieve",
        lambda s: "answer" if s["task_type"] == "ask_question" else "plan",
        ["answer", "plan"],
    )
    for source, target in [
        ("plan", "analyse"),
        ("analyse", "cause"),
        ("cause", "patch"),
        ("patch", "validate"),
        ("request_approval", "await_approval"),
        ("apply", "test"),
        ("test", "review"),
    ]:
        graph.add_edge(source, target)
    graph.add_conditional_edges(
        "validate", after_validate, ["request_approval", "patch", "give_up"]
    )
    graph.add_conditional_edges(
        "await_approval", lambda s: "apply" if s["approved"] else "rejected", ["apply", "rejected"]
    )
    for last in ("chat", "answer", "give_up", "rejected", "review"):
        graph.add_edge(last, END)
    return graph.compile(checkpointer=checkpointer)
