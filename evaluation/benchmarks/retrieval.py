"""Recall@k and MRR for retrieval. Needs Ollama running; uses a throwaway SQLite database.

Run from the project root:  python evaluation/benchmarks/retrieval.py
"""

import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/eval.db"

from app.database.models import Base, Repository, User, Workspace  # noqa: E402
from app.database.session import get_engine, session_factory  # noqa: E402
from app.rag.embeddings import get_embedder  # noqa: E402
from app.rag.indexer import index_repository  # noqa: E402
from app.rag.retriever import retrieve  # noqa: E402

K = 3


def main() -> None:
    data = json.loads((ROOT / "evaluation/datasets/demo.json").read_text(encoding="utf-8"))
    Base.metadata.create_all(get_engine())
    embedder = get_embedder()
    with session_factory()() as session:
        user = User(email="eval@local", password_hash="-")
        session.add(user)
        session.flush()
        space = Workspace(owner_id=user.id, name="eval")
        session.add(space)
        session.flush()
        repo = Repository(workspace_id=space.id, name="eval", relative_path=".")
        session.add(repo)
        session.flush()
        index_repository(session, repo, ROOT / data["repository"], embedder)

        hits, reciprocal, rows = 0, 0.0, []
        for case in data["cases"]:
            paths = [r["path"] for r in retrieve(session, repo.id, case["query"], embedder, K)]
            rank = paths.index(case["expected"]) + 1 if case["expected"] in paths else None
            hits += rank is not None
            reciprocal += 1 / rank if rank else 0
            rows.append({**case, "rank": rank})
    total = len(data["cases"])
    report = {
        "date": datetime.now(UTC).isoformat(),
        "dataset_version": data["dataset_version"],
        "embedding_model": embedder.name,
        f"recall@{K}": hits / total,
        "mrr": reciprocal / total,
        "cases": rows,
    }
    out = ROOT / "evaluation/reports" / f"retrieval-{datetime.now(UTC):%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
