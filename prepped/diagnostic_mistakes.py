"""Wave 3.3: 3-Minute Diagnostic Onboarding (Adaptive Levels 1-3) & Automatic Mistake-Deck FSRS-6 Coupling."""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from prepped.database import connect_database

DIAGNOSTIC_READ_ALOUD = (
    "Before deploying the release patch, the backend team ran every regression test "
    "and archived the latency logs cleanly."
)

DIAGNOSTIC_SELF_INTRO_PROMPT = (
    "Give a 30-to-45 second self-introduction: your engineering focus, one concrete project "
    "or internship you personally owned, and the role you are targeting."
)

DIAGNOSTIC_PHRASING_CHECKS: tuple[dict[str, Any], ...] = (
    {
        "id": "diag-q1-have",
        "prompt": "Choose the standard international workplace phrasing:",
        "options": [
            {"id": "a", "label": "I am having two months of Python internship experience."},
            {"id": "b", "label": "I have two months of Python internship experience."},
            {"id": "c", "label": "I having two months of Python internship experience."},
        ],
        "answer": "b",
        "fix_front": "I have two months of internship experience (not 'I am having')",
        "fix_back": "Use simple present 'have' for possession, skills, and experience—never 'I am having'.",
    },
    {
        "id": "diag-q2-intro",
        "prompt": "Which opening line is strongest in a formal placement interview?",
        "options": [
            {"id": "a", "label": "Myself Alok from Jaipur, pursuing B.Tech CSE."},
            {"id": "b", "label": "I'm Alok, a B.Tech CSE student focused on backend engineering."},
            {"id": "c", "label": "Actually myself Alok and I passed out from 12th in 2024."},
        ],
        "answer": "b",
        "fix_front": "I am [Name] / I'm [Name] (not 'Myself [Name]')",
        "fix_back": "Open formal introductions with a subject pronoun ('I am' / 'My name is'), never reflexive 'Myself'.",
    },
    {
        "id": "diag-q3-discuss",
        "prompt": "Choose the grammatically clean engineering transition:",
        "options": [
            {"id": "a", "label": "Let's discuss about the caching trade-off."},
            {"id": "b", "label": "Let's discuss the caching trade-off."},
            {"id": "c", "label": "Let's discussed the caching trade-off."},
        ],
        "answer": "b",
        "fix_front": "Let's discuss the trade-off (not 'discuss about')",
        "fix_back": "'Discuss' is transitive and takes the object directly without 'about'.",
    },
    {
        "id": "diag-q4-didnt",
        "prompt": "Pick the accurate past-tense debugging sentence:",
        "options": [
            {"id": "a", "label": "We didn't tested the empty-input edge case before demo."},
            {"id": "b", "label": "We didn't test the empty-input edge case before demo."},
            {"id": "c", "label": "We not tested the empty-input edge case before demo."},
        ],
        "answer": "b",
        "fix_front": "We didn't test that edge case (not 'didn't tested')",
        "fix_back": "Always use the base verb ('test', 'check', 'handle') after 'did' or 'didn't'.",
    },
    {
        "id": "diag-q5-tradeoff",
        "prompt": "Which project architecture defense signals strong SDE-1 ownership?",
        "options": [
            {"id": "a", "label": "We used SQLite because it was easy and everyone knows SQL."},
            {"id": "b", "label": "I chose embedded SQLite over PostgreSQL because zero-setup offline portability mattered more than multi-writer scale."},
            {"id": "c", "label": "SQLite is the best database in the world for all projects."},
        ],
        "answer": "b",
        "fix_front": "Defend tech choices with: I chose X over Y because [constraint] (not 'it was easy')",
        "fix_back": "Name personal ownership ('I chose'), one rejected alternative ('over Y'), and the exact product constraint.",
    },
)

