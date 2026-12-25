"""Read-only workspace tools."""

from mcp.server import MCPServer

from mcp_servers.common import safe_path, visible_files

mcp = MCPServer("critiqly-filesystem")
MAX_CHARS = 20_000


@mcp.tool()
def list_files() -> dict:
    """List readable files in the workspace."""
    return {"files": visible_files()}


@mcp.tool()
def read_file(path: str) -> dict:
    """Read one approved text file (bounded)."""
    target = safe_path(path)
    if not target.is_file() or target.stat().st_size > 500_000:
        raise ValueError("Not a readable file")
    text = target.read_text(encoding="utf-8")
    return {"path": path, "content": text[:MAX_CHARS], "truncated": len(text) > MAX_CHARS}


@mcp.tool()
def search(query: str) -> dict:
    """Case-insensitive text search, at most 50 matches."""
    needle = query.lower().strip()
    matches: list[dict] = []
    if not needle:
        return {"matches": matches}
    for relative in visible_files():
        target = safe_path(relative)
        if target.stat().st_size > 500_000:
            continue
        try:
            lines = target.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(lines, 1):
            if needle in line.lower():
                matches.append({"path": relative, "line": number, "text": line[:200]})
                if len(matches) == 50:
                    return {"matches": matches}
    return {"matches": matches}


if __name__ == "__main__":
    mcp.run()
