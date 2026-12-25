"""Syntax-aware chunks for Python, line windows for everything else."""

import ast
from dataclasses import dataclass

MAX_LINES = 80
OVERLAP = 10
MAX_CHARS = 6_000


@dataclass(frozen=True)
class Chunk:
    start_line: int
    end_line: int
    content: str
    symbol: str | None = None


def _windows(lines: list[str], start: int, end: int, symbol: str | None) -> list[Chunk]:
    chunks = []
    cursor = start
    while cursor <= end:
        stop = min(cursor + MAX_LINES - 1, end)
        content = "\n".join(lines[cursor - 1 : stop])[:MAX_CHARS]
        if content.strip():
            chunks.append(Chunk(cursor, stop, content, symbol))
        if stop == end:
            break
        cursor = stop - OVERLAP + 1
    return chunks


def chunk_text(text: str, language: str) -> list[Chunk]:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines:
        return []
    if language != "python":
        return _windows(lines, 1, len(lines), None)
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return _windows(lines, 1, len(lines), None)

    chunks: list[Chunk] = []
    previous = 0
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        first = min([node.lineno, *[d.lineno for d in node.decorator_list]])
        last = node.end_lineno or node.lineno
        if first - 1 > previous:
            chunks += _windows(lines, previous + 1, first - 1, None)
        chunks += _windows(lines, first, last, node.name)
        previous = last
    if previous < len(lines):
        chunks += _windows(lines, previous + 1, len(lines), None)
    return chunks
