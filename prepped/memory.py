"""Learner-controlled local memory with FSRS-6 DSR spaced repetition, Placement Date Cap, and starter decks."""
from __future__ import annotations

import hashlib
import math
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from prepped.database import connect_database

ItemType = Literal["word", "phrase", "correction", "concept", "example"]
Rating = Literal["again", "hard", "good", "easy"]
Status = Literal["active", "suspended"]
MAX_INTERVAL_DAYS = 3650

# 21 pretrained default weights from FSRS-6 (open-spaced-repetition / py-fsrs defaults, MIT)
FSRS6_DEFAULT_WEIGHTS: tuple[float, ...] = (
    0.212, 1.2931, 2.3065, 8.2956,
    6.4133, 0.8334, 3.0194, 0.001,
    1.8722, 0.1666, 0.796, 1.4835,
    0.0614, 0.2629, 1.6483, 0.6014,
    1.8729, 0.5425, 0.0912, 0.0658,
    0.1542,
)

RATING_TO_GRADE: dict[Rating, int] = {"again": 1, "hard": 2, "good": 3, "easy": 4}

STARTER_DECKS: tuple[dict[str, Any], ...] = (
    {
        "id": "engineering-action-verbs",
        "title": "Engineering Action Verbs",
        "description": "High-clarity verbs that separate personal ownership from vague team phrasing.",
        "cards": [
            ("phrase", "I architected and implemented…", "Use when describing a module you personally designed and coded from scratch."),
            ("phrase", "I diagnosed the root cause by…", "Frames debugging as systematic hypothesis testing rather than guessing."),
            ("phrase", "I verified the fix with automated regression tests.", "Anchors claims in repeatable engineering evidence instead of 'it worked'."),
            ("phrase", "I refactored the bottleneck to cut latency.", "Shows disciplined engineering iteration with a clear performance purpose."),
        ],
    },
    {
        "id": "polite-clarification",
        "title": "Polite Clarification & Recovery",
        "description": "Calm interview phrases for buying thinking time, clarifying scope, and recovering honestly.",
        "cards": [
            ("phrase", "Could you clarify whether we are optimising for latency or memory?", "Shows structured engineering thinking before jumping into a solution."),
            ("phrase", "Let me take five seconds to structure my answer.", "Normalises a calm pause instead of filling silence with 'um' or 'basically'."),
            ("phrase", "I haven't used that tool in production yet, so let me reason from fundamentals.", "Honest boundary + problem-solving posture; avoids bluffing."),
            ("phrase", "To make sure I understood your constraint correctly…", "Confirms interviewer requirements before committing to a design."),
        ],
    },
    {
        "id": "indian-english-contrasts",
        "title": "Indian-English Phrasing Contrasts",
        "description": "Standard international workplace alternatives for frequent L1-transfer patterns.",
        "cards": [
            ("correction", "I have two months of internship experience (not 'I am having')", "Use simple present 'have' for possession, skills, and experience."),
            ("correction", "I am [Name] / My name is [Name] (not 'Myself [Name]')", "Open formal introductions with a subject pronoun rather than a reflexive pronoun."),
            ("correction", "I graduated from… (not 'passed out from')", "In international English, 'passed out' means fainted; use 'graduated from'."),
            ("correction", "Let's discuss the trade-off (not 'discuss about')", "'Discuss' is transitive and takes the object directly without 'about'."),
        ],
    },
    {
        "id": "star-signposts",
        "title": "STAR & Trade-Off Signposts",
        "description": "Spoken transitions that help panels follow Problem -> Ownership -> Trade-off -> Result.",
        "cards": [
            ("phrase", "The core constraint we faced was…", "Opens the Situation/Task beat with a concrete technical problem."),
            ("phrase", "We considered X, but I chose Y because…", "Signals engineering trade-off reasoning clearly to interviewers."),
            ("phrase", "My specific ownership in this project was…", "Transitions cleanly from team context ('we') to individual proof ('I')."),
            ("phrase", "As a result, we verified that…", "Closes the STAR arc with honest, measurable verification."),
        ],
    },
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime | None = None) -> str:
    return (value or _now()).isoformat(timespec="seconds")


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _normalise(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def fsrs6_retrievability(elapsed_days: float, stability: float, w: tuple[float, ...] = FSRS6_DEFAULT_WEIGHTS) -> float:
    """Compute FSRS-6 power-law recall probability R(t, S)."""
    if stability <= 0.0:
        return 0.0
    t = max(0.0, elapsed_days)
    decay = w[20]
    factor = (0.9 ** (-1.0 / decay)) - 1.0
    return round((1.0 + factor * (t / stability)) ** (-decay), 4)


def fsrs6_interval_from_stability(
    stability: float,
    desired_retention: float = 0.9,
    w: tuple[float, ...] = FSRS6_DEFAULT_WEIGHTS,
) -> int:
    """Compute FSRS-6 next interval I(r, S) in whole days."""
    decay = w[20]
    factor = (0.9 ** (-1.0 / decay)) - 1.0
    r = min(0.97, max(0.70, desired_retention))
    raw = (stability / factor) * ((r ** (-1.0 / decay)) - 1.0)
    return min(MAX_INTERVAL_DAYS, max(1, round(raw)))


def fsrs6_schedule(
    *,
    stability: float,
    difficulty: float,
    state: str,
    repetitions: int,
    elapsed_days: float,
    rating: Rating,
    desired_retention: float = 0.9,
    target_date_cap_days: int | None = None,
    easy_days: list[str] | tuple[str, ...] | None = None,
    ref_date: date | None = None,
    fuzz_seed: str | None = None,
    w: tuple[float, ...] = FSRS6_DEFAULT_WEIGHTS,
) -> dict[str, Any]:
    """Pure-Python FSRS-6 DSR step with mean-reversion, partial lapse retention, and optional target-date cap."""
    grade = RATING_TO_GRADE[rating]

    def _clamp_d(val: float) -> float:
        return round(min(10.0, max(1.0, val)), 4)

    def _init_d(g: int) -> float:
        return _clamp_d(w[4] - math.exp(w[5] * (g - 1)) + 1.0)

    if state == "new" or stability <= 0.0:
        new_s = max(0.1, w[grade - 1])
        new_d = _init_d(grade)
        new_state = "relearning" if rating == "again" else "review"
        new_reps = 0 if rating == "again" else repetitions + 1
    else:
        r = fsrs6_retrievability(elapsed_days, stability, w)
        d0_easy = _init_d(4)
        # Mean-reversion prevents SM-2 ease hell
        delta_d = -w[6] * (grade - 3)
        next_d_raw = difficulty + delta_d * ((10.0 - difficulty) / 9.0)
        new_d = _clamp_d(w[7] * d0_easy + (1.0 - w[7]) * next_d_raw)

        if rating == "again":
            # Post-lapse partial stability preservation
            s_fail = (
                w[11]
                * (new_d ** (-w[12]))
                * (((stability + 1.0) ** w[13]) - 1.0)
                * math.exp(w[14] * (1.0 - r))
            )
            new_s = max(0.2, min(stability, s_fail))
            new_state = "relearning"
            new_reps = 0
        elif elapsed_days < 1.0:
            # FSRS-6 same-day short-term stability update: S' = S * exp(w17 * (G - 3 + w18)) * S^(-w19)
            short_mult = math.exp(w[17] * (grade - 3 + w[18])) * (max(0.1, stability) ** (-w[19]))
            if grade >= 3:
                short_mult = max(1.0, short_mult)
            if rating == "easy":
                short_mult = max(short_mult, w[16])
            new_s = max(0.2, stability * short_mult)
            new_state = "review"
            new_reps = repetitions + 1
        else:
            hard_penalty = w[15] if rating == "hard" else 1.0
            easy_bonus = w[16] if rating == "easy" else 1.0
            s_inc = (
                math.exp(w[8])
                * (11.0 - new_d)
                * (stability ** (-w[9]))
                * (math.exp(w[10] * (1.0 - r)) - 1.0)
                * hard_penalty
                * easy_bonus
            )
            new_s = max(0.2, stability * (1.0 + s_inc))
            new_state = "review"
            new_reps = repetitions + 1

    interval = 1 if rating == "again" else fsrs6_interval_from_stability(new_s, desired_retention, w)
    if rating == "easy" and state == "new":
        interval = max(3, interval)
    if fuzz_seed and interval >= 4:
        # Deterministic ±5% interval fuzzing prevents backlog spikes while staying reproducible
        delta = max(1, round(interval * 0.05))
        h = int(hashlib.sha256(fuzz_seed.encode("utf-8")).hexdigest()[:8], 16)
        offset = (h % (2 * delta + 1)) - delta
        interval = max(2, interval + offset)
    if easy_days and ref_date is not None and interval >= 3:
        day_names = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
        easy_set = {d.strip().lower()[:3] for d in easy_days if d}
        if easy_set and len(easy_set) < 7:
            due_day = ref_date + timedelta(days=interval)
            if day_names[due_day.weekday()] in easy_set:
                for shift in (1, -1, 2, -2):
                    cand = interval + shift
                    if cand >= 2 and day_names[(ref_date + timedelta(days=cand)).weekday()] not in easy_set:
                        interval = cand
                        break
    if target_date_cap_days is not None and target_date_cap_days >= 1:
        cap = max(1, target_date_cap_days // 2) if target_date_cap_days > 2 else 1
        interval = min(interval, cap)

    return {
        "stability": round(new_s, 4),
        "difficulty": new_d,
        "state": new_state,
        "repetitions": new_reps,
        "interval_days": int(min(MAX_INTERVAL_DAYS, max(1, interval))),
    }


def _target_date_cap_days(conn: sqlite3.Connection, now: datetime) -> int | None:
    try:
        row = conn.execute("SELECT placement_target_date FROM learner_preferences WHERE id = 1").fetchone()
    except sqlite3.OperationalError:
        return None
    if not row or not row["placement_target_date"]:
        return None
    try:
        target = date.fromisoformat(str(row["placement_target_date"]))
    except ValueError:
        return None
    remaining = (target - now.date()).days
    return remaining if remaining >= 1 else None


def _daily_review_cap(conn: sqlite3.Connection) -> int:
    try:
        row = conn.execute("SELECT daily_review_cap FROM learner_preferences WHERE id = 1").fetchone()
        if row and row["daily_review_cap"] is not None:
            return int(row["daily_review_cap"])
    except sqlite3.OperationalError:
        pass
    return 30


def _memory_schedule_prefs(conn: sqlite3.Connection) -> tuple[list[str], bool]:
    try:
        row = conn.execute("SELECT easy_days, enable_fuzz FROM learner_preferences WHERE id = 1").fetchone()
        if row:
            easy = [d for d in str(row["easy_days"] or "").split(",") if d]
            fuzz = bool(row["enable_fuzz"]) if row["enable_fuzz"] is not None else True
            return easy, fuzz
    except sqlite3.OperationalError:
        pass
    return [], True


def _preview_intervals(row_dict: dict[str, Any], now: datetime, target_cap: int | None) -> dict[str, int]:
    last_dt = _parse_iso(row_dict.get("last_reviewed_at"))
    elapsed = max(0.0, (now - last_dt).total_seconds() / 86400.0) if last_dt else 0.0
    stability = float(row_dict.get("fsrs_stability") or 0.0)
    difficulty = float(row_dict.get("fsrs_difficulty") or 5.0)
    state = str(row_dict.get("fsrs_state") or "new")
    reps = int(row_dict.get("repetitions") or 0)
    retention = float(row_dict.get("fsrs_desired_retention") or 0.9)
    return {
        rating: fsrs6_schedule(
            stability=stability,
            difficulty=difficulty,
            state=state,
            repetitions=reps,
            elapsed_days=elapsed,
            rating=rating,  # type: ignore[arg-type]
            desired_retention=retention,
            target_date_cap_days=target_cap,
        )["interval_days"]
        for rating in ("again", "hard", "good", "easy")
    }


class CreateMemoryItem(BaseModel):
    item_type: ItemType
    front: str = Field(min_length=1, max_length=240)
    back: str = Field(min_length=1, max_length=2000)
    source_type: str = Field(default="manual", max_length=40)
    source_id: str | None = Field(default=None, max_length=120)
    source_title: str | None = Field(default=None, max_length=200)
    source_excerpt: str | None = Field(default=None, max_length=6000)

    @field_validator("front", "back", "source_type")
    @classmethod
    def trim_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value

    @field_validator("source_id", "source_title", "source_excerpt")
    @classmethod
    def trim_optional(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class UpdateMemoryItem(BaseModel):
    item_type: ItemType | None = None
    front: str | None = Field(default=None, min_length=1, max_length=240)
    back: str | None = Field(default=None, min_length=1, max_length=2000)

    @field_validator("front", "back")
    @classmethod
    def trim_update(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value


class ReviewSubmission(BaseModel):
    rating: Rating


def _item(row: sqlite3.Row, *, now: datetime | None = None, target_cap: int | None = None) -> dict[str, Any]:
    d = dict(row)
    ref_now = now or _now()
    last_dt = _parse_iso(d.get("last_reviewed_at"))
    elapsed = max(0.0, (ref_now - last_dt).total_seconds() / 86400.0) if last_dt else 0.0
    stability = float(d.get("fsrs_stability") or 0.0)
    d["retrievability"] = fsrs6_retrievability(elapsed, stability) if stability > 0.0 else None
    d["interval_previews"] = _preview_intervals(d, ref_now, target_cap)
    return d


def _next_interval(repetitions: int, interval_days: int, rating: Rating) -> tuple[int, int]:
    """Legacy deterministic helper preserved for backwards compatibility."""
    if rating == "again":
        return 0, 1
    if rating == "hard":
        return repetitions + 1, min(MAX_INTERVAL_DAYS, max(1, round(max(interval_days, 1) * 1.2)))
    if rating == "easy":
        if repetitions == 0:
            return 1, 3
        return repetitions + 1, min(MAX_INTERVAL_DAYS, max(2, int(max(interval_days, 1) * 2.5 + 0.5)))
    if repetitions == 0:
        return 1, 1
    if repetitions == 1:
        return 2, 3
    return repetitions + 1, min(MAX_INTERVAL_DAYS, max(1, interval_days * 2))


def create_memory_router(db_path: Path) -> APIRouter:
    router = APIRouter(prefix="/api/memory", tags=["learning memory"])

    @router.get("/starter-decks")
    def list_starter_decks() -> dict[str, Any]:
        return {
            "decks": [
                {
                    "id": deck["id"],
                    "title": deck["title"],
                    "description": deck["description"],
                    "card_count": len(deck["cards"]),
                }
                for deck in STARTER_DECKS
            ]
        }

    @router.post("/starter-decks/{deck_id}/install", status_code=201)
    def install_starter_deck(deck_id: str) -> dict[str, Any]:
        deck = next((d for d in STARTER_DECKS if d["id"] == deck_id), None)
        if deck is None:
            raise HTTPException(status_code=404, detail="Starter deck not found.")
        now_dt = _now()
        now_iso = _stamp(now_dt)
        added = 0
        skipped = 0
        with connect_database(Path(db_path)) as conn:
            for item_type, front, back in deck["cards"]:
                norm = _normalise(front)
                exists = conn.execute(
                    "SELECT 1 FROM learning_memory WHERE item_type = ? AND normalised_front = ? LIMIT 1",
                    (item_type, norm),
                ).fetchone()
                if exists:
                    skipped += 1
                    continue
                conn.execute(
                    """INSERT INTO learning_memory
                       (id, item_type, front, back, normalised_front, source_type, source_id,
                        source_title, source_excerpt, status, created_at, updated_at, due_at,
                        interval_days, repetitions, lapses, last_reviewed_at, last_rating,
                        fsrs_stability, fsrs_difficulty, fsrs_state, fsrs_desired_retention)
                       VALUES (?, ?, ?, ?, ?, 'starter_deck', ?, ?, NULL, 'active', ?, ?, ?, 0, 0, 0, NULL, NULL, 0.0, 5.0, 'new', 0.9)""",
                    (str(uuid4()), item_type, front, back, norm, deck["id"], deck["title"], now_iso, now_iso, now_iso),
                )
                added += 1
        return {
            "deck_id": deck["id"],
            "title": deck["title"],
            "added": added,
            "skipped_duplicates": skipped,
        }

    @router.get("/items")
    def list_items(status: Literal["active", "suspended", "all"] = Query(default="active")) -> dict[str, Any]:
        now = _now()
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now)
            if status == "all":
                rows = conn.execute("SELECT * FROM learning_memory ORDER BY updated_at DESC").fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM learning_memory WHERE status = ? AND dismissed_at IS NULL ORDER BY due_at, updated_at DESC",
                    (status,),
                ).fetchall()
        return {"items": [_item(row, now=now, target_cap=target_cap) for row in rows], "count": len(rows)}

    @router.post("/items", status_code=201)
    def create_item(payload: CreateMemoryItem) -> dict[str, Any]:
        now_dt = _now()
        now = _stamp(now_dt)
        item_id = str(uuid4())
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now_dt)
            duplicate = conn.execute(
                """SELECT id FROM learning_memory
                   WHERE item_type = ? AND normalised_front = ? AND status != 'deleted'
                   LIMIT 1""",
                (payload.item_type, _normalise(payload.front)),
            ).fetchone()
            if duplicate:
                raise HTTPException(status_code=409, detail={
                    "message": "A matching memory item already exists. Edit or reopen the existing item instead.",
                    "existing_id": duplicate["id"],
                })
            conn.execute(
                """INSERT INTO learning_memory
                   (id, item_type, front, back, normalised_front, source_type, source_id,
                    source_title, source_excerpt, status, created_at, updated_at, due_at,
                    interval_days, repetitions, lapses, last_reviewed_at, last_rating,
                    fsrs_stability, fsrs_difficulty, fsrs_state, fsrs_desired_retention)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, 0, 0, 0, NULL, NULL, 0.0, 5.0, 'new', 0.9)""",
                (item_id, payload.item_type, payload.front, payload.back, _normalise(payload.front),
                 payload.source_type, payload.source_id, payload.source_title, payload.source_excerpt,
                 now, now, now),
            )
            row = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
        return {"item": _item(row, now=now_dt, target_cap=target_cap)}

    @router.get("/items/{item_id}/reviews")
    def review_history(item_id: str) -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            exists = conn.execute("SELECT 1 FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
            if exists is None:
                raise HTTPException(status_code=404, detail="Memory item not found.")
            rows = conn.execute(
                """SELECT rating, reviewed_at, previous_due_at, next_due_at, interval_days
                   FROM learning_memory_reviews WHERE item_id = ? ORDER BY reviewed_at DESC, rowid DESC""",
                (item_id,),
            ).fetchall()
        return {"item_id": item_id, "reviews": [dict(row) for row in rows], "count": len(rows)}

    @router.get("/items/{item_id}")
    def get_item(item_id: str) -> dict[str, Any]:
        now = _now()
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now)
            row = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Memory item not found.")
        return {"item": _item(row, now=now, target_cap=target_cap)}

    @router.put("/items/{item_id}")
    def update_item(item_id: str, payload: UpdateMemoryItem) -> dict[str, Any]:
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=422, detail="Provide at least one field to update.")
        if any(value is None for value in changes.values()):
            raise HTTPException(status_code=422, detail="Updated fields cannot be null.")
        now_dt = _now()
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now_dt)
            row = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Memory item not found.")
            front = changes.get("front", row["front"])
            item_type = changes.get("item_type", row["item_type"])
            duplicate = conn.execute(
                """SELECT id FROM learning_memory WHERE item_type = ? AND normalised_front = ?
                   AND id != ? AND status != 'deleted' LIMIT 1""",
                (item_type, _normalise(front), item_id),
            ).fetchone()
            if duplicate:
                raise HTTPException(status_code=409, detail={
                    "message": "Another memory item already uses this term or phrase.",
                    "existing_id": duplicate["id"],
                })
            assignments = ["updated_at = ?", "normalised_front = ?"]
            values: list[Any] = [_stamp(now_dt), _normalise(front)]
            for field in ("item_type", "front", "back"):
                if field in changes:
                    assignments.append(f"{field} = ?")
                    values.append(changes[field])
            values.append(item_id)
            conn.execute(f"UPDATE learning_memory SET {', '.join(assignments)} WHERE id = ?", values)
            updated = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
        return {"item": _item(updated, now=now_dt, target_cap=target_cap)}

    @router.patch("/items/{item_id}/status")
    def set_status(item_id: str, status: Status) -> dict[str, Any]:
        now = _now()
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now)
            cursor = conn.execute("UPDATE learning_memory SET status = ?, updated_at = ? WHERE id = ?",
                                  (status, _stamp(now), item_id))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Memory item not found.")
            row = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
        return {"item": _item(row, now=now, target_cap=target_cap)}

    @router.post("/items/{item_id}/dismiss")
    def dismiss_item(item_id: str) -> dict[str, Any]:
        now = _now()
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now)
            cursor = conn.execute(
                "UPDATE learning_memory SET dismissed_at = ?, updated_at = ? WHERE id = ?",
                (_stamp(now), _stamp(now), item_id),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Memory item not found.")
            row = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
        return {"item": _item(row, now=now, target_cap=target_cap), "note": "Dismissed from active learning memory. You can restore it from the library."}

    @router.post("/items/{item_id}/restore")
    def restore_item(item_id: str) -> dict[str, Any]:
        now = _now()
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now)
            cursor = conn.execute(
                "UPDATE learning_memory SET dismissed_at = NULL, updated_at = ? WHERE id = ?",
                (_stamp(now), item_id),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Memory item not found.")
            row = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
        return {"item": _item(row, now=now, target_cap=target_cap), "note": "Restored to the library. Its previous review schedule is preserved."}

    @router.delete("/items/{item_id}", status_code=204)
    def delete_item(item_id: str) -> None:
        with connect_database(Path(db_path)) as conn:
            cursor = conn.execute("DELETE FROM learning_memory WHERE id = ?", (item_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Memory item not found.")

    @router.get("/review/queue")
    def review_queue(limit: int = Query(default=50, ge=1, le=100)) -> dict[str, Any]:
        now_dt = _now()
        now = _stamp(now_dt)
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now_dt)
            daily_cap = _daily_review_cap(conn)
            effective_limit = min(limit, daily_cap)
            rows = conn.execute(
                """SELECT * FROM learning_memory WHERE status = 'active' AND dismissed_at IS NULL AND due_at <= ?
                   ORDER BY due_at ASC, created_at ASC LIMIT ?""",
                (now, effective_limit),
            ).fetchall()
        estimated_minutes = max(1, round(len(rows) * 0.4)) if rows else 0
        return {
            "items": [_item(row, now=now_dt, target_cap=target_cap) for row in rows],
            "count": len(rows),
            "estimated_minutes": estimated_minutes,
            "daily_review_cap": daily_cap,
            "placement_target_cap_days": target_cap,
            "scheduler": "FSRS-6 (default weights)",
            "as_of": now,
            "note": "Scheduled with FSRS-6 (power-law forgetting curve) using the local UTC clock. Ratings update only this card's next review date.",
        }

    @router.post("/items/{item_id}/review")
    def review_item(item_id: str, payload: ReviewSubmission) -> dict[str, Any]:
        now = _now()
        with connect_database(Path(db_path)) as conn:
            target_cap = _target_date_cap_days(conn, now)
            row = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Memory item not found.")
            if row["status"] != "active":
                raise HTTPException(status_code=409, detail="Resume this suspended item before reviewing it.")
            if row["dismissed_at"] is not None:
                raise HTTPException(status_code=409, detail="Restore this dismissed item before reviewing it.")
            row_dict = dict(row)
            last_dt = _parse_iso(row_dict.get("last_reviewed_at"))
            elapsed = max(0.0, (now - last_dt).total_seconds() / 86400.0) if last_dt else 0.0
            easy_days, enable_fuzz = _memory_schedule_prefs(conn)
            scheduled = fsrs6_schedule(
                stability=float(row_dict.get("fsrs_stability") or 0.0),
                difficulty=float(row_dict.get("fsrs_difficulty") or 5.0),
                state=str(row_dict.get("fsrs_state") or "new"),
                repetitions=int(row_dict.get("repetitions") or 0),
                elapsed_days=elapsed,
                rating=payload.rating,
                desired_retention=float(row_dict.get("fsrs_desired_retention") or 0.9),
                target_date_cap_days=target_cap,
                easy_days=easy_days,
                ref_date=now.date(),
                fuzz_seed=f"{item_id}:{row_dict.get('repetitions', 0)}:{payload.rating}" if enable_fuzz else None,
            )
            interval = scheduled["interval_days"]
            repetitions = scheduled["repetitions"]
            due = now + timedelta(days=interval)
            reviewed_at, due_at = _stamp(now), _stamp(due)
            conn.execute(
                """INSERT INTO learning_memory_reviews
                   (id, item_id, rating, reviewed_at, previous_due_at, next_due_at, interval_days)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid4()), item_id, payload.rating, reviewed_at, row["due_at"], due_at, interval),
            )
            conn.execute(
                """UPDATE learning_memory SET due_at = ?, interval_days = ?, repetitions = ?,
                   lapses = lapses + ?, last_reviewed_at = ?, last_rating = ?, updated_at = ?,
                   fsrs_stability = ?, fsrs_difficulty = ?, fsrs_state = ?
                   WHERE id = ?""",
                (
                    due_at,
                    interval,
                    repetitions,
                    1 if payload.rating == "again" else 0,
                    reviewed_at,
                    payload.rating,
                    reviewed_at,
                    scheduled["stability"],
                    scheduled["difficulty"],
                    scheduled["state"],
                    item_id,
                ),
            )
            updated = conn.execute("SELECT * FROM learning_memory WHERE id = ?", (item_id,)).fetchone()
            history = conn.execute(
                "SELECT rating, reviewed_at, previous_due_at, next_due_at, interval_days FROM learning_memory_reviews WHERE item_id = ? ORDER BY reviewed_at DESC, rowid DESC LIMIT 20",
                (item_id,),
            ).fetchall()
        return {
            "item": _item(updated, now=now, target_cap=target_cap),
            "review": dict(history[0]),
            "history": [dict(entry) for entry in history],
            "scheduler": "FSRS-6",
            "schedule_note": f"Next review in {interval} day(s) ({payload.rating} · FSRS-6 stability {scheduled['stability']:.1f}d).",
        }

    @router.get("/stats")
    def stats() -> dict[str, Any]:
        now = _stamp()
        with connect_database(Path(db_path)) as conn:
            totals = conn.execute(
                """SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = 'active' AND dismissed_at IS NULL THEN 1 ELSE 0 END) AS active,
                   SUM(CASE WHEN status = 'suspended' AND dismissed_at IS NULL THEN 1 ELSE 0 END) AS suspended,
                   SUM(CASE WHEN dismissed_at IS NOT NULL THEN 1 ELSE 0 END) AS dismissed,
                   SUM(CASE WHEN status = 'active' AND dismissed_at IS NULL AND due_at <= ? THEN 1 ELSE 0 END) AS due
                   FROM learning_memory""", (now,)
            ).fetchone()
            reviews = conn.execute("SELECT COUNT(*) AS n FROM learning_memory_reviews").fetchone()["n"]
        return {"total": totals["total"] or 0, "active": totals["active"] or 0,
                "suspended": totals["suspended"] or 0, "dismissed": totals["dismissed"] or 0,
                "due": totals["due"] or 0, "reviews_completed": reviews,
                "scheduler": "FSRS-6",
                "note": "Activity counts only; they do not represent proficiency or learning gain."}

    return router
