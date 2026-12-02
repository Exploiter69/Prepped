"""Local learner preferences: TTS playback speed, theme, text size, replay rules, and Memory target date."""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from prepped.database import connect_database

ThemeChoice = Literal["light", "dark", "system"]
TextSizeChoice = Literal["normal", "large"]
L1LanguageChoice = Literal["hi", "ta", "te", "bn", "mr", "kn", "en"]

PREFERENCES_TABLE = """
CREATE TABLE IF NOT EXISTS learner_preferences (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    tts_speed REAL NOT NULL DEFAULT 1.0 CHECK (tts_speed BETWEEN 0.7 AND 1.5),
    theme TEXT NOT NULL DEFAULT 'light' CHECK (theme IN ('light', 'dark', 'system')),
    text_size TEXT NOT NULL DEFAULT 'normal' CHECK (text_size IN ('normal', 'large')),
    ephemeral_audio_replay INTEGER NOT NULL DEFAULT 1 CHECK (ephemeral_audio_replay IN (0, 1)),
    placement_target_date TEXT,
    daily_review_cap INTEGER NOT NULL DEFAULT 30 CHECK (daily_review_cap BETWEEN 5 AND 200),
    easy_days TEXT NOT NULL DEFAULT '',
    enable_fuzz INTEGER NOT NULL DEFAULT 1 CHECK (enable_fuzz IN (0, 1)),
    l1_language TEXT NOT NULL DEFAULT 'hi' CHECK (l1_language IN ('hi', 'ta', 'te', 'bn', 'mr', 'kn', 'en')),
    updated_at TEXT NOT NULL
);
"""

DEFAULT_PREFERENCES: dict[str, Any] = {
    "tts_speed": 1.0,
    "theme": "light",
    "text_size": "normal",
    "ephemeral_audio_replay": True,
    "placement_target_date": None,
    "daily_review_cap": 30,
    "easy_days": [],
    "enable_fuzz": True,
    "l1_language": "hi",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize_preferences_database(db_path: Path) -> None:
    with connect_database(Path(db_path)) as conn:
        conn.executescript(PREFERENCES_TABLE)
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(learner_preferences)")}
        if "placement_target_date" not in cols:
            conn.execute("ALTER TABLE learner_preferences ADD COLUMN placement_target_date TEXT")
        if "daily_review_cap" not in cols:
            conn.execute("ALTER TABLE learner_preferences ADD COLUMN daily_review_cap INTEGER NOT NULL DEFAULT 30")
        if "easy_days" not in cols:
            conn.execute("ALTER TABLE learner_preferences ADD COLUMN easy_days TEXT NOT NULL DEFAULT ''")
        if "enable_fuzz" not in cols:
            conn.execute("ALTER TABLE learner_preferences ADD COLUMN enable_fuzz INTEGER NOT NULL DEFAULT 1")
        if "l1_language" not in cols:
            conn.execute("ALTER TABLE learner_preferences ADD COLUMN l1_language TEXT NOT NULL DEFAULT 'hi'")


class PreferencesUpdate(BaseModel):
    tts_speed: float = Field(default=1.0, ge=0.7, le=1.5)
    theme: ThemeChoice = "light"
    text_size: TextSizeChoice = "normal"
    ephemeral_audio_replay: bool = True
    placement_target_date: str | None = Field(default=None, max_length=20)
    daily_review_cap: int = Field(default=30, ge=5, le=200)
    easy_days: list[str] = Field(default_factory=list, max_length=7)
    enable_fuzz: bool = True
    l1_language: L1LanguageChoice = "hi"

    @field_validator("easy_days")
    @classmethod
    def validate_easy_days(cls, value: list[str]) -> list[str]:
        valid = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        cleaned: list[str] = []
        for item in value:
            d = str(item).strip().lower()[:3]
            if d in valid and d not in cleaned:
                cleaned.append(d)
        return cleaned

    @field_validator("placement_target_date")
    @classmethod
    def validate_target_date(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        date.fromisoformat(cleaned)
        return cleaned


def load_preferences(db_path: Path) -> dict[str, Any]:
    with connect_database(Path(db_path)) as conn:
        row = conn.execute("SELECT * FROM learner_preferences WHERE id = 1").fetchone()
    if row is None:
        return {**DEFAULT_PREFERENCES, "updated_at": None}
    row_keys = row.keys()
    return {
        "tts_speed": round(float(row["tts_speed"]), 2),
        "theme": row["theme"],
        "text_size": row["text_size"],
        "ephemeral_audio_replay": bool(row["ephemeral_audio_replay"]),
        "placement_target_date": row["placement_target_date"] if "placement_target_date" in row_keys else None,
        "daily_review_cap": int(row["daily_review_cap"]) if "daily_review_cap" in row_keys and row["daily_review_cap"] is not None else 30,
        "easy_days": [d for d in str(row["easy_days"] if "easy_days" in row_keys and row["easy_days"] else "").split(",") if d],
        "enable_fuzz": bool(row["enable_fuzz"]) if "enable_fuzz" in row_keys and row["enable_fuzz"] is not None else True,
        "l1_language": str(row["l1_language"]) if "l1_language" in row_keys and row["l1_language"] else "hi",
        "updated_at": row["updated_at"],
    }


def create_preferences_router(db_path: Path) -> APIRouter:
    router = APIRouter()

    @router.get("/api/preferences")
    def get_preferences() -> dict[str, Any]:
        return {"preferences": load_preferences(Path(db_path))}

    @router.put("/api/preferences")
    def save_preferences(payload: PreferencesUpdate) -> dict[str, Any]:
        now = _now()
        speed = round(float(payload.tts_speed), 2)
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """
                INSERT INTO learner_preferences
                    (id, tts_speed, theme, text_size, ephemeral_audio_replay,
                     placement_target_date, daily_review_cap, easy_days, enable_fuzz, l1_language, updated_at)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    tts_speed = excluded.tts_speed,
                    theme = excluded.theme,
                    text_size = excluded.text_size,
                    ephemeral_audio_replay = excluded.ephemeral_audio_replay,
                    placement_target_date = excluded.placement_target_date,
                    daily_review_cap = excluded.daily_review_cap,
                    easy_days = excluded.easy_days,
                    enable_fuzz = excluded.enable_fuzz,
                    l1_language = excluded.l1_language,
                    updated_at = excluded.updated_at
                """,
                (
                    speed,
                    payload.theme,
                    payload.text_size,
                    int(payload.ephemeral_audio_replay),
                    payload.placement_target_date,
                    int(payload.daily_review_cap),
                    ",".join(payload.easy_days),
                    int(payload.enable_fuzz),
                    payload.l1_language,
                    now,
                ),
            )
        return {"preferences": load_preferences(Path(db_path))}

    return router
