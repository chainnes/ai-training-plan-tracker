"""SQLite persistence for the training tracker."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.config import DATABASE_PATH

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    sport TEXT NOT NULL,
    goal TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    start_date TEXT NOT NULL,
    weeks INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    scheduled_date TEXT NOT NULL,
    week_number INTEGER NOT NULL,
    title TEXT NOT NULL,
    workout_type TEXT NOT NULL,
    intensity TEXT NOT NULL,
    duration_min INTEGER NOT NULL DEFAULT 0,
    distance_km REAL,
    elevation_m INTEGER,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'scheduled',
    original_title TEXT,
    original_intensity TEXT,
    original_duration_min INTEGER,
    original_distance_km REAL,
    adapted INTEGER NOT NULL DEFAULT 0,
    adaptation_reason TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workout_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_id INTEGER NOT NULL UNIQUE REFERENCES workouts(id) ON DELETE CASCADE,
    completed_at TEXT NOT NULL,
    actual_duration_min INTEGER,
    actual_distance_km REAL,
    actual_elevation_m INTEGER,
    rpe INTEGER,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS checkins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    checkin_date TEXT NOT NULL UNIQUE,
    sleep_hours REAL NOT NULL,
    sleep_quality INTEGER NOT NULL,
    soreness INTEGER NOT NULL,
    fatigue INTEGER NOT NULL,
    energy INTEGER NOT NULL,
    mood INTEGER NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    readiness_score INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS adaptations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_id INTEGER REFERENCES workouts(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    trigger TEXT NOT NULL,
    summary TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS coach_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS workouts_plan_id_idx ON workouts (plan_id);
CREATE INDEX IF NOT EXISTS workouts_scheduled_date_idx ON workouts (scheduled_date);
CREATE INDEX IF NOT EXISTS workouts_status_idx ON workouts (status);
CREATE INDEX IF NOT EXISTS workout_logs_workout_id_idx ON workout_logs (workout_id);
CREATE INDEX IF NOT EXISTS adaptations_workout_id_idx ON adaptations (workout_id);
CREATE INDEX IF NOT EXISTS checkins_checkin_date_idx ON checkins (checkin_date);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def dict_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or DATABASE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        init_db(conn)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def fetch_all(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    rows = conn.execute(sql, params).fetchall()
    return [dict_row(row) for row in rows]  # type: ignore[misc]


def fetch_one(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    return dict_row(conn.execute(sql, params).fetchone())


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = fetch_one(conn, "SELECT value FROM settings WHERE key = ?", (key,))
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
