"""Call MCP tools using FastMCP Client (local stdio servers + GitHub official remote MCP).

The server and tool are chosen by application code, never by the model.
"""

import asyncio
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport

from app.core.config import ROOT, get_settings
from app.core.errors import ToolError

log = logging.getLogger(__name__)

SERVERS = {
    "filesystem": "mcp_servers.filesystem_server.server",
    "testing": "mcp_servers.testing_server.server",
    "documentation": "mcp_servers.documentation_server.server",
    "github": "mcp_servers.github_server.server",
}
# Strict read-only allowlist when calling GitHub's official remote MCP server.
OFFICIAL_GITHUB_ALLOWED_TOOLS = frozenset(
    {
        "get_repository",
        "search_repositories",
        "get_tree",
        "get_file_contents",
        "search_code",
        "list_issues",
        "get_issue",
        "issue_read",
        "search_issues",
        "list_pull_requests",
        "get_pull_request",
        "list_commits",
        "list_branches",
    }
)
# Strict read-only allowlist for DeepWiki's free public remote MCP server.
DEEPWIKI_ALLOWED_TOOLS = frozenset(
    {
        "read_wiki_structure",
        "read_wiki_contents",
        "ask_wiki_question",
        "ask_question",
    }
)
_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
# Only these variables reach local stdio tool processes: no DB URL, JWT secret, or tokens.
PASSTHROUGH = (
    "PATH",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "DOCKER_HOST",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "PROGRAMFILES",
)


def _github_remote_transport(token_override: str | None = None) -> StreamableHttpTransport:
    settings = get_settings()
    token = token_override or settings.github_token or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise ToolError(
            "GitHub's official MCP server requires a GitHub OAuth session or GITHUB_TOKEN in .env."
        )
    url = settings.github_mcp_url.strip()
    if not url.startswith("https://"):
        raise ToolError("GITHUB_MCP_URL must use https://")
    return StreamableHttpTransport(
        url=url,
        headers={
            "Authorization": f"Bearer {token}",
            "X-MCP-Readonly": "true",
            "X-MCP-Toolsets": "repos,issues,pull_requests",
        },
    )


def _local_stdio_transport(
    server: str, root: Path, token_override: str | None = None
) -> StdioTransport:
    settings = get_settings()
    env = {k: os.environ[k] for k in PASSTHROUGH if k in os.environ}
    env |= {
        "PYTHONPATH": str(ROOT),
        "CRITIQLY_ALLOWED_ROOT": str(root),
        "SANDBOX_IMAGE": settings.sandbox_image,
        "SANDBOX_TIMEOUT_SECONDS": str(settings.sandbox_timeout_seconds),
    }
    if server == "github":
        token = token_override or settings.github_token or os.environ.get("GITHUB_TOKEN")
        if token:
            env["GITHUB_TOKEN"] = token
    return StdioTransport(command=sys.executable, args=["-m", SERVERS[server]], env=env)


def _deepwiki_remote_transport() -> StreamableHttpTransport:
    settings = get_settings()
    if not settings.deepwiki_mcp_enabled:
        raise ToolError("DeepWiki MCP is disabled. Set DEEPWIKI_MCP_ENABLED=true to enable it.")
    url = settings.deepwiki_mcp_url.strip()
    if not url.startswith("https://"):
        raise ToolError("DEEPWIKI_MCP_URL must use https://")
    # Public unauthenticated server: never attach GitHub or API tokens.
    return StreamableHttpTransport(url=url)


def _validate_deepwiki_args(tool: str, arguments: dict) -> dict:
    repo_name = str(arguments.get("repoName") or arguments.get("repo_name") or "").strip()
    parts = repo_name.split("/")
    if (
        not _REPO_SLUG_RE.match(repo_name)
        or len(parts) != 2
        or set(parts[0]) == {"."}
        or set(parts[1]) == {"."}
    ):
        raise ToolError("DeepWiki requires repoName in exact owner/repo format.")
    cleaned: dict[str, Any] = {"repoName": repo_name}
    if tool in ("ask_wiki_question", "ask_question"):
        question = str(arguments.get("question") or "").strip()
        if not question:
            raise ToolError("DeepWiki ask_question requires a non-empty question.")
        cleaned["question"] = question[:1000]
    return cleaned


def _build_transport(
    server: str, root: Path, github_token: str | None = None
) -> StdioTransport | StreamableHttpTransport:
    if server == "deepwiki":
        return _deepwiki_remote_transport()
    if server not in SERVERS:
        raise ToolError(f"Unknown MCP server: {server}")
    settings = get_settings()
    use_official = server == "github" and (
        settings.using_official_github_mcp
        or (settings.github_mcp_mode == "auto" and bool(github_token))
    )
    if use_official:
        return _github_remote_transport(github_token)
    return _local_stdio_transport(server, root, github_token)


