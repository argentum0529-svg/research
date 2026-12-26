"""SQLite store for research chat tasks and messages."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

DEFAULT_TITLE = "New chat"
ChatKind = Literal["experiment", "general"]
DEFAULT_KIND: ChatKind = "experiment"
CHAT_KINDS = {"experiment", "general"}
TITLE_CHARS = 60

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'experiment',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_task ON messages(task_id, created_at);
CREATE TABLE IF NOT EXISTS experiments (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  run_id TEXT,
  folder TEXT NOT NULL,
  understanding TEXT NOT NULL DEFAULT '',
  error TEXT,
  executor_build_id TEXT,
  executor_job_id TEXT,
  executor_state TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_experiments_task ON experiments(task_id, created_at);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
    if "kind" not in columns:
        conn.execute("ALTER TABLE tasks ADD COLUMN kind TEXT NOT NULL DEFAULT 'experiment'")
    experiment_columns = {
        row[1] for row in conn.execute("PRAGMA table_info(experiments)").fetchall()
    }
    for name in ("executor_build_id", "executor_job_id", "executor_state"):
        if name not in experiment_columns:
            conn.execute(f"ALTER TABLE experiments ADD COLUMN {name} TEXT")
    conn.commit()


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def _clean_kind(kind: str | None) -> str:
    value = (kind or DEFAULT_KIND).strip().lower()
    if value not in CHAT_KINDS:
        raise ValueError("kind must be experiment or general")
    return value


def create_task(
    conn: sqlite3.Connection,
    title: str = DEFAULT_TITLE,
    kind: str = DEFAULT_KIND,
) -> dict[str, Any]:
    now = utc_now()
    task_id = str(uuid.uuid4())
    clean = title.strip() or DEFAULT_TITLE
    conn.execute(
        "INSERT INTO tasks (id, title, kind, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (task_id, clean, _clean_kind(kind), now, now),
    )
    conn.commit()
    task = get_task(conn, task_id)
    assert task is not None
    return task


def list_tasks(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, title, kind, created_at, updated_at FROM tasks ORDER BY updated_at DESC, created_at DESC"
    ).fetchall()
    return [_row(row) for row in rows]


def get_task(conn: sqlite3.Connection, task_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id, title, kind, created_at, updated_at FROM tasks WHERE id = ?",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    task = _row(row)
    messages = conn.execute(
        """
        SELECT id, task_id, role, content, created_at
        FROM messages
        WHERE task_id = ?
        ORDER BY created_at ASC, rowid ASC
        """,
        (task_id,),
    ).fetchall()
    task["messages"] = [_row(message) for message in messages]
    return task


def add_message(
    conn: sqlite3.Connection,
    task_id: str,
    content: str,
    role: str = "user",
) -> dict[str, Any] | None:
    task = conn.execute("SELECT id, title FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        return None
    now = utc_now()
    message_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO messages (id, task_id, role, content, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (message_id, task_id, role, content, now),
    )
    title = task["title"]
    if role == "user" and title == DEFAULT_TITLE:
        title = content[:TITLE_CHARS]
    conn.execute(
        "UPDATE tasks SET title = ?, updated_at = ? WHERE id = ?",
        (title, now, task_id),
    )
    conn.commit()
    row = conn.execute(
        """
        SELECT id, task_id, role, content, created_at
        FROM messages
        WHERE id = ?
        """,
        (message_id,),
    ).fetchone()
    assert row is not None
    return _row(row)


def add_user_message(conn: sqlite3.Connection, task_id: str, content: str) -> dict[str, Any] | None:
    return add_message(conn, task_id, content, "user")


def create_experiment(
    conn: sqlite3.Connection,
    task_id: str,
    folder: str,
    status: str = "packing",
) -> dict[str, Any]:
    now = utc_now()
    experiment_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO experiments (
          id, task_id, status, run_id, folder, understanding, error, created_at, updated_at
        ) VALUES (?, ?, ?, NULL, ?, '', NULL, ?, ?)
        """,
        (experiment_id, task_id, status, folder, now, now),
    )
    conn.commit()
    experiment = get_experiment(conn, experiment_id)
    assert experiment is not None
    return experiment


def list_experiments(conn: sqlite3.Connection, task_id: str | None = None) -> list[dict[str, Any]]:
    if task_id:
        rows = conn.execute(
            """
            SELECT id, task_id, status, run_id, folder, understanding, error,
                   executor_build_id, executor_job_id, executor_state, created_at, updated_at
            FROM experiments WHERE task_id = ?
            ORDER BY updated_at DESC, created_at DESC
            """,
            (task_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, task_id, status, run_id, folder, understanding, error,
                   executor_build_id, executor_job_id, executor_state, created_at, updated_at
            FROM experiments
            ORDER BY updated_at DESC, created_at DESC
            """
        ).fetchall()
    return [_row(row) for row in rows]


def get_experiment(conn: sqlite3.Connection, experiment_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT id, task_id, status, run_id, folder, understanding, error,
               executor_build_id, executor_job_id, executor_state, created_at, updated_at
        FROM experiments WHERE id = ?
        """,
        (experiment_id,),
    ).fetchone()
    return None if row is None else _row(row)


def latest_experiment_for_task(conn: sqlite3.Connection, task_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT id, task_id, status, run_id, folder, understanding, error,
               executor_build_id, executor_job_id, executor_state, created_at, updated_at
        FROM experiments WHERE task_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (task_id,),
    ).fetchone()
    return None if row is None else _row(row)


def update_experiment(
    conn: sqlite3.Connection,
    experiment_id: str,
    *,
    status: str | None = None,
    run_id: str | None = None,
    understanding: str | None = None,
    error: str | None = None,
    clear_error: bool = False,
    executor_build_id: str | None = None,
    executor_job_id: str | None = None,
    executor_state: str | None = None,
) -> dict[str, Any] | None:
    current = get_experiment(conn, experiment_id)
    if current is None:
        return None
    now = utc_now()
    conn.execute(
        """
        UPDATE experiments
        SET status = ?, run_id = ?, understanding = ?, error = ?,
            executor_build_id = ?, executor_job_id = ?, executor_state = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            status if status is not None else current["status"],
            run_id if run_id is not None else current["run_id"],
            understanding if understanding is not None else current["understanding"],
            None if clear_error else (error if error is not None else current["error"]),
            executor_build_id
            if executor_build_id is not None
            else current.get("executor_build_id"),
            executor_job_id if executor_job_id is not None else current.get("executor_job_id"),
            executor_state if executor_state is not None else current.get("executor_state"),
            now,
            experiment_id,
        ),
    )
    conn.commit()
    return get_experiment(conn, experiment_id)


def set_task_kind(conn: sqlite3.Connection, task_id: str, kind: str) -> dict[str, Any] | None:
    task = get_task(conn, task_id)
    if task is None:
        return None
    if task["messages"]:
        raise ValueError("chat kind is locked after the first message")
    experiment = conn.execute(
        "SELECT id FROM experiments WHERE task_id = ? LIMIT 1",
        (task_id,),
    ).fetchone()
    if experiment is not None:
        raise ValueError("chat kind is locked after an experiment starts")
    now = utc_now()
    conn.execute(
        "UPDATE tasks SET kind = ?, updated_at = ? WHERE id = ?",
        (_clean_kind(kind), now, task_id),
    )
    conn.commit()
    return get_task(conn, task_id)


def delete_task(conn: sqlite3.Connection, task_id: str) -> bool:
    cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    conn.commit()
    return cursor.rowcount > 0
