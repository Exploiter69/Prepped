"""Wave 3.4: SME / Placed-Senior Editorial Review, Attribution Badges & Versioned Content Changelog."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from prepped.database import connect_database

CONTENT_CHANGELOG: tuple[dict[str, Any], ...] = (
    {
        "version": "2.0.0-wave3",
        "date": "2026-12-05",
        "milestone": "Wave 3 · Modular Content Pipeline, 150 Lessons, Adaptive Diagnostic & SME Governance",
        "summary": "Expanded Prepped into a full-scale placement & communication platform with modular content-src/ authoring, 5 new placement tracks, 4 active spoken drill mechanics, 3-minute diagnostic onboarding, automatic Mistake-Deck FSRS-6 coupling, and human SME review attribution.",
        "highlights": [
            "Modular content-src/ + scripts/build_content.py deterministic compiler with CI zero-drift guard",
            "5 new tracks (Core CS Oral Viva, DSA Think-Aloud, GD & JAM, Written Workplace English, Campus Hiring Playbooks) -> 9 tracks, 29 units, 150 lessons, 613 exercises (71% active spoken/auditory)",
            "4 active spoken drill types: Spot-the-Slip Audio, Pause-Marked Shadowing, 25s Rapid Rephrase, and Realistic-Speed Listening Comprehension",
            "3-Minute Speaking & Clarity Diagnostic (Levels 1-3) + Automatic Personal Mistake-Deck FSRS-6 coupling across lessons, mocks, voice screening, and autopsies",
            "SME / Placed-Senior Attribution workflow, Versioned Content Changelog, and 5 company-specific Indian placement packs",
        ],
        "editorial_status": "ai_assisted_editorial_review_with_human_signoff_workflow",
    },
    {
        "version": "1.5.0-wave2",
        "date": "2026-12-04",
        "milestone": "Wave 2 · Voice Screening Simulator, Study Library & Turnkey TPO Syllabi",
        "summary": "Added timed Round-1 automated voice screening simulations, printable 2-minute CS cheat sheets, the 8-story STAR Bank workbook, GD/JAM studio, and turnkey 30-day / 8-week / 16-week AICTE syllabi.",
        "highlights": [
            "15-minute 5-part Voice Screening Simulator (Versant / Pearson, SHL / AMCAT, HirePro) with WPM, word-fidelity, and filler analytics",
            "6 printable 2-Minute Core CS Cheat Sheets, 8-Story STAR Bank Workbook, and Timed 60s JAM / GD Room Control drills",
            "Turnkey 30-Day Placement Accelerator, 8-Week Placement Intensive, and 16-Week AICTE Semester Employability Lab (EMP-01..EMP-16) with CSV/Markdown exports",
        ],
        "editorial_status": "ai_assisted_editorial_review",
    },
    {
        "version": "1.3.0-wave1",
        "date": "2026-12-03",
        "milestone": "Wave 1 · 14 FSRS-6 Starter Decks & 78 Tiered Career Studio Questions",
        "summary": "Multiplied Career Studio question depth by 6.5x and expanded FSRS-6 starter memory decks to 275 curated Indian placement cards.",
        "highlights": [
            "14 categorized FSRS-6 starter decks (275 cards covering OS, DBMS, CN, OOPS, DSA Triggers, System Design, Top 30 HR Stress, Versant Drills, and Project Defense)",
            "78 tiered Career Studio questions (26 each across Project Explanation, HR & Behavioural, Technical Fundamentals) with Easy/Medium/Bar-Raiser filters, branching follow-ups, and Weak → Average → Strong model transcripts",
        ],
        "editorial_status": "ai_assisted_editorial_review",
    },
    {
        "version": "1.0.0",
        "date": "2026-11-28",
        "milestone": "v1.0.0 · Local-First Core Platform Release",
        "summary": "Initial local-first Prepped release with 4 curriculum tracks (46 lessons, 160 exercises), 3 Career Studios (12 questions), FSRS-6 Memory, local Vosk/Piper voice adapters, and offline Campus/TPO Cohort tools.",
        "highlights": [
            "Local SQLite persistence with atomic backup/restore, XSS hardening, and offline PWA shell",
            "Transparent non-fabricated skill evidence, daily adaptive planning, and Indian regional L1 clarity hints",
        ],
        "editorial_status": "ai_assisted_editorial_review",
    },
)

TARGET_TYPES = {"lesson", "studio_question", "cheatsheet", "starter_deck", "program", "community_pack"}
VERIFICATION_TIERS = {"placed_senior_reviewed", "faculty_verified", "needs_revision"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize_sme_governance_database(db_path: Path) -> None:
    with connect_database(Path(db_path)) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS sme_reviews (
            id TEXT PRIMARY KEY,
            target_type TEXT NOT NULL CHECK (target_type IN ('lesson', 'studio_question', 'cheatsheet', 'starter_deck', 'program', 'community_pack')),
            target_id TEXT NOT NULL,
            reviewer_name TEXT NOT NULL,
            reviewer_role TEXT NOT NULL,
            reviewer_affiliation TEXT NOT NULL DEFAULT '',
            verification_tier TEXT NOT NULL CHECK (verification_tier IN ('placed_senior_reviewed', 'faculty_verified', 'needs_revision')),
            notes TEXT NOT NULL DEFAULT '',
            reviewed_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sme_reviews_target
            ON sme_reviews(target_type, target_id, created_at DESC);
        """)