def _extract_payload(result: Any) -> dict:
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        if isinstance(structured, list):
            return {"items": structured}
        if isinstance(structured, dict):
            # FastMCP / MCP v2 may wrap JSON-array tool results inside {"result": [...]}.
            if list(structured.keys()) == ["result"] and isinstance(structured["result"], list):
                return {"items": structured["result"]}
            return structured
    data = getattr(result, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        return {"items": data}
    text = "".join(getattr(block, "text", "") for block in (getattr(result, "content", None) or []))
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return {"text": text[:8000]}
    return parsed if isinstance(parsed, dict) else {"items": parsed}


def _normalize_official_github(tool: str, payload: dict) -> dict:
    """Normalize official GitHub MCP payloads to Critiqly's compact schema."""
    if tool == "get_repository":
        items = payload.get("items")
        if isinstance(items, list) and items and isinstance(items[0], dict):
            item = items[0]
            keys = ("full_name", "description", "default_branch", "language", "open_issues_count")
            return {k: item.get(k) for k in keys}
        return payload
    if tool == "list_issues":
        raw_items = payload.get("issues") or payload.get("items") or []
        if not isinstance(raw_items, list):
            return {"items": []}
        return {
            "items": [
                {
                    "number": i.get("number"),
                    "title": i.get("title", ""),
                    "is_pull_request": bool(i.get("pull_request") or i.get("is_pull_request")),
                }
                for i in raw_items[:30]
                if isinstance(i, dict)
            ]
        }
    if tool == "get_tree":
        if isinstance(payload.get("files"), list):
            return payload
        raw = payload.get("items") or []
        if isinstance(raw, list):
            return {
                "files": [
                    str(i.get("path") or i.get("name"))
                    for i in raw[:200]
                    if isinstance(i, dict) and (i.get("path") or i.get("name"))
                ]
            }
        return {"files": []}
    if tool == "list_commits":
        raw_items = (
            payload.get("items") or payload.get("commits") or payload.get("result") or []
        )
        if not isinstance(raw_items, list):
            return {"items": []}
        normalized = []
        for c in raw_items[:15]:
            if not isinstance(c, dict):
                continue
            commit_obj = c.get("commit") if isinstance(c.get("commit"), dict) else {}
            raw_author = commit_obj.get("author")
            author_obj = raw_author if isinstance(raw_author, dict) else {}
            msg = str(c.get("message") or commit_obj.get("message") or "").splitlines()
            normalized.append(
                {
                    "sha": str(c.get("sha") or "")[:7],
                    "message": (msg[0] if msg else "")[:120],
                    "author": str(
                        c.get("author")
                        if isinstance(c.get("author"), str)
                        else author_obj.get("name")
                        or (
                            c.get("author", {}).get("login")
                            if isinstance(c.get("author"), dict)
                            else ""
                        )
                        or ""
                    ),
                    "date": str(c.get("date") or author_obj.get("date") or ""),
                }
            )
        return {"items": normalized}
    if tool == "get_issue":
        return {
            "title": payload.get("title", ""),
            "state": payload.get("state", ""),
            "body": str(payload.get("body") or "")[:8000],
        }
    return payload


def _map_official_github_call(
    tool: str, arguments: dict, available: set[str]
) -> tuple[str, dict]:
    """Map Critiqly's canonical GitHub calls to the official GitHub MCP server schema."""
    owner = arguments.get("owner", "")
    repo = arguments.get("repo", "")
    if tool == "get_repository":
        if "get_repository" in available:
            return "get_repository", {"owner": owner, "repo": repo}
        return "search_repositories", {"query": f"repo:{owner}/{repo}"}
    if tool == "get_tree":
        if "get_tree" in available:
            return "get_tree", {"owner": owner, "repo": repo}
        return "get_file_contents", {"owner": owner, "repo": repo, "path": "/"}
    if tool == "get_file_contents":
        return "get_file_contents", {
            "owner": owner,
            "repo": repo,
            "path": arguments.get("path", ""),
        }
    if tool == "list_commits":
        mapped: dict[str, Any] = {"owner": owner, "repo": repo, "perPage": 15}
        clean_path = str(arguments.get("path") or "").strip().lstrip("/").replace("\\", "/")
        if clean_path and ".." not in clean_path.split("/"):
            mapped["path"] = clean_path
        return "list_commits", mapped
    if tool == "list_issues":
        return "list_issues", {"owner": owner, "repo": repo, "state": "OPEN", "perPage": 30}
    if tool == "get_issue":
        number = int(arguments["number"])
        if "issue_read" in available:
            return "issue_read", {
                "method": "get",
                "owner": owner,
                "repo": repo,
                "issue_number": number,
            }
        return "get_issue", {"owner": owner, "repo": repo, "issue_number": number}
    return tool, arguments


def call_tool(
    server: str,
    tool: str,
    arguments: dict,
    root: Path,
    timeout: int = 30,
    github_token: str | None = None,
) -> dict:
    settings = get_settings()
    use_deepwiki = server == "deepwiki"
    use_official_github = server == "github" and (
        settings.using_official_github_mcp
        or (settings.github_mcp_mode == "auto" and bool(github_token))
    )
    if use_official_github and tool not in OFFICIAL_GITHUB_ALLOWED_TOOLS:
        raise ToolError(f"Tool '{tool}' is not in the read-only GitHub MCP allowlist")
    if use_deepwiki and tool not in DEEPWIKI_ALLOWED_TOOLS:
        raise ToolError(f"Tool '{tool}' is not in the read-only DeepWiki MCP allowlist")
    sanitized_args = _validate_deepwiki_args(tool, arguments) if use_deepwiki else arguments

    async def _invoke(token: str | None) -> dict:
        transport = _build_transport(server, root, github_token=token)
        async with Client(transport) as client:
            call_name, call_args = tool, sanitized_args
            if use_official_github:
                tools = await client.list_tools()
                available = {t.name for t in tools}
                call_name, call_args = _map_official_github_call(tool, arguments, available)
                if call_name not in OFFICIAL_GITHUB_ALLOWED_TOOLS:
                    raise ToolError(f"Mapped tool '{call_name}' is not allowed")
            elif use_deepwiki:
                tools = await client.list_tools()
                available = {t.name for t in tools}
                if tool in ("ask_wiki_question", "ask_question") and tool not in available:
                    alt = "ask_question" if tool == "ask_wiki_question" else "ask_wiki_question"
                    if alt in available:
                        call_name = alt
                if call_name not in DEEPWIKI_ALLOWED_TOOLS:
                    raise ToolError(f"Mapped tool '{call_name}' is not allowed")
            result = await client.call_tool(
                call_name, call_args, timeout=timeout, raise_on_error=False
            )
            if getattr(result, "is_error", False):
                text = "".join(
                    getattr(block, "text", "") for block in (getattr(result, "content", None) or [])
                )
                raise ToolError(f"{server}.{tool} failed: {text[:300]}")
            payload = _extract_payload(result)
            return _normalize_official_github(tool, payload) if use_official_github else payload

    try:
        return asyncio.run(asyncio.wait_for(_invoke(github_token), timeout))
    except ToolError:
        raise
    except Exception as exc:
        # OAuth tokens scoped only to `read:user user:email` cannot access the official remote
        # GitHub MCP server; fall back cleanly to the configured read-only GITHUB_TOKEN if present.
        fallback_token = settings.github_token or os.environ.get("GITHUB_TOKEN")
        if (
            use_official_github
            and github_token
            and fallback_token
            and github_token != fallback_token
        ):
            log.info(
                "retrying %s.%s with configured GITHUB_TOKEN after user token error",
                server,
                tool,
            )
            try:
                return asyncio.run(asyncio.wait_for(_invoke(fallback_token), timeout))
            except ToolError:
                raise
            except Exception as fallback_exc:
                log.warning("MCP %s.%s fallback failed: %s", server, tool, fallback_exc)
        log.warning("MCP %s.%s failed: %s", server, tool, exc)
        raise ToolError(f"{server}.{tool} could not be completed") from exc


def list_server_tools(server: str, root: Path, timeout: int = 20) -> list[str]:
    """List tool names exposed by a server via FastMCP Client."""
    use_official_github = server == "github" and get_settings().using_official_github_mcp
    use_deepwiki = server == "deepwiki"
    transport = _build_transport(server, root)

    async def run() -> list[str]:
        async with Client(transport) as client:
            tools = await client.list_tools()
            names = sorted(t.name for t in tools)
            if use_official_github:
                return [n for n in names if n in OFFICIAL_GITHUB_ALLOWED_TOOLS]
            if use_deepwiki:
                return [n for n in names if n in DEEPWIKI_ALLOWED_TOOLS]
            return names

    try:
        return asyncio.run(asyncio.wait_for(run(), timeout))
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(f"Could not list tools for {server}") from exc
