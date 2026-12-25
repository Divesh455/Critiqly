"""Read-only documentation search."""

from mcp.server import MCPServer

from mcp_servers.common import safe_path, visible_files

mcp = MCPServer("critiqly-documentation")


@mcp.tool()
def search_docs(query: str) -> dict:
    """Find documentation lines that match, with source references."""
    words = [w for w in query.lower().split() if len(w) > 2]
    hits: list[tuple[int, dict]] = []
    for relative in visible_files():
        if not relative.lower().endswith((".md", ".txt", ".rst")):
            continue
        target = safe_path(relative)
        if not target.is_file() or target.stat().st_size > 500_000:
            continue
        text = target.read_text(encoding="utf-8", errors="ignore")
        for number, line in enumerate(text.splitlines(), 1):
            score = sum(w in line.lower() for w in words)
            if score:
                hits.append((score, {"source": f"{relative}:{number}", "text": line[:300]}))
    hits.sort(key=lambda h: -h[0])
    return {"results": [h for _, h in hits[:20]]}


if __name__ == "__main__":
    mcp.run()
