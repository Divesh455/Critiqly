"""Hybrid retrieval: keyword and vector rankings merged with reciprocal rank fusion.

On PostgreSQL, both rankings run directly inside the database (pgvector + full-text search)
so the entire repository is never loaded into Python RAM.
"""

import math
import re
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Float, String, cast, func, literal, select
from sqlalchemy.orm import Session

from app.database.models import EMBEDDING_DIMENSION, CodeChunk, IndexedFile
from app.rag.embeddings import Embedder

STOPWORDS = {
    "the",
    "a",
    "an",
    "is",
    "are",
    "and",
    "or",
    "to",
    "of",
    "in",
    "it",
    "when",
    "with",
    "how",
    "what",
    "where",
    "why",
    "does",
    "do",
    "this",
    "that",
    "for",
    "on",
    "fails",
    "code",
}


def tokens(text: str) -> set[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9_]*", re.sub(r"([a-z])([A-Z])", r"\1 \2", text))
    return {w.lower() for w in words if len(w) > 1} - STOPWORDS


def _cosine(a: list[float], b: list[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm if norm else 0.0


def _too_much_overlap(chunk: CodeChunk, accepted: list[dict], path: str) -> bool:
    length = max(1, chunk.end_line - chunk.start_line + 1)
    for r in accepted:
        if r["path"] != path:
            continue
        inter = min(chunk.end_line, r["end_line"]) - max(chunk.start_line, r["start_line"]) + 1
        if inter > 0:
            shorter = min(length, max(1, r["end_line"] - r["start_line"] + 1))
            if inter / shorter > 0.5:
                return True
    return False


def retrieve(
    session: Session,
    repository_id: uuid.UUID,
    query: str,
    embedder: Embedder,
    limit: int,
    *,
    user_id: uuid.UUID | None = None,
) -> list[dict]:
    base = (
        select(CodeChunk, IndexedFile.relative_path)
        .join(IndexedFile, CodeChunk.indexed_file_id == IndexedFile.id)
        .where(IndexedFile.repository_id == repository_id)
    )
    if user_id is not None:
        base = base.where((CodeChunk.user_id == user_id) | (CodeChunk.user_id.is_(None)))
    vector = embedder.embed_query(query)
    is_pg = session.get_bind().dialect.name == "postgresql"

    if is_pg:
        as_text = literal("[" + ",".join(map(str, vector)) + "]", String)
        distance = CodeChunk.embedding.op("<=>", return_type=Float)(
            cast(as_text, Vector(EMBEDDING_DIMENSION))
        )
        sem_rows = session.execute(base.order_by(distance).limit(30)).all()

        # Run full-text search directly in PostgreSQL without loading every chunk
        doc = func.to_tsvector(
            "english",
            IndexedFile.relative_path
            + " "
            + func.coalesce(CodeChunk.symbol, "")
            + " "
            + CodeChunk.content,
        )
        tsq = func.plainto_tsquery("english", query)
        lex_rows = session.execute(
            base.where(doc.op("@@")(tsq))
            .order_by(func.ts_rank_cd(doc, tsq).desc())
            .limit(30)
        ).all()

        by_id = {chunk.id: (chunk, path) for chunk, path in sem_rows + lex_rows}
        if not by_id:
            return []
        semantic = [c.id for c, _ in sem_rows]
        lexical = [c.id for c, _ in lex_rows]
    else:
        rows = session.execute(base).all()
        if not rows:
            return []
        by_id = {chunk.id: (chunk, path) for chunk, path in rows}
        wanted = tokens(query)
        scored = []
        for chunk, path in rows:
            overlap = len(wanted & tokens(f"{path} {chunk.symbol or ''} {chunk.content}"))
            if overlap:
                scored.append((overlap, chunk.id))
        lexical = [cid for _, cid in sorted(scored, key=lambda s: (-s[0], str(s[1])))]
        semantic = [
            c.id for c, _ in sorted(rows, key=lambda r: -_cosine(r[0].embedding, vector))[:30]
        ]

    fused: dict[uuid.UUID, float] = {}
    for ranking in (lexical[:30], semantic):
        for rank, cid in enumerate(ranking):
            fused[cid] = fused.get(cid, 0.0) + 1 / (60 + rank)

    results: list[dict] = []
    for cid in sorted(fused, key=lambda c: (-fused[c], str(c))):
        chunk, path = by_id[cid]
        if not _too_much_overlap(chunk, results, path):
            results.append(
                {
                    "path": path,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "symbol": chunk.symbol,
                    "content": chunk.content,
                }
            )
        if len(results) == limit:
            break
    return results
