from contextlib import contextmanager
from datetime import datetime, timezone

from psycopg.rows import dict_row
from config.database import get_pool

_db_ready = False


@contextmanager
def _cursor():
    global _db_ready
    with get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            if not _db_ready:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS incidents (
                        id          SERIAL PRIMARY KEY,
                        timestamp   TEXT NOT NULL,
                        namespace   TEXT NOT NULL,
                        query       TEXT NOT NULL,
                        diagnosis   TEXT NOT NULL
                    )
                """)
                _db_ready = True
            yield cur


def save_incident(namespace: str, query: str, diagnosis: str) -> None:
    """Save an incident record to the database."""
    with _cursor() as cur:
        cur.execute(
            "INSERT INTO incidents (timestamp, namespace, query, diagnosis) VALUES (%s, %s, %s, %s)",
            (
                datetime.now(timezone.utc).isoformat(),
                namespace,
                query,
                diagnosis,
            ),
        )


def get_recent_incidents(namespace: str | None = None, limit: int = 10) -> list[dict]:
    """
    Retrieve recent incidents, optionally filtered by namespace.

    Returns a list of dicts with keys: id, timestamp, namespace, query, diagnosis.
    """
    with _cursor() as cur:
        if namespace:
            cur.execute(
                "SELECT * FROM incidents WHERE namespace = %s ORDER BY id DESC LIMIT %s",
                (namespace, limit),
            )
        else:
            cur.execute(
                "SELECT * FROM incidents ORDER BY id DESC LIMIT %s",
                (limit,),
            )
        return [dict(row) for row in cur.fetchall()]


def get_incident_count_today(namespace: str) -> int:
    """Count incidents recorded today for a given namespace."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with _cursor() as cur:
        row = cur.execute(
            "SELECT COUNT(*) as cnt FROM incidents WHERE namespace = %s AND timestamp LIKE %s",
            (namespace, f"{today}%"),
        ).fetchone()
        return row["cnt"] if row else 0
