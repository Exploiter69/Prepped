"""SQLite persistence for local Prepped practice sessions."""
from __future__ import annotations

import os
import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


def _prepare_database_file(db_path: Path) -> Path:
    """Create a private SQLite file and reject symlink/non-regular targets."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.is_symlink() or path.is_symlink():
        raise OSError("SQLite database paths must not traverse a symlink.")
    if path.parent.name == "data":
        os.chmod(path.parent, 0o700)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode):
            raise OSError("SQLite database target must be a regular file.")
        os.chmod(path, 0o600)
    else:
        os.close(descriptor)
    return path


@contextmanager
def connect_database(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a private, configured connection and always commit/rollback/close."""
    path = _prepare_database_file(Path(db_path))
    connection = sqlite3.connect(path, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA trusted_schema = OFF")
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(db_path: Path) -> None:
    """Create tables and add compatible columns to databases from the starter."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with connect_database(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                scenario_id TEXT NOT NULL,
                scenario_version TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('in_progress', 'completed', 'cancelled')),
                created_at TEXT NOT NULL,
                completed_at TEXT,
                scenario_json TEXT NOT NULL DEFAULT '{}',
                rubric_json TEXT NOT NULL DEFAULT '[]',
                attempt_group_id TEXT,
                attempt_number INTEGER NOT NULL DEFAULT 1 CHECK (attempt_number >= 1)
            );

            CREATE TABLE IF NOT EXISTS answers (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                question_id TEXT NOT NULL,
                answer_text TEXT NOT NULL,
                position INTEGER NOT NULL CHECK (position >= 0),
                created_at TEXT NOT NULL,
                UNIQUE (session_id, position),
                UNIQUE (session_id, question_id)
            );

            CREATE TABLE IF NOT EXISTS learner_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                display_name TEXT,
                study_year INTEGER CHECK (study_year IS NULL OR study_year BETWEEN 1 AND 6),
                branch TEXT,
                primary_goal TEXT NOT NULL,
                confidence_level TEXT NOT NULL,
                target_role TEXT,
                improvement_areas_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS learning_attempts (
                id TEXT PRIMARY KEY,
                lesson_id TEXT NOT NULL,
                lesson_version TEXT NOT NULL,
                track_id TEXT NOT NULL,
                lesson_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL CHECK (status IN ('in_progress', 'completed')),
                responses_json TEXT NOT NULL DEFAULT '[]',
                feedback_json TEXT,
                started_at TEXT NOT NULL,
                completed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS learning_events (
                id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL CHECK (event_type IN ('lesson_started', 'response_submitted', 'lesson_completed')),
                attempt_id TEXT NOT NULL REFERENCES learning_attempts(id) ON DELETE CASCADE,
                lesson_id TEXT NOT NULL,
                skill_ids_json TEXT NOT NULL DEFAULT '[]',
                occurred_at TEXT NOT NULL,
                detail_json TEXT NOT NULL DEFAULT '{}'
            );
            """
        )

        session_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(sessions)")
        }
        migrations = {
            "scenario_json": "TEXT NOT NULL DEFAULT '{}'",
            "rubric_json": "TEXT NOT NULL DEFAULT '[]'",
            "attempt_group_id": "TEXT",
            "attempt_number": "INTEGER NOT NULL DEFAULT 1",
        }
        for name, definition in migrations.items():
            if name not in session_columns:
                connection.execute(f"ALTER TABLE sessions ADD COLUMN {name} {definition}")

        connection.execute(
            "UPDATE sessions SET attempt_group_id = id WHERE attempt_group_id IS NULL OR attempt_group_id = ''"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_answers_session_position ON answers(session_id, position)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_created_at ON sessions(created_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_attempt_group ON sessions(attempt_group_id, attempt_number)"
        )
        learning_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(learning_attempts)")
        }
        if "lesson_json" not in learning_columns:
            connection.execute("ALTER TABLE learning_attempts ADD COLUMN lesson_json TEXT NOT NULL DEFAULT '{}'")

        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_learning_attempts_lesson_status ON learning_attempts(lesson_id, status)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_learning_attempts_started_at ON learning_attempts(started_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_learning_events_attempt_time ON learning_events(attempt_id, occurred_at)"
        )

        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS learning_memory (
                id TEXT PRIMARY KEY,
                item_type TEXT NOT NULL CHECK (item_type IN ('word', 'phrase', 'correction', 'concept', 'example')),
                front TEXT NOT NULL CHECK (length(front) BETWEEN 1 AND 240),
                back TEXT NOT NULL CHECK (length(back) BETWEEN 1 AND 2000),
                normalised_front TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'manual',
                source_id TEXT,
                source_title TEXT,
                source_excerpt TEXT,
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                due_at TEXT NOT NULL,
                interval_days INTEGER NOT NULL DEFAULT 0 CHECK (interval_days >= 0),
                repetitions INTEGER NOT NULL DEFAULT 0 CHECK (repetitions >= 0),
                lapses INTEGER NOT NULL DEFAULT 0 CHECK (lapses >= 0),
                last_reviewed_at TEXT,
                dismissed_at TEXT,
                last_rating TEXT CHECK (last_rating IS NULL OR last_rating IN ('again', 'hard', 'good', 'easy')),
                fsrs_stability REAL NOT NULL DEFAULT 0.0,
                fsrs_difficulty REAL NOT NULL DEFAULT 5.0,
                fsrs_state TEXT NOT NULL DEFAULT 'new' CHECK (fsrs_state IN ('new', 'learning', 'review', 'relearning')),
                fsrs_desired_retention REAL NOT NULL DEFAULT 0.9
            );
            CREATE INDEX IF NOT EXISTS idx_learning_memory_due ON learning_memory(status, due_at);
            CREATE INDEX IF NOT EXISTS idx_learning_memory_normalised ON learning_memory(item_type, normalised_front);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_learning_memory_unique_front ON learning_memory(item_type, normalised_front);
            CREATE INDEX IF NOT EXISTS idx_learning_memory_updated ON learning_memory(updated_at DESC);
            CREATE TABLE IF NOT EXISTS learning_memory_reviews (
                id TEXT PRIMARY KEY,
                item_id TEXT NOT NULL REFERENCES learning_memory(id) ON DELETE CASCADE,
                rating TEXT NOT NULL CHECK (rating IN ('again', 'hard', 'good', 'easy')),
                reviewed_at TEXT NOT NULL,
                previous_due_at TEXT NOT NULL,
                next_due_at TEXT NOT NULL,
                interval_days INTEGER NOT NULL CHECK (interval_days >= 1)
            );
            CREATE INDEX IF NOT EXISTS idx_learning_memory_reviews_item_time
                ON learning_memory_reviews(item_id, reviewed_at DESC);
            """
        )
        memory_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(learning_memory)")
        }
        memory_migrations = {
            "dismissed_at": "TEXT",
            "fsrs_stability": "REAL NOT NULL DEFAULT 0.0",
            "fsrs_difficulty": "REAL NOT NULL DEFAULT 5.0",
            "fsrs_state": "TEXT NOT NULL DEFAULT 'new'",
            "fsrs_desired_retention": "REAL NOT NULL DEFAULT 0.9",
        }
        for name, definition in memory_migrations.items():
            if name not in memory_columns:
                connection.execute(f"ALTER TABLE learning_memory ADD COLUMN {name} {definition}")

        answer_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(answers)")
        }
        answer_migrations = {
            "speaking_duration_seconds": "REAL",
            "pause_count": "INTEGER",
            "silence_seconds": "REAL",
        }
        for name, definition in answer_migrations.items():
            if name not in answer_columns:
                connection.execute(f"ALTER TABLE answers ADD COLUMN {name} {definition}")


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Convert a SQLite row to a plain dictionary."""
    return dict(row) if row is not None else None
