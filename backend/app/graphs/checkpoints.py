import sqlite3
from functools import lru_cache

from app.core.config import get_settings


@lru_cache
def get_checkpointer():
    """Postgres in normal use, a local SQLite file when the app database is SQLite."""
    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        from langgraph.checkpoint.sqlite import SqliteSaver

        settings.artifact_root.mkdir(parents=True, exist_ok=True)
        saver = SqliteSaver(
            sqlite3.connect(settings.artifact_root / "checkpoints.db", check_same_thread=False)
        )
    else:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            settings.database_url.replace("+psycopg", ""),
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            max_size=5,
            open=True,
        )
        saver = PostgresSaver(pool)
    saver.setup()
    return saver
