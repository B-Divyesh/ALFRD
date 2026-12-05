"""SQLite persistence. One file at settings.db_path.

Modules that need extra tables call `register_schema(sql)` at import time;
`init_db()` runs every registered statement (all are CREATE ... IF NOT EXISTS).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from proven import config

_lock = threading.RLock()
_extra_schema: list[str] = []

BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS orgs (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, org_id TEXT NOT NULL, name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'client',          -- client | accountant
  client TEXT NOT NULL DEFAULT '',              -- pack client folder this user owns, e.g. carter
  phone TEXT DEFAULT '',                        -- E.164 for calls
  telegram_chat_id TEXT DEFAULT '',
  whatsapp TEXT DEFAULT '',                     -- E.164
  imessage TEXT DEFAULT '',                     -- E.164 or email
  preferred_channel TEXT DEFAULT 'telegram',    -- telegram | whatsapp | imessage
  call_threshold_p INTEGER,                     -- NULL -> settings.call_threshold_p
  subscribed_rules INTEGER NOT NULL DEFAULT 1,
  connect_code TEXT DEFAULT '',
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY, created REAL NOT NULL, user_id TEXT, kind TEXT, severity TEXT,
  title TEXT, body TEXT, client TEXT, exposure_p INTEGER, payload TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',          -- open | notified | confirmed | declined | done
  dedupe_key TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS outbox (
  id TEXT PRIMARY KEY, created REAL NOT NULL, channel TEXT, to_addr TEXT, body TEXT,
  payload TEXT, dry_run INTEGER, ok INTEGER, provider_id TEXT, error TEXT, event_id TEXT
);
CREATE TABLE IF NOT EXISTS inbox (
  id TEXT PRIMARY KEY, created REAL NOT NULL, channel TEXT, sender TEXT, text TEXT,
  user_id TEXT, payload TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, created REAL NOT NULL, user_id TEXT, event_id TEXT,
  kind TEXT, status TEXT NOT NULL DEFAULT 'pending',  -- pending | running | awaiting_confirmation | done | failed | declined
  request TEXT, result TEXT, payload TEXT, updated REAL
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, actor TEXT, action TEXT, detail TEXT
);
"""


def register_schema(sql: str) -> None:
    if sql not in _extra_schema:
        _extra_schema.append(sql)


def connect() -> sqlite3.Connection:
    s = config.settings
    s.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(s.db_path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    with _lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(BASE_SCHEMA)
        for sql in _extra_schema:
            conn.executescript(sql)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def now() -> float:
    return time.time()


def dumps(obj: Any) -> str:
    return json.dumps(obj, default=lambda o: o.value if hasattr(o, "value") else str(o), ensure_ascii=False)


def audit(actor: str, action: str, detail: Any = "") -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO audit (ts, actor, action, detail) VALUES (?,?,?,?)",
            (now(), actor, action, detail if isinstance(detail, str) else dumps(detail)),
        )


def rows(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with db() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def one(sql: str, params: tuple = ()) -> dict[str, Any] | None:
    r = rows(sql, params)
    return r[0] if r else None


def loads(s: str | None) -> Any:
    return json.loads(s) if s else {}
