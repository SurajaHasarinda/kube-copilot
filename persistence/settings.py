from contextlib import contextmanager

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
                    CREATE TABLE IF NOT EXISTS settings (
                        key   TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                """)
                _db_ready = True
            yield cur


def get_setting(key: str, default: str | None = None) -> str | None:
    try:
        with _cursor() as cur:
            row = cur.execute("SELECT value FROM settings WHERE key = %s", (key,)).fetchone()
            return row["value"] if row else default
    except Exception as e:
        print(f"Error reading setting {key}: {e}")
        return default


def set_setting(key: str, value: str) -> None:
    with _cursor() as cur:
        cur.execute(
            "INSERT INTO settings (key, value) VALUES (%s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (key, value)
        )


def get_all_settings() -> dict:
    with _cursor() as cur:
        rows = cur.execute("SELECT key, value FROM settings").fetchall()
        return {row["key"]: row["value"] for row in rows}