def _review_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    tier = str(row["verification_tier"])
    badge_label = {
        "placed_senior_reviewed": "Placed-Senior Verified",
        "faculty_verified": "Faculty / TPO Verified",
        "needs_revision": "Flagged for Revision",
    }.get(tier, tier)
    return {
        "id": row["id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "reviewer_name": row["reviewer_name"],
        "reviewer_role": row["reviewer_role"],
        "reviewer_affiliation": row["reviewer_affiliation"],
        "verification_tier": tier,
        "badge_label": badge_label,
        "notes": row["notes"],
        "reviewed_on": row["reviewed_on"],
        "created_at": row["created_at"],
    }


def build_governance_summary(db_path: Path) -> dict[str, Any]:
    from prepped.career import load_studios
    from prepped.learning import load_curriculum
    from prepped.programs import PROGRAMS
    from prepped.realworld import BUILTIN_COMMUNITY_PACKS
    from prepped.starter_decks import STARTER_DECKS
    from prepped.study_library import CHEAT_SHEETS, GD_ROOM_DRILLS, JAM_TOPICS, STAR_ARCHETYPES
    from prepped.voice_screening import SCREENING_FORMS

    curr = load_curriculum()
    studios = load_studios()

    with connect_database(Path(db_path)) as conn:
        rows = conn.execute("SELECT * FROM sme_reviews ORDER BY created_at DESC").fetchall()

    reviews = [_review_row_to_dict(r) for r in rows]
    latest_by_target: dict[tuple[str, str], dict[str, Any]] = {}
    for rev in reviews:
        key = (rev["target_type"], rev["target_id"])
        if key not in latest_by_target:
            latest_by_target[key] = rev

    verified_lessons = sum(
        1 for (tt, _), r in latest_by_target.items()
        if tt == "lesson" and r["verification_tier"] in {"placed_senior_reviewed", "faculty_verified"}
    )
    flagged_items = sum(
        1 for r in latest_by_target.values() if r["verification_tier"] == "needs_revision"
    )
    total_lessons = len(curr["lessons"])
    total_exercises = sum(len(l["exercises"]) for l in curr["lessons"])
    total_studio_qs = sum(len(s["questions"]) for s in studios["studios"])
    total_deck_cards = sum(len(d["cards"]) for d in STARTER_DECKS)

    return {
        "current_content_version": CONTENT_CHANGELOG[0]["version"],
        "curriculum_schema_version": curr["schema_version"],
        "career_catalog_version": studios["version"],
        "inventory": {
            "tracks": len(curr["tracks"]),
            "units": len(curr["units"]),
            "lessons": total_lessons,
            "exercises": total_exercises,
            "studios": len(studios["studios"]),
            "studio_questions": total_studio_qs,
            "starter_decks": len(STARTER_DECKS),
            "starter_deck_cards": total_deck_cards,
            "voice_screening_forms": len(SCREENING_FORMS),
            "cheat_sheets": len(CHEAT_SHEETS),
            "star_bank_slots": len(STAR_ARCHETYPES),
            "gd_jam_topics": len(JAM_TOPICS) + len(GD_ROOM_DRILLS),
            "structured_programs": len(PROGRAMS),
            "curated_community_packs": len(BUILTIN_COMMUNITY_PACKS),
        },
        "human_review_coverage": {
            "total_sme_reviews_logged": len(reviews),
            "unique_targets_reviewed": len(latest_by_target),
            "lessons_human_verified": verified_lessons,
            "lessons_ai_assisted_pending_human": max(0, total_lessons - verified_lessons),
            "flagged_for_revision": flagged_items,
        },
        "transparency_policy": (
            "Prepped transparently distinguishes AI-assisted editorial audits from real human SME or faculty "
            "sign-offs. Only items explicitly verified by a named reviewer in this ledger carry a human-verified badge."
        ),
        "latest_reviews": reviews[:10],
    }


def build_audit_report_markdown(db_path: Path) -> str:
    summary = build_governance_summary(db_path)
    inv = summary["inventory"]
    cov = summary["human_review_coverage"]
    with connect_database(Path(db_path)) as conn:
        rows = conn.execute("SELECT * FROM sme_reviews ORDER BY reviewed_on DESC, created_at DESC").fetchall()
    reviews = [_review_row_to_dict(r) for r in rows]

    lines = [
        "# Prepped Content Governance & SME Editorial Audit Report",
        f"**Content Release:** `{summary['current_content_version']}` · **Generated:** `{date.today().isoformat()}`",
        "",
        "## 1. Transparency & Review Policy",
        summary["transparency_policy"],
        "",
        "## 2. Verified Content Inventory",
        f"- **Curriculum:** {inv['tracks']} tracks · {inv['units']} units · {inv['lessons']} lessons · {inv['exercises']} exercises",
        f"- **Career Studios:** {inv['studios']} studios · {inv['studio_questions']} tiered questions (Easy / Medium / Bar-Raiser)",
        f"- **FSRS-6 Memory Starter Decks:** {inv['starter_decks']} decks · {inv['starter_deck_cards']} cards",
        f"- **Voice Screening & Study Library:** {inv['voice_screening_forms']} screening forms · {inv['cheat_sheets']} cheat sheets · {inv['star_bank_slots']} STAR slots · {inv['gd_jam_topics']} GD/JAM prompts",
        f"- **Turnkey Programs & Company Packs:** {inv['structured_programs']} time-bound syllabi · {inv['curated_community_packs']} curated packs",
        "",
        "## 3. Human SME & Faculty Sign-Off Coverage",
        f"- **Total Human Reviews Logged:** {cov['total_sme_reviews_logged']}",
        f"- **Lessons Human-Verified:** {cov['lessons_human_verified']} / {inv['lessons']}",
        f"- **Lessons Pending Human Sign-Off (AI-Assisted Audit):** {cov['lessons_ai_assisted_pending_human']}",
        f"- **Items Flagged for Revision:** {cov['flagged_for_revision']}",
        "",
        "## 4. Logged Human SME / Faculty Reviews",
    ]
    if not reviews:
        lines.append("_No human SME or faculty reviews logged on this device yet. All base content carries an AI-assisted editorial audit label until verified._")
    else:
        lines.append("| Date | Target | Status | Reviewer | Affiliation | Notes |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
        for rev in reviews:
            note_clean = rev["notes"].replace("|", "/").replace("\n", " ")
            lines.append(
                f"| {rev['reviewed_on']} | `{rev['target_type']}:{rev['target_id']}` | {rev['badge_label']} | "
                f"{rev['reviewer_name']} ({rev['reviewer_role']}) | {rev['reviewer_affiliation'] or '-'} | {note_clean or '-'} |"
            )

    lines.extend(["", "## 5. Versioned Content Changelog"])
    for entry in CONTENT_CHANGELOG:
        lines.append(f"### `{entry['version']}` ({entry['date']}) — {entry['milestone']}")
        lines.append(entry["summary"])
        for h in entry["highlights"]:
            lines.append(f"- {h}")
        lines.append("")
    return "\n".join(lines)


class CreateSMEReviewPayload(BaseModel):
    target_type: Literal["lesson", "studio_question", "cheatsheet", "starter_deck", "program", "community_pack"] = "lesson"
    target_id: str = Field(min_length=1, max_length=120)
    reviewer_name: str = Field(min_length=2, max_length=100)
    reviewer_role: str = Field(min_length=2, max_length=120)
    reviewer_affiliation: str = Field(default="", max_length=140)
    verification_tier: Literal["placed_senior_reviewed", "faculty_verified", "needs_revision"] = "placed_senior_reviewed"
    notes: str = Field(default="", max_length=1000)
    reviewed_on: str | None = Field(default=None, max_length=20)

    @field_validator("target_id", "reviewer_name", "reviewer_role")
    @classmethod
    def non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


def create_sme_governance_router(db_path: Path) -> APIRouter:
    router = APIRouter(prefix="/api/governance", tags=["sme governance & changelog"])

    @router.get("/summary")
    def get_governance_summary() -> dict[str, Any]:
        return build_governance_summary(Path(db_path))

    @router.get("/changelog")
    def get_content_changelog() -> dict[str, Any]:
        return {"versions": list(CONTENT_CHANGELOG), "count": len(CONTENT_CHANGELOG)}

    @router.get("/reviews")
    def list_sme_reviews(
        target_type: str | None = Query(default=None),
        target_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        sql = "SELECT * FROM sme_reviews WHERE 1=1"
        params: list[Any] = []
        if target_type:
            sql += " AND target_type = ?"
            params.append(target_type.strip())
        if target_id:
            sql += " AND target_id = ?"
            params.append(target_id.strip())
        sql += " ORDER BY created_at DESC"
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute(sql, params).fetchall()
        items = [_review_row_to_dict(r) for r in rows]
        return {"reviews": items, "count": len(items), "latest": items[0] if items else None}

    @router.post("/reviews", status_code=201)
    def create_sme_review(payload: CreateSMEReviewPayload) -> dict[str, Any]:
        rid = str(uuid4())
        now = _now()
        rev_date = (payload.reviewed_on or date.today().isoformat()).strip()
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """INSERT INTO sme_reviews
                   (id, target_type, target_id, reviewer_name, reviewer_role,
                    reviewer_affiliation, verification_tier, notes, reviewed_on, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    rid,
                    payload.target_type,
                    payload.target_id,
                    payload.reviewer_name,
                    payload.reviewer_role,
                    payload.reviewer_affiliation.strip(),
                    payload.verification_tier,
                    payload.notes.strip(),
                    rev_date,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM sme_reviews WHERE id = ?", (rid,)).fetchone()
        return {"review": _review_row_to_dict(row)}

    @router.delete("/reviews/{review_id}", status_code=204)
    def delete_sme_review(review_id: str) -> None:
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM sme_reviews WHERE id = ?", (review_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="SME review record not found.")

    @router.get("/audit-report")
    def get_audit_report() -> Response:
        md = build_audit_report_markdown(Path(db_path))
        return Response(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="prepped-editorial-governance-audit.md"'
            },
        )

    return router
