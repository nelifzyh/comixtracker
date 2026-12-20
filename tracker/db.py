"""SQLite persistence for comics and per-user subscriptions.

SQLite is free and needs no external service. For a hosted deployment, point
COMIC_DB_PATH at a persistent volume (or replace this small module with a
Postgres/Supabase adapter later).
"""
import json
import sqlite3
from pathlib import Path


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS comics (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL UNIQUE,
  current_json TEXT NOT NULL,
  watch_json TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS users (
  chat_id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS subscriptions (
  chat_id TEXT NOT NULL REFERENCES users(chat_id) ON DELETE CASCADE,
  comic_id INTEGER NOT NULL REFERENCES comics(id) ON DELETE CASCADE,
  PRIMARY KEY (chat_id, comic_id)
);
CREATE TABLE IF NOT EXISTS bot_sessions (
  chat_id TEXT PRIMARY KEY,
  state TEXT NOT NULL,
  data_json TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS comics (
  id BIGSERIAL PRIMARY KEY,
  title TEXT NOT NULL UNIQUE,
  current_json TEXT NOT NULL,
  watch_json TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS users (
  chat_id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS subscriptions (
  chat_id TEXT NOT NULL REFERENCES users(chat_id) ON DELETE CASCADE,
  comic_id BIGINT NOT NULL REFERENCES comics(id) ON DELETE CASCADE,
  PRIMARY KEY (chat_id, comic_id)
);
CREATE TABLE IF NOT EXISTS bot_sessions (
  chat_id TEXT PRIMARY KEY,
  state TEXT NOT NULL,
  data_json TEXT NOT NULL DEFAULT '{}',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def connect(path: str | Path):
    value = str(path)
    if value.startswith(("postgres://", "postgresql://")):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("DATABASE_URL memakai PostgreSQL; install psycopg[binary]") from exc
        conn = psycopg.connect(value, row_factory=dict_row)
        with conn.cursor() as cur:
            for statement in POSTGRES_SCHEMA.split(";"):
                if statement.strip():
                    cur.execute(statement)
        conn.commit()
        return conn
    conn = sqlite3.connect(value)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SQLITE_SCHEMA)
    return conn


def _sql(conn, sqlite_sql: str, postgres_sql: str) -> str:
    return postgres_sql if conn.__class__.__module__.startswith("psycopg") else sqlite_sql


def import_config(conn: sqlite3.Connection, config: dict) -> int:
    """Upsert YAML comics. Existing subscriptions remain intact."""
    count = 0
    for comic in config.get("comics") or []:
        conn.execute(_sql(conn,
            """INSERT INTO comics(title, current_json, watch_json) VALUES (?, ?, ?)
               ON CONFLICT(title) DO UPDATE SET current_json=excluded.current_json,
               watch_json=excluded.watch_json, enabled=1""",
            """INSERT INTO comics(title, current_json, watch_json) VALUES (%s, %s, %s)
               ON CONFLICT(title) DO UPDATE SET current_json=excluded.current_json,
               watch_json=excluded.watch_json, enabled=1"""),
            (comic["title"], json.dumps(comic.get("current") or {}), json.dumps(comic.get("watch") or [])),
        )
        count += 1
    conn.commit()
    return count


def config(conn: sqlite3.Connection) -> dict:
    comics = []
    for row in conn.execute("SELECT * FROM comics WHERE enabled=1 ORDER BY title"):
        comics.append({"title": row["title"], "current": json.loads(row["current_json"]), "watch": json.loads(row["watch_json"])})
    return {"comics": comics}


def list_comics(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT id, title, current_json, watch_json FROM comics WHERE enabled=1 ORDER BY title")]


def add_comic(conn: sqlite3.Connection, title: str, current: dict, watch: list[dict]) -> int:
    cur = conn.execute(_sql(conn,
        "INSERT INTO comics(title, current_json, watch_json) VALUES (?, ?, ?)",
        "INSERT INTO comics(title, current_json, watch_json) VALUES (%s, %s, %s) RETURNING id"),
        (title.strip(), json.dumps(current), json.dumps(watch)))
    conn.commit()
    if hasattr(cur, "lastrowid"):
        return int(cur.lastrowid)
    return int(cur.fetchone()["id"])


def subscribe(conn: sqlite3.Connection, chat_id: str, comic_id: int, display_name: str = "") -> None:
    ensure_user(conn, chat_id, display_name)
    conn.execute(_sql(conn,
        "INSERT OR IGNORE INTO subscriptions(chat_id, comic_id) VALUES (?, ?)",
        "INSERT INTO subscriptions(chat_id, comic_id) VALUES (%s, %s) ON CONFLICT DO NOTHING"), (str(chat_id), comic_id))
    conn.commit()


def ensure_user(conn, chat_id: str, display_name: str = "") -> None:
    conn.execute(_sql(conn,
        "INSERT INTO users(chat_id, display_name) VALUES (?, ?) ON CONFLICT(chat_id) DO UPDATE SET display_name=excluded.display_name",
        "INSERT INTO users(chat_id, display_name) VALUES (%s, %s) ON CONFLICT(chat_id) DO UPDATE SET display_name=excluded.display_name"), (str(chat_id), display_name))
    conn.commit()


def subscribers(conn: sqlite3.Connection, title: str) -> list[str]:
    rows = conn.execute(_sql(conn,
        "SELECT s.chat_id FROM subscriptions s JOIN comics c ON c.id=s.comic_id WHERE c.title=?",
        "SELECT s.chat_id FROM subscriptions s JOIN comics c ON c.id=s.comic_id WHERE c.title=%s"), (title,))
    return [r["chat_id"] for r in rows]


def get_session(conn, chat_id: str) -> dict | None:
    row = conn.execute(_sql(conn,
        "SELECT state, data_json FROM bot_sessions WHERE chat_id=?",
        "SELECT state, data_json FROM bot_sessions WHERE chat_id=%s"), (str(chat_id),)).fetchone()
    if not row:
        return None
    return {"state": row["state"], "data": json.loads(row["data_json"])}


def set_session(conn, chat_id: str, state: str, data: dict) -> None:
    conn.execute(_sql(conn,
        """INSERT INTO bot_sessions(chat_id, state, data_json) VALUES (?, ?, ?)
           ON CONFLICT(chat_id) DO UPDATE SET state=excluded.state,
           data_json=excluded.data_json, updated_at=CURRENT_TIMESTAMP""",
        """INSERT INTO bot_sessions(chat_id, state, data_json) VALUES (%s, %s, %s)
           ON CONFLICT(chat_id) DO UPDATE SET state=excluded.state,
           data_json=excluded.data_json, updated_at=CURRENT_TIMESTAMP"""),
        (str(chat_id), state, json.dumps(data, ensure_ascii=False)))
    conn.commit()


def clear_session(conn, chat_id: str) -> None:
    conn.execute(_sql(conn, "DELETE FROM bot_sessions WHERE chat_id=?", "DELETE FROM bot_sessions WHERE chat_id=%s"), (str(chat_id),))
    conn.commit()
