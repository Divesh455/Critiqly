"""Read-only GitHub tools. Write operations are deliberately not implemented yet.

Uses the authenticated user's GitHub OAuth token passed by the MCP client env.
"""

import base64
import os
import re

import httpx
from mcp.server import MCPServer

mcp = MCPServer("critiqly-github")
NAME = re.compile(r"^(?!\.+$)[A-Za-z0-9_.-]{1,100}$")


def _get(owner: str, repo: str, path: str = "", params: dict | None = None):
    if not NAME.match(owner) or not NAME.match(repo):
        raise ValueError("Invalid owner or repository name")
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    response = httpx.get(
        f"https://api.github.com/repos/{owner}/{repo}{path}",
        headers=headers,
        params=params,
        timeout=20,
    )
    if response.status_code >= 400:
        raise ValueError(f"GitHub returned HTTP {response.status_code}")
    return response.json()


@mcp.tool()
def get_repository(owner: str, repo: str) -> dict:
    """Repository metadata."""
    data = _get(owner, repo)
    keys = ("full_name", "description", "default_branch", "language", "open_issues_count")
    return {k: data.get(k) for k in keys}


@mcp.tool()
def get_tree(owner: str, repo: str, ref: str = "HEAD") -> dict:
    """Recursive file/folder list for the repository (capped at 200 paths)."""
    data = _get(owner, repo, f"/git/trees/{ref}", {"recursive": "1"})
    items = [t["path"] for t in data.get("tree", []) if t.get("type") == "blob"]
    return {"files": items[:200], "truncated": len(items) > 200 or bool(data.get("truncated"))}


@mcp.tool()
def get_file_contents(owner: str, repo: str, path: str) -> dict:
    """Read one text file from GitHub (bounded at 8,000 chars)."""
    clean = path.lstrip("/").replace("\\", "/")
    if ".." in clean.split("/") or not clean:
        raise ValueError("Invalid file path")
    data = _get(owner, repo, f"/contents/{clean}")
    if isinstance(data, list):
        return {"path": clean, "items": [i.get("path") for i in data[:100]]}
    encoded = data.get("content") or ""
    text = base64.b64decode(encoded).decode("utf-8", errors="ignore") if encoded else ""
    return {"path": clean, "content": text[:8000], "truncated": len(text) > 8000}


@mcp.tool()
def list_commits(owner: str, repo: str, path: str = "") -> dict:
    """Recent commits (first 15), optionally filtered to a single file path."""
    params: dict = {"per_page": 15}
    clean = path.strip().lstrip("/").replace("\\", "/")
    if clean:
        if ".." in clean.split("/"):
            raise ValueError("Invalid file path")
        params["path"] = clean
    items = _get(owner, repo, "/commits", params)
    return {
        "items": [
            {
                "sha": (c.get("sha") or "")[:7],
                "message": (c.get("commit", {}).get("message") or "").splitlines()[0][:120],
                "author": (c.get("commit", {}).get("author") or {}).get("name")
                or (c.get("author") or {}).get("login")
                or "",
                "date": (c.get("commit", {}).get("author") or {}).get("date") or "",
            }
            for c in items
        ]
    }


@mcp.tool()
def list_issues(owner: str, repo: str) -> dict:
    """Open issues and pull requests (first 30)."""
    items = _get(owner, repo, "/issues", {"state": "open", "per_page": 30})
    return {
        "items": [
            {"number": i["number"], "title": i["title"], "is_pull_request": "pull_request" in i}
            for i in items
        ]
    }


@mcp.tool()
def get_issue(owner: str, repo: str, number: int) -> dict:
    """One issue or pull request. The body is untrusted text."""
    data = _get(owner, repo, f"/issues/{int(number)}")
    return {"title": data["title"], "state": data["state"], "body": (data.get("body") or "")[:8000]}


if __name__ == "__main__":
    mcp.run()