LEVEL_PROFILES: dict[int, dict[str, Any]] = {
    1: {
        "level": 1,
        "slug": "level_1_foundation",
        "label": "Level 1 · Foundation Fluency",
        "stage_filter": "foundation",
        "default_hide_beginner": False,
        "summary": "Build clean spoken sentences, eliminate L1 phrasing slips, and lock in steady Read Aloud pacing before heavy technical rounds.",
        "recommended_tracks": ["english-foundations", "campus-hiring-playbooks", "project-communication"],
        "recommended_decks": ["indian-english-contrasts", "engineering-action-verbs", "versant-speaking-drills"],
        "recommended_studio_tier": "easy",
    },
    2: {
        "level": 2,
        "slug": "level_2_placement_ready",
        "label": "Level 2 · Placement Ready",
        "stage_filter": "developing",
        "default_hide_beginner": True,
        "summary": "Skip basic sentence clutter and focus directly on Core CS Oral Vivas, DSA Think-Aloud, GD/JAM, Versant/SHL screens, and Medium studios.",
        "recommended_tracks": ["core-cs-oral-viva", "dsa-think-aloud", "placement-communication", "gd-jam-mastery", "campus-hiring-playbooks"],
        "recommended_decks": ["os-concurrency-viva", "dbms-sql-indexing-viva", "cn-web-wireflow-viva", "top-30-hr-stress", "project-defense-connectors"],
        "recommended_studio_tier": "medium",
    },
    3: {
        "level": 3,
        "slug": "level_3_bar_raiser",
        "label": "Level 3 · Product / Bar-Raiser",
        "stage_filter": "placement-ready",
        "default_hide_beginner": True,
        "summary": "Focus on Bar-Raiser system trade-offs, p99/scaling probes, DSA invariant precision, and crisp async engineering communication.",
        "recommended_tracks": ["core-cs-oral-viva", "dsa-think-aloud", "written-workplace-english", "placement-communication"],
        "recommended_decks": ["system-design-tradeoffs", "dsa-pattern-triggers", "high-signal-tech-vocab", "project-defense-connectors"],
        "recommended_studio_tier": "bar_raiser",
    },
}

FILLER_RE = re.compile(r"\b(um+|uh+|erm+|basically|actually|literally|like|you know)\b", re.I)
L1_SLIP_RE = re.compile(r"\b(myself\s+[a-z]+|passed\s+out\s+from|i\s+am\s+having|discuss\s+about|didn'?t\s+[a-z]+ed)\b", re.I)
OWNERSHIP_RE = re.compile(r"\b(i\s+built|i\s+designed|i\s+implemented|i\s+developed|i\s+created|i\s+tested|i\s+led|my\s+role|i\s+am\s+a|i'm\s+a)\b", re.I)
PROOF_RE = re.compile(r"\b(project|internship|api|sqlite|python|c\+\+|java|backend|frontend|linux|cloud|tested|built|system|app)\b", re.I)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalise(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())


def _lcs(a: list[str], b: list[str]) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for ta in a:
        curr = [0] * (len(b) + 1)
        for j, tb in enumerate(b, 1):
            curr[j] = prev[j - 1] + 1 if ta == tb else max(prev[j], curr[j - 1])
        prev = curr
    return prev[-1]


def initialize_diagnostic_database(db_path: Path) -> None:
    with connect_database(Path(db_path)) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS diagnostic_assessments (
            id TEXT PRIMARY KEY,
            read_aloud_text TEXT NOT NULL,
            read_aloud_seconds REAL NOT NULL,
            self_intro_text TEXT NOT NULL,
            self_intro_seconds REAL NOT NULL,
            phrasing_answers_json TEXT NOT NULL,
            placed_level INTEGER NOT NULL CHECK (placed_level IN (1, 2, 3)),
            level_slug TEXT NOT NULL,
            level_label TEXT NOT NULL,
            hide_beginner_clutter INTEGER NOT NULL DEFAULT 0,
            diagnostics_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_diagnostic_created
            ON diagnostic_assessments(created_at DESC);
        """)


def record_mistake_card(
    conn: sqlite3.Connection,
    *,
    item_type: Literal["word", "phrase", "correction", "concept", "example"],
    front: str,
    back: str,
    source_subtype: str,
    source_id: str,
    source_title: str,
    source_excerpt: str | None = None,
) -> bool:
    """Idempotently upsert a card into the learner's Personal Mistake Deck in learning_memory."""
    clean_front = front.strip()[:240]
    clean_back = back.strip()[:2000]
    if not clean_front or not clean_back:
        return False
    norm = _normalise(clean_front)
    now_iso = _now()
    existing = conn.execute(
        """SELECT id, source_type, dismissed_at FROM learning_memory
           WHERE normalised_front = ? AND status != 'deleted'
           LIMIT 1""",
        (norm,),
    ).fetchone()
    if existing:
        if existing["source_type"] == "mistake_deck" and existing["dismissed_at"] is None:
            conn.execute(
                "UPDATE learning_memory SET due_at = ?, updated_at = ? WHERE id = ?",
                (now_iso, now_iso, existing["id"]),
            )
        return False

    conn.execute(
        """INSERT INTO learning_memory
           (id, item_type, front, back, normalised_front, source_type, source_id,
            source_title, source_excerpt, status, created_at, updated_at, due_at,
            interval_days, repetitions, lapses, last_reviewed_at, last_rating,
            fsrs_stability, fsrs_difficulty, fsrs_state, fsrs_desired_retention)
           VALUES (?, ?, ?, ?, ?, 'mistake_deck', ?, ?, ?, 'active', ?, ?, ?, 0, 0, 0, NULL, NULL, 0.0, 5.0, 'new', 0.9)""",
        (
            str(uuid4()),
            item_type,
            clean_front,
            clean_back,
            norm,
            f"{source_subtype}:{source_id}"[:120],
            f"Mistake Deck · {source_title}"[:200],
            (source_excerpt or "").strip()[:6000] or None,
            now_iso,
            now_iso,
            now_iso,
        ),
    )
    return True


def sync_mistake_deck(conn: sqlite3.Connection) -> dict[str, Any]:
    """Scan local failed lesson exercises, low-signal mocks, voice screening drills, and autopsies to backfill Mistake Deck."""
    added = {"lessons": 0, "mocks": 0, "screening": 0, "autopsies": 0}

    try:
        rows = conn.execute("SELECT id, lesson_id, feedback_json FROM learning_attempts").fetchall()
        for r in rows:
            try:
                fb_items = json.loads(r["feedback_json"] or "[]")
            except json.JSONDecodeError:
                continue
            for item in fb_items:
                if item.get("status") != "review":
                    continue
                prompt = str(item.get("prompt") or "").strip()
                correct = item.get("correct_answer") or (
                    " -> ".join(item.get("suggested_order") or [])
                    if item.get("suggested_order")
                    else " | ".join(item.get("expected_blanks") or [])
                )
                expl = str(item.get("explanation") or "").strip()
                if not prompt or not correct:
                    continue
                if record_mistake_card(
                    conn,
                    item_type="correction",
                    front=f"[Lesson Fix] {prompt}",
                    back=f"Target answer: {correct}. {expl}".strip(),
                    source_subtype="lesson",
                    source_id=f"{r['lesson_id']}:{item.get('exercise_id', '')}",
                    source_title=str(r["lesson_id"]).replace("-", " ").title(),
                    source_excerpt=str(item.get("selected") or ""),
                ):
                    added["lessons"] += 1
    except sqlite3.OperationalError:
        pass

    try:
        m_rows = conn.execute("SELECT id, title, questions_json, responses_json FROM mock_interviews").fetchall()
        for r in m_rows:
            qs = {q["id"]: q for q in json.loads(r["questions_json"] or "[]") if isinstance(q, dict) and q.get("id")}
            for resp in json.loads(r["responses_json"] or "[]"):
                ans = str(resp.get("answer_text") or "").strip()
                wc = len(_tokens(ans))
                has_own = bool(OWNERSHIP_RE.search(ans))
                has_reason = bool(re.search(r"\b(because|trade[- ]?off|for example|verified|tested|result)\b", ans, re.I))
                if wc >= 25 and has_own and has_reason:
                    continue
                q = qs.get(resp.get("question_id"), {})
                q_prompt = str(q.get("prompt") or q.get("topic") or "Interview prompt").strip()
                tip = str(q.get("tip") or "Anchor with personal 'I' ownership, one concrete example, and a verified result.").strip()
                if record_mistake_card(
                    conn,
                    item_type="correction",
                    front=f"[Mock Fix] {q_prompt}",
                    back=f"Why flagged: {'brief response (' + str(wc) + ' words)' if wc < 25 else 'missing ownership/trade-off cue'}. Next rep: {tip}",
                    source_subtype="mock",
                    source_id=f"{r['id']}:{resp.get('question_id', '')}",
                    source_title=str(r["title"] or "Timed Mock"),
                    source_excerpt=ans,
                ):
                    added["mocks"] += 1
    except sqlite3.OperationalError:
        pass

    try:
        vs_rows = conn.execute("SELECT id, title, responses_json FROM voice_screening_sessions").fetchall()
        for r in vs_rows:
            for resp in json.loads(r["responses_json"] or "[]"):
                if resp.get("band") != "needs_drill":
                    continue
                drill = resp.get("saveable_drill") or {}
                front = str(drill.get("front") or f"[Voice Screen] {resp.get('prompt', '')}").strip()
                back = str(drill.get("back") or "; ".join(resp.get("fixes") or ["Practice steady pacing and structure."])).strip()
                if record_mistake_card(
                    conn,
                    item_type="phrase",
                    front=front,
                    back=back,
                    source_subtype="screening",
                    source_id=f"{r['id']}:{resp.get('item_id', '')}",
                    source_title=str(r["title"] or "Voice Screening"),
                    source_excerpt=str(resp.get("answer_text") or ""),
                ):
                    added["screening"] += 1
    except sqlite3.OperationalError:
        pass

    try:
        au_rows = conn.execute("SELECT id, company, round_name, memory_cards_json FROM interview_autopsies").fetchall()
        for r in au_rows:
            for card in json.loads(r["memory_cards_json"] or "[]"):
                front = str(card.get("front") or "").strip()
                back = str(card.get("back") or "").strip()
                if not front or not back:
                    continue
                card_type = str(card.get("item_type") or "concept")
                if card_type not in {"word", "phrase", "correction", "concept", "example"}:
                    card_type = "concept"
                if record_mistake_card(
                    conn,
                    item_type=card_type,  # type: ignore[arg-type]
                    front=front,
                    back=back,
                    source_subtype="autopsy",
                    source_id=str(r["id"]),
                    source_title=f"Autopsy · {r['company']} ({r['round_name']})",
                    source_excerpt=front,
                ):
                    added["autopsies"] += 1
    except sqlite3.OperationalError:
        pass

    return {"added_by_source": added, "total_added": sum(added.values())}


def evaluate_diagnostic(
    *,
    read_aloud_text: str,
    read_aloud_seconds: float,
    self_intro_text: str,
    self_intro_seconds: float,
    phrasing_answers: dict[str, str],
) -> dict[str, Any]:
    exp_tokens = _tokens(DIAGNOSTIC_READ_ALOUD)
    got_tokens = _tokens(read_aloud_text)
    ra_fidelity = round(_lcs(exp_tokens, got_tokens) / max(1, len(exp_tokens)), 3)
    ra_sec = max(1.0, float(read_aloud_seconds or 10.0))
    ra_wpm = round((len(got_tokens) / ra_sec) * 60.0, 1) if got_tokens else 0.0
    ra_fillers = len(FILLER_RE.findall(read_aloud_text))
    ra_strong = ra_fidelity >= 0.85 and 105 <= ra_wpm <= 175 and ra_fillers == 0

    intro_tokens = _tokens(self_intro_text)
    intro_wc = len(intro_tokens)
    intro_sec = max(1.0, float(self_intro_seconds or 30.0))
    intro_wpm = round((intro_wc / intro_sec) * 60.0, 1) if intro_wc else 0.0
    intro_fillers = len(FILLER_RE.findall(self_intro_text))
    intro_l1_slips = [m.group(0) for m in L1_SLIP_RE.finditer(self_intro_text)]
    has_ownership = bool(OWNERSHIP_RE.search(self_intro_text))
    has_proof = bool(PROOF_RE.search(self_intro_text))
    intro_strong = intro_wc >= 35 and has_ownership and has_proof and not intro_l1_slips and intro_fillers <= 1

    phrasing_results: list[dict[str, Any]] = []
    correct_count = 0
    missed_checks: list[dict[str, Any]] = []
    for q in DIAGNOSTIC_PHRASING_CHECKS:
        chosen = str(phrasing_answers.get(q["id"]) or "").strip()
        is_ok = chosen == q["answer"]
        if is_ok:
            correct_count += 1
        else:
            missed_checks.append(q)
        phrasing_results.append({
            "id": q["id"],
            "prompt": q["prompt"],
            "selected": chosen,
            "correct_option": q["answer"],
            "passed": is_ok,
            "fix_back": q["fix_back"],
        })

    if correct_count == 5 and ra_strong and intro_strong:
        placed_level = 3
    elif correct_count >= 3 and (ra_fidelity >= 0.70 or intro_wc >= 25) and len(intro_l1_slips) == 0:
        placed_level = 2
    else:
        placed_level = 1

    profile = LEVEL_PROFILES[placed_level]
    rationale: list[str] = [
        f"Phrasing checks: {correct_count}/5 standard workplace forms matched.",
        f"Read Aloud: {round(ra_fidelity * 100)}% word fidelity at {ra_wpm} WPM ({ra_fillers} fillers).",
        f"Self-Intro: {intro_wc} words, {'personal ownership detected' if has_ownership else 'add clear I-ownership'}, {len(intro_l1_slips)} L1 slip(s) flagged.",
    ]

    return {
        "placed_level": placed_level,
        "level_profile": profile,
        "read_aloud": {"word_fidelity": ra_fidelity, "wpm": ra_wpm, "filler_count": ra_fillers, "strong": ra_strong},
        "self_intro": {
            "word_count": intro_wc,
            "wpm": intro_wpm,
            "filler_count": intro_fillers,
            "has_ownership": has_ownership,
            "has_proof": has_proof,
            "l1_slips": intro_l1_slips,
            "strong": intro_strong,
        },
        "phrasing": {"correct_count": correct_count, "total": len(DIAGNOSTIC_PHRASING_CHECKS), "results": phrasing_results},
        "missed_checks": missed_checks,
        "rationale": rationale,
        "disclaimer": (
            "Guided onboarding placement based on your 3-minute speaking and phrasing check. "
            "It tailors your starting curriculum view—you can switch levels or browse all 150 lessons anytime."
        ),
    }


class DiagnosticSubmitPayload(BaseModel):
    read_aloud_text: str = Field(min_length=1, max_length=1500)
    read_aloud_seconds: float = Field(default=12.0, ge=1.0, le=120.0)
    self_intro_text: str = Field(min_length=1, max_length=3000)
    self_intro_seconds: float = Field(default=35.0, ge=1.0, le=180.0)
    phrasing_answers: dict[str, str] = Field(default_factory=dict)

    @field_validator("read_aloud_text", "self_intro_text")
    @classmethod
    def non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Provide your read-aloud and self-intro responses before submitting.")
        return cleaned


class UpdateLevelPayload(BaseModel):
    placed_level: Literal[1, 2, 3]
    hide_beginner_clutter: bool = False


def create_diagnostic_mistakes_router(db_path: Path) -> APIRouter:
    router = APIRouter(tags=["diagnostic & mistake deck"])

    @router.get("/api/diagnostic/blueprint")
    def get_diagnostic_blueprint() -> dict[str, Any]:
        latest = None
        with connect_database(Path(db_path)) as conn:
            row = conn.execute(
                "SELECT * FROM diagnostic_assessments ORDER BY created_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
            if row:
                diag_data = json.loads(row["diagnostics_json"])
                latest = {
                    "id": row["id"],
                    "placed_level": int(row["placed_level"]),
                    "level_slug": row["level_slug"],
                    "level_label": row["level_label"],
                    "hide_beginner_clutter": bool(row["hide_beginner_clutter"]),
                    "level_profile": LEVEL_PROFILES[int(row["placed_level"])],
                    "diagnostics": diag_data,
                    "created_at": row["created_at"],
                }
        public_checks = [
            {"id": q["id"], "prompt": q["prompt"], "options": q["options"]}
            for q in DIAGNOSTIC_PHRASING_CHECKS
        ]
        return {
            "estimated_minutes": 3,
            "read_aloud_prompt": DIAGNOSTIC_READ_ALOUD,
            "self_intro_prompt": DIAGNOSTIC_SELF_INTRO_PROMPT,
            "phrasing_checks": public_checks,
            "levels": list(LEVEL_PROFILES.values()),
            "latest": latest,
        }

    @router.post("/api/diagnostic/submit", status_code=201)
    def submit_diagnostic(payload: DiagnosticSubmitPayload) -> dict[str, Any]:
        evaluation = evaluate_diagnostic(
            read_aloud_text=payload.read_aloud_text,
            read_aloud_seconds=payload.read_aloud_seconds,
            self_intro_text=payload.self_intro_text,
            self_intro_seconds=payload.self_intro_seconds,
            phrasing_answers=payload.phrasing_answers,
        )
        placed = evaluation["placed_level"]
        profile = evaluation["level_profile"]
        hide_beginner = bool(profile["default_hide_beginner"])
        did = str(uuid4())
        now = _now()
        stored_diag = {k: v for k, v in evaluation.items() if k != "missed_checks"}

        queued_mistakes = 0
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """INSERT INTO diagnostic_assessments
                   (id, read_aloud_text, read_aloud_seconds, self_intro_text, self_intro_seconds,
                    phrasing_answers_json, placed_level, level_slug, level_label,
                    hide_beginner_clutter, diagnostics_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    did,
                    payload.read_aloud_text,
                    payload.read_aloud_seconds,
                    payload.self_intro_text,
                    payload.self_intro_seconds,
                    json.dumps(payload.phrasing_answers, ensure_ascii=False),
                    placed,
                    profile["slug"],
                    profile["label"],
                    1 if hide_beginner else 0,
                    json.dumps(stored_diag, ensure_ascii=False),
                    now,
                ),
            )
            for missed in evaluation["missed_checks"]:
                if record_mistake_card(
                    conn,
                    item_type="correction",
                    front=missed["fix_front"],
                    back=missed["fix_back"],
                    source_subtype="diagnostic",
                    source_id=f"{did}:{missed['id']}",
                    source_title="3-Min Diagnostic",
                    source_excerpt=missed["prompt"],
                ):
                    queued_mistakes += 1

        return {
            "assessment": {
                "id": did,
                "placed_level": placed,
                "level_slug": profile["slug"],
                "level_label": profile["label"],
                "hide_beginner_clutter": hide_beginner,
                "level_profile": profile,
                "diagnostics": stored_diag,
                "created_at": now,
            },
            "mistake_cards_queued": queued_mistakes,
        }

    @router.patch("/api/diagnostic/level")
    def update_diagnostic_level(payload: UpdateLevelPayload) -> dict[str, Any]:
        profile = LEVEL_PROFILES[payload.placed_level]
        now = _now()
        with connect_database(Path(db_path)) as conn:
            existing = conn.execute(
                "SELECT id FROM diagnostic_assessments ORDER BY created_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
            if existing:
                conn.execute(
                    """UPDATE diagnostic_assessments
                       SET placed_level = ?, level_slug = ?, level_label = ?, hide_beginner_clutter = ?
                       WHERE id = ?""",
                    (
                        payload.placed_level,
                        profile["slug"],
                        profile["label"],
                        1 if payload.hide_beginner_clutter else 0,
                        existing["id"],
                    ),
                )
            else:
                conn.execute(
                    """INSERT INTO diagnostic_assessments
                       (id, read_aloud_text, read_aloud_seconds, self_intro_text, self_intro_seconds,
                        phrasing_answers_json, placed_level, level_slug, level_label,
                        hide_beginner_clutter, diagnostics_json, created_at)
                       VALUES (?, '', 0, '', 0, '{}', ?, ?, ?, ?, '{}', ?)""",
                    (
                        str(uuid4()),
                        payload.placed_level,
                        profile["slug"],
                        profile["label"],
                        1 if payload.hide_beginner_clutter else 0,
                        now,
                    ),
                )
        return {
            "placed_level": payload.placed_level,
            "level_slug": profile["slug"],
            "level_label": profile["label"],
            "hide_beginner_clutter": payload.hide_beginner_clutter,
            "level_profile": profile,
        }

    @router.get("/api/memory/mistake-deck")
    def get_mistake_deck() -> dict[str, Any]:
        now = _now()
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute(
                """SELECT * FROM learning_memory
                   WHERE source_type IN ('mistake_deck', 'autopsy')
                     AND status != 'deleted'
                     AND dismissed_at IS NULL
                   ORDER BY due_at ASC, updated_at DESC"""
            ).fetchall()
        items = [dict(r) for r in rows]
        by_origin = {"lesson": 0, "mock": 0, "screening": 0, "autopsy": 0, "diagnostic": 0, "other": 0}
        due_count = 0
        for item in items:
            if item["status"] == "active" and str(item["due_at"]) <= now:
                due_count += 1
            if item["source_type"] == "autopsy":
                by_origin["autopsy"] += 1
            else:
                sid = str(item.get("source_id") or "")
                prefix = sid.split(":", 1)[0] if ":" in sid else "other"
                by_origin[prefix if prefix in by_origin else "other"] += 1
        return {
            "count": len(items),
            "due_count": due_count,
            "by_origin": by_origin,
            "items": items,
        }

    @router.post("/api/memory/mistake-deck/sync")
    def sync_mistake_deck_route() -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            sync_result = sync_mistake_deck(conn)
        deck = get_mistake_deck()
        return {**sync_result, "mistake_deck": deck}

    return router
