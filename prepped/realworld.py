"""Deterministic real-world spoken practice, claim probing, sharper retakes,
auto-captured habit proposals, and voice-verified FSRS recall (Phase 9A).

Design principles:
- 100% local and deterministic: works offline with zero cloud API keys.
- Evidence-anchored: every follow-up quotes an exact span from the learner's text.
- Honest boundaries: never invents CEFR levels, accent scores, or placement odds.
"""
from __future__ import annotations

import ast
import base64
import csv
import hashlib
import secrets
import time
import html as html_lib
import io
import hmac
import json
import re
import subprocess
import sqlite3
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from prepped.database import connect_database

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from prepped.speaking_analytics import (
    FILLER_PATTERNS,
    GRAMMAR_HEURISTICS,
    L1_HINDI_HINTS,
    STOPWORDS,
    _sentences_with_spans,
    _word_tokens,
)

CLAIM_PROBES: tuple[tuple[str, str, re.Pattern[str], str, str], ...] = (
    (
        "sqlite_concurrency",
        "SQLite / Embedded Storage",
        re.compile(r"\bsqlite(?:3)?\b", re.I),
        "You mentioned using SQLite. How did you handle concurrent writes or database lock contention under parallel requests?",
        "Concurrency & locking trade-offs",
    ),
    (
        "caching_redis",
        "Caching Layer",
        re.compile(r"\b(?:redis|memcached|in-memory\s+cache|cach(?:e|ing|ed))\b", re.I),
        "You mentioned caching. What was your cache invalidation strategy, and what happened on a cold cache or cache miss?",
        "Invalidation & cold-start resilience",
    ),
    (
        "database_indexing",
        "Database Queries & Indexing",
        re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb|database|schema|index(?:es|ing)?|query|queries|sql)\b", re.I),
        "Which query was your slowest bottleneck in that database, and how did you verify that your schema or index actually cut latency?",
        "Query diagnostics & verification",
    ),
    (
        "async_queues",
        "Async Workers & Queues",
        re.compile(r"\b(?:async(?:io)?|queue|celery|rabbitmq|kafka|worker|background\s+job|webhook|websocket)\b", re.I),
        "In that asynchronous flow, what happened if a worker crashed mid-task or a duplicate event arrived?",
        "Idempotency & failure recovery",
    ),
    (
        "api_scale_latency",
        "API Performance & Load",
        re.compile(r"\b(?:api|endpoint|fastapi|django|flask|express|node\.?js|latency|throughput|concurren(?:t|cy)|rate\s+limit)\b", re.I),
        "When traffic spiked on that endpoint, what broke first—CPU, I/O, or downstream timeouts—and how did you measure it?",
        "Bottleneck identification under load",
    ),
    (
        "ml_llm_pipeline",
        "AI / ML / STT Pipeline",
        re.compile(r"\b(?:llm|gemini|groq|whisper|vosk|piper|rag|embedding|model|inference|ml|machine\s+learning|neural)\b", re.I),
        "How did you handle wrong or noisy model outputs in production, and what was your fallback when inference timed out?",
        "Failure modes & deterministic guardrails",
    ),
    (
        "docker_deploy",
        "Containers & Deployment",
        re.compile(r"\b(?:docker|container|podman|kubernetes|ci/cd|github\s+actions|deploy(?:ed|ment)?|linux|nginx|systemd)\b", re.I),
        "If a deployment introduced a regression right after release, how did you detect it and roll back safely?",
        "Observability & rollback safety",
    ),
    (
        "auth_security",
        "Authentication & Security",
        re.compile(r"\b(?:auth(?:entication|orization)?|jwt|oauth|session|csrf|xss|sql\s+injection|encrypt(?:ed|ion)?|security|loopback|0600)\b", re.I),
        "What was the highest-risk attack surface in that auth or data flow, and how did you test that unauthorized requests were blocked?",
        "Threat model & boundary verification",
    ),
    (
        "testing_reliability",
        "Testing & Verification",
        re.compile(r"\b(?:test(?:s|ed|ing)?|pytest|playwright|unit\s+test|integration\s+test|ci|benchmark)\b", re.I),
        "Walk me through one specific edge case or regression test that caught a real bug before release.",
        "Concrete test evidence",
    ),
    (
        "passive_team_claim",
        "Team vs. Personal Ownership",
        re.compile(r"\bwe\s+(?:built|designed|implemented|created|developed|worked\s+on|migrated|deployed)\b", re.I),
        "You described what 'we' built. If I look at the git history, which exact module or decision was 100% yours?",
        "Individual ownership clarity",
    ),
)

SHARPER_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:i\s+am|i'm)\s+having\b", re.I), "I have"),
    (re.compile(r"\bwe\s+are\s+having\b", re.I), "we have"),
    (re.compile(r"\brevert\s+back\b", re.I), "revert"),
    (re.compile(r"\breturn\s+back\b", re.I), "return"),
    (re.compile(r"\brepeat\s+again\b", re.I), "repeat"),
    (re.compile(r"\bmore\s+better\b", re.I), "better"),
    (re.compile(r"\bdiscuss\s+about\b", re.I), "discuss"),
    (re.compile(r"\bcope\s+up\s+with\b", re.I), "cope with"),
    (re.compile(r"\bpassed\s+out\s+from\b", re.I), "graduated from"),
    (re.compile(r"\bcomprises\s+of\b", re.I), "comprises"),
    (re.compile(r"\bpay\s+attention\s+on\b", re.I), "pay attention to"),
    (re.compile(r"\b[Mm]yself\s+([A-Z][a-z]+)\b"), r"I am \1"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+went\b", re.I), r"\1 go"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+built\b", re.I), r"\1 build"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+made\b", re.I), r"\1 make"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+wrote\b", re.I), r"\1 write"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+tested\b", re.I), r"\1 test"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+created\b", re.I), r"\1 create"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+implemented\b", re.I), r"\1 implement"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+used\b", re.I), r"\1 use"),
    (re.compile(r"\b(did|didn't|did\s+not)\s+had\b", re.I), r"\1 have"),
    (
        re.compile(
            r"\b(i\s+am|i'm)\s+(student|master's\s+student|b\.?tech\s+student|software\s+engineer|developer|intern|fresher|final[- ]year\s+student)\b",
            re.I,
        ),
        r"\1 a \2",
    ),
)

HABIT_CARD_TEMPLATES: dict[str, tuple[str, str]] = {
    "progressive_have": (
        "I have two years of project experience (not 'I am having')",
        "Use simple present 'I have...' for skills, tools, and years of experience.",
    ),
    "stative_progressive": (
        "I believe / I understand (not 'I am believing / understanding')",
        "Use simple present rather than '-ing' with stative verbs like believe, know, and understand.",
    ),
    "myself_intro": (
        "I am [Name] / My name is [Name] (not 'Myself [Name]')",
        "Open formal introductions with a subject pronoun ('I am...') rather than 'Myself'.",
    ),
    "redundant_phrase": (
        "Discuss / revert / cope with (trim 'about', 'back', 'up')",
        "Use direct international verbs: 'discuss the API', 'revert to you', 'cope with load'.",
    ),
    "did_past_tense": (
        "Did / didn't + base verb (e.g. 'didn't build', not 'didn't built')",
        "After 'did' or 'didn't', always keep the main verb in its base form.",
    ),
    "invariant_question_tag": (
        "Match question tags to the main verb ('didn't we?', not 'isn't it?')",
        "Match auxiliary verbs in check questions rather than ending every sentence with 'isn't it?'.",
    ),
    "uninverted_question": (
        "Invert auxiliary + subject in questions ('Are you...?', 'Have you...?')",
        "Place 'Are / Have / Can / Did' before the subject when asking a direct question.",
    ),
    "missing_article": (
        "I am a final-year B.Tech student / a software developer",
        "Include 'a' or 'an' before singular countable student or engineering roles.",
    ),
    "subject_verb_tense": (
        "Keep past tense & third-person '-s' consistent ('Yesterday I built…')",
        "Anchor timeline transitions cleanly with consistent past-tense verbs.",
    ),
    "preposition_transfer": (
        "Graduated from / comprises / pay attention to",
        "Use standard international collocations: 'graduated from college', 'comprises five modules'.",
    ),
    "passive_team_claim": (
        "Specifically, I designed and tested… (separate 'I' from 'we')",
        "Follow any 'we' overview with one concrete 'I...' sentence naming what you personally owned.",
    ),
    "passive_team_only": (
        "Specifically, I designed and tested… (separate 'I' from 'we')",
        "Follow any 'we' overview with one concrete 'I...' sentence naming what you personally owned.",
    ),
}


def _extract_sentence_for_match(text: str, start: int, end: int) -> str:
    for s_start, s_end, sentence in _sentences_with_spans(text):
        if s_start <= start < s_end:
            return sentence.strip()[:220]
    lo = max(0, start - 60)
    hi = min(len(text), end + 80)
    return text[lo:hi].strip()[:220]


def generate_claim_followups(
    transcript: str,
    *,
    question_prompt: str = "",
    max_items: int = 3,
) -> dict[str, Any]:
    """Generate evidence-anchored interviewer follow-up questions from claims in `transcript`."""
    cleaned = str(transcript or "").strip()
    if len(cleaned) < 12:
        return {
            "followups": [],
            "primary_question": None,
            "limitations": "Add at least one complete sentence about what you built or decided so Prepped can probe a specific claim.",
        }

    found: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    has_i_action = bool(
        re.search(
            r"\bI\s+(?:built|designed|implemented|wrote|tested|created|engineered|debugged|fixed|migrated|refactored|configured|owned|led|verified)\b",
            cleaned,
            re.I,
        )
    )

    for probe_id, label, pattern, question, angle in CLAIM_PROBES:
        if probe_id == "passive_team_claim" and has_i_action:
            continue
        match = pattern.search(cleaned)
        if not match:
            continue
        if probe_id in seen_ids:
            continue
        seen_ids.add(probe_id)
        found.append({
            "id": probe_id,
            "claim_label": label,
            "matched_claim": _extract_sentence_for_match(cleaned, match.start(), match.end()),
            "question": question,
            "probe_angle": angle,
        })
        if len(found) >= max_items:
            break

    if not found:
        first_sentence = _extract_sentence_for_match(cleaned, 0, min(len(cleaned), 40))
        has_number = bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:%|(?:ms|s|sec|seconds|x|mb|gb|kb|users|requests|qps|tests|students)\b)", cleaned, re.I))
        if not has_number:
            found.append({
                "id": "unquantified_impact",
                "claim_label": "Evidence & Verification",
                "matched_claim": first_sentence,
                "question": "You described the approach—how did you verify it worked, and what concrete number or test proved the improvement?",
                "probe_angle": "Measurable verification",
            })
        else:
            found.append({
                "id": "rejected_alternative",
                "claim_label": "Rejected Alternative",
                "matched_claim": first_sentence,
                "question": "What alternative design did you reject before choosing this one, and what trade-off did you accept?",
                "probe_angle": "Trade-off reasoning",
            })

    return {
        "followups": found,
        "primary_question": found[0]["question"] if found else None,
        "limitations": "Deterministic claim cross-questioning grounded in your exact words — practice scaffolding, not an AI grader.",
    }


def _clean_phrasing_text(text: str) -> str:
    revised = " ".join(str(text or "").strip().split())
    if not revised:
        return ""
    revised = re.sub(
        r"\b(?:um+|uh+|erm?|ah+|you\s+know|i\s+mean|basically|actually|literally|kind\s+of|sort\s+of)\b[,\s]*",
        " ",
        revised,
        flags=re.I,
    )
    revised = re.sub(r"(?:,\s*|\b(?:is|was|are|were|it|just|so|and|but)\s+)\blike\b[,\s]*", " ", revised, flags=re.I)
    for pattern, repl in SHARPER_REPLACEMENTS:
        revised = pattern.sub(repl, revised)
    revised = re.sub(r"\s+([,.;!?])", r"\1", revised)
    revised = re.sub(r"\s{2,}", " ", revised).strip(" ,")
    if revised:
        revised = revised[0].upper() + revised[1:]
        if revised[-1] not in ".!?":
            revised += "."
    return revised


def build_sharper_retake(
    transcript: str,
    *,
    retake_text: str | None = None,
) -> dict[str, Any]:
    """Generate a concise 1-2 sentence sharper target from `transcript` and optionally verify `retake_text`."""
    raw = str(transcript or "").strip()
    if not raw:
        return {
            "original_excerpt": "",
            "target_phrasing": "",
            "changes_applied": [],
            "needs_ownership_addon": False,
            "retake_verification": None,
        }

    sentences = [s for _, _, s in _sentences_with_spans(raw)]
    focus_source = " ".join(sentences[:2]) if sentences else raw
    if len(focus_source) > 320:
        focus_source = focus_source[:320].rsplit(" ", 1)[0]

    target = _clean_phrasing_text(focus_source)
    changes: list[str] = []

    raw_fillers = sum(len(pat.findall(focus_source)) for _, pat in FILLER_PATTERNS)
    if raw_fillers > 0:
        changes.append(f"Removed {raw_fillers} vocal filler(s) for tighter delivery")

    for rule_id, pat, label, _, _ in GRAMMAR_HEURISTICS:
        if rule_id in {"passive_team_only", "passive_team_claim"}:
            continue
        if pat.search(focus_source):
            changes.append(label.rstrip("."))

    has_we = bool(re.search(r"\bwe\b", raw, re.I))
    has_i = bool(
        re.search(
            r"\bI\s+(?:built|designed|implemented|wrote|tested|created|engineered|debugged|fixed|migrated|refactored|configured|owned|led|verified)\b",
            raw,
            re.I,
        )
    )
    needs_ownership = has_we and not has_i
    if needs_ownership:
        changes.append("Add one 'I...' sentence separating your personal contribution from 'we'")

    if not changes:
        changes.append("Tightened sentence rhythm for crisp spoken delivery")

    verification: dict[str, Any] | None = None
    if retake_text is not None and retake_text.strip():
        retake = retake_text.strip()
        retake_fillers = sum(len(pat.findall(retake)) for _, pat in FILLER_PATTERNS)
        remaining_slips = [
            label
            for rule_id, pat, label, _, _ in GRAMMAR_HEURISTICS
            if rule_id not in {"passive_team_only", "passive_team_claim"} and pat.search(retake)
        ]
        target_tokens = [
            m.group(0).lower()
            for m in _word_tokens(target)
            if len(m.group(0)) >= 3 and m.group(0).lower() not in STOPWORDS
        ]
        retake_words = {m.group(0).lower() for m in _word_tokens(retake)}
        retained = (
            sum(1 for t in target_tokens if t in retake_words) / len(target_tokens)
            if target_tokens
            else 1.0
        )
        retake_has_i = bool(re.search(r"\bI\b", retake))
        passed = (
            retake_fillers <= max(0, raw_fillers - 1)
            and len(remaining_slips) == 0
            and retained >= 0.55
            and (not needs_ownership or retake_has_i)
        )
        if passed:
            verdict = "Sharper retake verified — cleaner phrasing, zero flagged slips, and clear structure."
        elif needs_ownership and not retake_has_i:
            verdict = "Good start — add one 'I built / I tested…' phrase so your personal role is unmistakable."
        elif remaining_slips:
            verdict = "Almost there — watch: " + remaining_slips[0]
        else:
            verdict = "Trim remaining fillers and keep the core technical nouns from the target line."

        verification = {
            "passed": passed,
            "filler_count": retake_fillers,
            "remaining_slips": remaining_slips,
            "target_retained_ratio": round(retained, 2),
            "personal_ownership_present": retake_has_i,
            "verdict_note": verdict,
        }

    return {
        "original_excerpt": focus_source,
        "target_phrasing": target,
        "changes_applied": changes,
        "needs_ownership_addon": needs_ownership,
        "retake_verification": verification,
    }


def extract_spoken_habit_proposals(
    transcript: str,
    *,
    source_title: str = "Speaking practice",
    max_cards: int = 4,
) -> list[dict[str, Any]]:
    """Extract ready-to-save FSRS-6 Memory card proposals from real spoken/typed habits."""
    cleaned = str(transcript or "").strip()
    if len(cleaned) < 10:
        return []

    proposals: list[dict[str, Any]] = []
    seen_fronts: set[str] = set()

    def _add(item_type: str, front: str, back: str, reason: str, excerpt: str, hindi_hint: str | None = None) -> None:
        norm = " ".join(front.lower().split())
        if norm in seen_fronts or len(proposals) >= max_cards:
            return
        seen_fronts.add(norm)
        full_back = f"{back}\n\nHindi note: {hindi_hint}" if hindi_hint else back
        proposals.append({
            "item_type": item_type,
            "front": front[:240],
            "back": full_back[:2000],
            "reason": reason,
            "source_title": source_title,
            "source_excerpt": excerpt[:220],
        })

    for rule_id, pat, label, explanation, suggestion in GRAMMAR_HEURISTICS:
        match = pat.search(cleaned)
        if not match:
            continue
        excerpt = _extract_sentence_for_match(cleaned, match.start(), match.end())
        front, default_back = HABIT_CARD_TEMPLATES.get(
            rule_id,
            (suggestion[:200], f"{explanation} {suggestion}"),
        )
        _add(
            "correction",
            front,
            default_back,
            label,
            excerpt,
            L1_HINDI_HINTS.get(rule_id),
        )

    filler_counts: Counter[str] = Counter()
    for name, pat in FILLER_PATTERNS:
        hits = pat.findall(cleaned)
        if hits:
            filler_counts[name] += len(hits)
    for filler_word, count in filler_counts.most_common(2):
        if count >= 2:
            m = next((pat.search(cleaned) for n, pat in FILLER_PATTERNS if n == filler_word), None)
            excerpt = _extract_sentence_for_match(cleaned, m.start(), m.end()) if m else cleaned[:160]
            _add(
                "phrase",
                f"Pause silently for 1s instead of repeating '{filler_word}'",
                f"Detected '{filler_word}' {count} times. Take a silent breath or bridge with 'Specifically,' or 'As a trade-off,'.",
                f"Used '{filler_word}' {count} times in your response",
                excerpt,
            )

    words = [m.group(0) for m in _word_tokens(cleaned)]
    if len(words) >= 35 and not re.search(
        r"\b(?:verified|tested|measured|benchmark|trade-?off|instead\s+of|rather\s+than|because)\b",
        cleaned,
        re.I,
    ):
        _add(
            "phrase",
            "I chose X over Y because…, and verified it by…",
            "Anchor every technical explanation with one rejected alternative ('over Y because…') and one concrete verification step.",
            "Long explanation lacked an explicit trade-off or verification marker",
            cleaned[:180],
        )

    return proposals


def verify_memory_recall(
    *,
    front: str,
    back: str,
    spoken_response: str,
    item_type: str = "phrase",
) -> dict[str, Any]:
    """Deterministically verify a spoken or typed recall attempt against a Memory card's target `back`."""
    response = str(spoken_response or "").strip()
    if not response:
        return {
            "matched_terms": [],
            "missed_terms": [],
            "coverage_ratio": 0.0,
            "filler_count": 0,
            "suggested_rating": "again",
            "verdict_note": "No spoken or typed recall detected. Reveal the card, say it aloud once, and rate Again.",
        }

    core_back = str(back or "").split("\n\nHindi note:", 1)[0]
    target_source = core_back if item_type in {"correction", "phrase", "example"} else f"{front} {core_back}"

    seen_tokens: list[str] = []
    for m in _word_tokens(target_source):
        tok = m.group(0).lower()
        if len(tok) >= 3 and tok not in STOPWORDS and tok not in seen_tokens:
            seen_tokens.append(tok)

    resp_words = {m.group(0).lower() for m in _word_tokens(response)}
    matched = [t for t in seen_tokens if t in resp_words]
    missed = [t for t in seen_tokens if t not in resp_words]
    coverage = (len(matched) / len(seen_tokens)) if seen_tokens else (1.0 if len(response) >= 4 else 0.0)
    filler_count = sum(len(pat.findall(response)) for _, pat in FILLER_PATTERNS)

    repeated_anti_pattern = False
    if item_type == "correction":
        for _, pat, _, _, _ in GRAMMAR_HEURISTICS:
            if pat.search(response) and not pat.search(core_back):
                repeated_anti_pattern = True
                break

    if repeated_anti_pattern or coverage < 0.35:
        rating = "again"
        note = "Missed key phrasing or repeated the old pattern — read the target line aloud once and rate Again."
    elif coverage < 0.65 or filler_count >= 2:
        rating = "hard"
        note = "Partial recall — you got the gist, though a few key words or fillers slipped. Rate Hard to review sooner."
    elif coverage >= 0.85 and filler_count == 0:
        rating = "easy"
        note = "Clean, accurate recall with zero fillers — rate Easy if it felt effortless."
    else:
        rating = "good"
        note = "Solid recall of the core phrasing — rate Good."

    return {
        "matched_terms": matched[:10],
        "missed_terms": missed[:8],
        "coverage_ratio": round(coverage, 2),
        "filler_count": filler_count,
        "suggested_rating": rating,
        "verdict_note": note,
    }




# ============================================================================
# Phase 9B — Real-Artifact Career Defense (Repo Ingestion, Bullet Stress-Test,
# and Structured "I Don't Know" Honesty Verification)
# ============================================================================

REPO_SKIP_DIRS: frozenset[str] = frozenset({
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache",
    ".pytest_cache", "dist", "build", ".next", ".nuxt", "target", ".idea", ".vscode",
})

REPO_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|/)\.env(?:\.|$)", re.I),
    re.compile(r"\.(?:pem|key|p12|pfx|crt|sqlite3?|db)$", re.I),
    re.compile(r"(?:^|/)(?:id_rsa|id_ed25519|credentials|secrets?)(?:\.|$)", re.I),
)

REPO_INTERESTING_FILES: frozenset[str] = frozenset({
    "readme.md", "readme.txt", "readme", "package.json", "requirements.txt",
    "pyproject.toml", "dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "makefile", "cargo.toml", "go.mod", "pom.xml", "build.gradle",
})

STACK_DETECTORS: tuple[tuple[str, re.Pattern[str], str, str], ...] = (
    (
        "FastAPI",
        re.compile(r"\bfastapi\b", re.I),
        "FastAPI Async & Concurrency",
        "Why did you choose FastAPI here, and how do sync vs. async route handlers affect blocking I/O or SQLite calls under concurrent traffic?",
    ),
    (
        "SQLite",
        re.compile(r"\bsqlite(?:3)?\b", re.I),
        "SQLite Locking & Durability",
        "Your repo relies on SQLite. How do you prevent SQLITE_BUSY write-lock errors, and what breaks first if write concurrency grows 10x?",
    ),
    (
        "PostgreSQL",
        re.compile(r"\b(?:postgres(?:ql)?|psycopg2?|asyncpg)\b", re.I),
        "PostgreSQL Indexing & Queries",
        "Which table in your PostgreSQL schema grows fastest, and how did you design indexes or connection pooling to keep query latency flat?",
    ),
    (
        "Redis",
        re.compile(r"\bredis\b", re.I),
        "Redis Eviction & Stale Data",
        "What happens in this project if Redis restarts or drops keys—how do you avoid a cache stampede or stale reads?",
    ),
    (
        "React / Frontend",
        re.compile(r"\b(?:react|next\.?js|vite|vue|svelte|astro|tailwind)\b", re.I),
        "Frontend State & Rendering",
        "Walk through the trickiest state synchronization or rendering bottleneck in your frontend and why you structured components this way.",
    ),
    (
        "Docker / Containers",
        re.compile(r"\b(?:dockerfile|docker-compose|podman|kubernetes|FROM\s+[a-z0-9_/-]+)\b", re.I),
        "Container Build & Rollback",
        "Looking at your container setup, how do you keep image size small, avoid running as root, and roll back a broken deploy cleanly?",
    ),
    (
        "Playwright / Pytest",
        re.compile(r"\b(?:pytest|playwright|jest|vitest|cypress)\b", re.I),
        "Automated Verification",
        "Your repo includes automated tests—walk me through one real regression bug a test caught and one edge case that still isn't covered.",
    ),
    (
        "Python",
        re.compile(r"\b(?:python|pydantic|uvicorn|django|flask|pandas|numpy|torch|scikit-learn)\b", re.I),
        "Python Runtime & Packaging",
        "How did you structure module boundaries and input validation in Python so bad payloads fail safely instead of crashing requests?",
    ),
    (
        "TypeScript / Node.js",
        re.compile(r"\b(?:typescript|express|nestjs|node|fastify|prisma)\b", re.I),
        "Node Event Loop & Types",
        "Where could CPU-heavy work block the Node event loop in this codebase, and how do you enforce runtime validation beyond compile-time types?",
    ),
    (
        "Auth / Security",
        re.compile(r"\b(?:jwt|oauth|bcrypt|argon2|csrf|csp|helmet|cors|0600|loopback)\b", re.I),
        "Security & Trust Boundaries",
        "What is the highest-risk untrusted input entering this application, and how did you verify authorization or injection defenses?",
    ),
    (
        "AI / Speech Pipeline",
        re.compile(r"\b(?:whisper|vosk|piper|kokoro|gemini|groq|openai|langchain|ollama|rag|embedding)\b", re.I),
        "AI / Voice Reliability",
        "How does your app behave when the AI or speech engine returns garbage, times out, or is completely unavailable offline?",
    ),
)

SQL_CREATE_TABLE_RE = re.compile(
    r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`"\']?([A-Za-z0-9_]+)[`"\']?',
    re.I,
)


def _is_secret_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/")
    return any(pat.search(norm) for pat in REPO_SECRET_PATTERNS)


def _extract_readme_summary(readme_text: str) -> tuple[str, str]:
    lines = [ln.strip() for ln in readme_text.splitlines()]
    title = ""
    paras: list[str] = []
    cur: list[str] = []
    in_code = False
    for ln in lines:
        if ln.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if ln.startswith("# ") and not title:
            title = ln.lstrip("# ").strip()[:120]
            continue
        if ln.startswith("#") or ln.startswith("![") or ln.startswith("[!["):
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        if not ln:
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        cur.append(ln)
    if cur:
        paras.append(" ".join(cur))
    clean_paras = [re.sub(r"\s+", " ", p).strip() for p in paras if len(p.strip()) >= 25]
    summary = clean_paras[0][:420] if clean_paras else ""
    return title, summary



JS_SYMBOL_RE = re.compile(
    r"(?:export\s+)?(?:async\s+)?(?:function\s+([A-Za-z_][A-Za-z0-9_]{2,})|class\s+([A-Za-z_][A-Za-z0-9_]{2,}))"
)
JS_ROUTE_RE = re.compile(r"\b(?:app|router)\.(get|post|put|delete|patch)\(\s*['\"]([^'\"]{1,80})['\"]", re.I)


def _extract_ast_symbols(rel: str, content: str) -> list[dict[str, str]]:
    """Extract real functions, classes, and API routes via Python AST or lightweight JS regex."""
    symbols: list[dict[str, str]] = []
    low = rel.lower()
    if low.endswith(".py"):
        try:
            tree = ast.parse(content)
        except SyntaxError:
            return symbols
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("_"):
                    continue
                route_detail = ""
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                        if dec.func.attr in {"get", "post", "put", "delete", "patch", "route"}:
                            arg0 = dec.args[0] if dec.args else None
                            path_s = arg0.value if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str) else ""
                            route_detail = f"{dec.func.attr.upper()} {path_s}".strip()
                symbols.append({
                    "file": rel,
                    "name": node.name,
                    "kind": "route" if route_detail else ("async_fn" if isinstance(node, ast.AsyncFunctionDef) else "function"),
                    "detail": route_detail or f"{len(node.args.args)} arg(s)",
                })
            elif isinstance(node, ast.ClassDef):
                if node.name.startswith("_"):
                    continue
                symbols.append({
                    "file": rel,
                    "name": node.name,
                    "kind": "class",
                    "detail": "class definition",
                })
            if len(symbols) >= 6:
                break
    elif low.endswith((".js", ".ts", ".tsx")):
        for m in JS_ROUTE_RE.finditer(content):
            symbols.append({
                "file": rel,
                "name": f"{m.group(1).upper()} {m.group(2)}",
                "kind": "route",
                "detail": "HTTP route",
            })
            if len(symbols) >= 4:
                break
        for m in JS_SYMBOL_RE.finditer(content):
            sym_name = m.group(1) or m.group(2)
            if sym_name and not sym_name.startswith("_"):
                symbols.append({
                    "file": rel,
                    "name": sym_name,
                    "kind": "class" if m.group(2) else "function",
                    "detail": "JS/TS symbol",
                })
            if len(symbols) >= 6:
                break
    return symbols


def _inspect_git_history(root: Path) -> dict[str, Any]:
    """Safely inspect read-only git log metadata if `root` is a local git repository."""
    if not (root / ".git").exists():
        return {"available": False, "commit_count": 0, "authors": [], "recent_subjects": []}
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "log", "-n", "25", "--format=%an|||%s"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except Exception:
        return {"available": False, "commit_count": 0, "authors": [], "recent_subjects": []}
    if proc.returncode != 0 or not proc.stdout.strip():
        return {"available": False, "commit_count": 0, "authors": [], "recent_subjects": []}
    author_counts: Counter[str] = Counter()
    subjects: list[str] = []
    lines = [ln.strip() for ln in proc.stdout.splitlines() if "|||" in ln]
    for ln in lines:
        author, subj = ln.split("|||", 1)
        author = author.strip()
        subj = subj.strip()
        if author:
            author_counts[author] += 1
        if subj and len(subjects) < 5:
            subjects.append(subj[:120])
    return {
        "available": True,
        "commit_count": len(lines),
        "authors": [{"name": a, "commits": c} for a, c in author_counts.most_common(4)],
        "recent_subjects": subjects,
    }


def ingest_repo_bundle(
    *,
    project_name: str = "",
    files: list[dict[str, str]],
    git_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically inspect repo manifests, README, and SQL schemas to pre-fill Project Studio
    and generate stack-specific adversarial defense questions."""
    safe_files: list[tuple[str, str]] = []
    skipped_secrets: list[str] = []

    for item in (files or [])[:40]:
        rel = str(item.get("path") or item.get("name") or "").strip().replace("\\", "/")
        if not rel:
            continue
        if _is_secret_path(rel):
            skipped_secrets.append(rel)
            continue
        content = str(item.get("content") or "")[:65_536]
        safe_files.append((rel, content))

    if not safe_files:
        return {
            "title": project_name.strip() or "My Engineering Project",
            "personal_role": "Core developer & system owner",
            "tech_stack": "",
            "problem": "",
            "approach": "",
            "implementation": "",
            "decisions_tradeoffs": "",
            "outcome": "",
            "learning": "",
            "detected_files": [],
            "skipped_secret_files": skipped_secrets,
            "ast_symbols": [],
            "git_summary": git_summary or {"available": False, "commit_count": 0, "authors": [], "recent_subjects": []},
            "adversarial_questions": [],
            "note": "No readable text manifests or README files were found. Select a project folder or paste your README.",
        }

    readme_title = ""
    readme_summary = ""
    sql_tables: list[str] = []
    ast_symbols: list[dict[str, str]] = []
    combined_corpus_parts: list[str] = []
    detected_names: list[str] = []

    for rel, content in safe_files:
        detected_names.append(rel)
        low = rel.lower().rsplit("/", 1)[-1]
        combined_corpus_parts.append(rel + "\n" + content[:8000])
        if low.startswith("readme") and not readme_summary:
            readme_title, readme_summary = _extract_readme_summary(content)
        if low.endswith(".sql") or "create table" in content.lower():
            for m in SQL_CREATE_TABLE_RE.finditer(content):
                tbl = m.group(1)
                if tbl not in sql_tables:
                    sql_tables.append(tbl)
        if len(ast_symbols) < 12 and low.endswith((".py", ".js", ".ts", ".tsx")):
            ast_symbols.extend(_extract_ast_symbols(rel, content)[:4])

    corpus = "\n".join(combined_corpus_parts)
    detected_stack: list[str] = []
    adversarial_questions: list[dict[str, str]] = []

    for label, pat, topic, question in STACK_DETECTORS:
        if pat.search(corpus):
            detected_stack.append(label)
            adversarial_questions.append({
                "id": "repo_" + re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_"),
                "topic": topic,
                "prompt": question,
                "tip": f"Anchor your answer in your actual {label} code inside this repository—name the file, trade-off, and verification check.",
            })

    if sql_tables:
        table_sample = ", ".join(sql_tables[:5])
        adversarial_questions.insert(
            0,
            {
                "id": "repo_sql_schema",
                "topic": "Schema & Data Model",
                "prompt": f"I see tables like {table_sample} in your schema. Why did you model the relationships this way, and which query slows down first at 100k rows?",
                "tip": "Explain normalization vs. denormalization, primary/foreign keys, and which index covers your hottest read path.",
            },
        )

    if ast_symbols:
        top_sym = ast_symbols[0]
        sym_kind = "route handler" if top_sym["kind"] == "route" else top_sym["kind"]
        adversarial_questions.insert(
            0,
            {
                "id": "repo_ast_symbol",
                "topic": f"Code-Level AST Probe · {top_sym['file']}",
                "prompt": f"Looking directly at {top_sym['file']}, walk me through `{top_sym['name']}` ({sym_kind}): what untrusted input or edge case breaks it first, and how did you verify it?",
                "tip": f"Reference actual lines, validation checks, and error handling inside {top_sym['file']} rather than giving a high-level summary.",
            },
        )

    git_meta = git_summary or {"available": False, "commit_count": 0, "authors": [], "recent_subjects": []}
    if git_meta.get("available") and git_meta.get("commit_count", 0) > 0:
        authors = git_meta.get("authors") or []
        recent = (git_meta.get("recent_subjects") or [""])[0]
        if len(authors) > 1:
            names = ", ".join(f"{a['name']} ({a['commits']})" for a in authors[:3])
            git_q = f"Git log shows multiple contributors ({names}) with recent commit “{recent}”. Which exact files and architectural decisions were 100% yours?"
        else:
            lead = authors[0]["name"] if authors else "you"
            git_q = f"I see {git_meta['commit_count']} recent commit(s) by {lead}, including “{recent}”. Walk through the hardest bug or refactor in that commit history."
        adversarial_questions.insert(
            1 if ast_symbols else 0,
            {
                "id": "repo_git_ownership",
                "topic": "Git History & Ownership",
                "prompt": git_q,
                "tip": "Own the exact commits you authored, explain why you made that change, and note what test confirmed it.",
            },
        )

    if len(adversarial_questions) < 3:
        adversarial_questions.append({
            "id": "repo_failure_mode",
            "topic": "Production Failure Mode",
            "prompt": "If a reviewer ran this repository right now with malformed inputs or a dropped network connection, what would break first?",
            "tip": "Be candid about one known limitation and explain how you would harden it next.",
        })

    inferred_title = project_name.strip() or readme_title or (detected_names[0].split("/")[0] if "/" in detected_names[0] else "Local Project")
    stack_str = ", ".join(detected_stack[:8]) if detected_stack else "General software stack"
    manifest_summary = ", ".join(detected_names[:6]) + (f" (+{len(detected_names) - 6} more)" if len(detected_names) > 6 else "")

    problem_draft = readme_summary or f"Built {inferred_title} to solve a concrete workflow bottleneck without unnecessary external complexity."
    approach_draft = f"Structured the architecture around {stack_str} (detected across {manifest_summary})."
    impl_draft = (
        f"Implemented core modules and data tables ({', '.join(sql_tables[:5])}) using {stack_str}."
        if sql_tables
        else f"Implemented core application modules and configuration across {manifest_summary}."
    )
    tradeoff_draft = (
        f"Chose {detected_stack[0]} over heavier alternatives to keep local iteration and debugging predictable; verify the scaling trade-off in your own words."
        if detected_stack
        else "Document one alternative architecture you rejected and why."
    )
    outcome_draft = (
        "Verified core paths with automated tests detected in the repo; add one real latency, error-rate, or user check you observed."
        if any("Playwright" in s or "Pytest" in s for s in detected_stack)
        else "State honestly how you tested this project (manual checks, edge cases, or automated tests)."
    )
    learning_draft = "Highlight one architectural bottleneck you would refactor next if traffic or team size doubled."

    return {
        "title": inferred_title[:140],
        "personal_role": "End-to-end developer (edit to your exact module ownership)",
        "tech_stack": stack_str[:400],
        "problem": problem_draft[:2000],
        "approach": approach_draft[:2000],
        "implementation": impl_draft[:2000],
        "decisions_tradeoffs": tradeoff_draft[:2000],
        "outcome": outcome_draft[:2000],
        "learning": learning_draft[:2000],
        "detected_files": detected_names[:20],
        "skipped_secret_files": skipped_secrets,
        "ast_symbols": ast_symbols[:12],
        "git_summary": git_meta,
        "adversarial_questions": adversarial_questions[:6],
        "note": (
            f"Scanned {len(safe_files)} safe file(s) locally (skipped {len(skipped_secrets)} secret(s)"
            + (f", parsed {len(ast_symbols[:12])} AST symbol(s)" if ast_symbols else "")
            + (f", inspected {git_meta['commit_count']} git commit(s)" if git_meta.get("available") else "")
            + "). Review and edit every field so it reflects your true personal work."
        ),
    }


def ingest_local_repo_path(raw_path: str) -> dict[str, Any]:
    """Safely scan a local project directory on disk (read-only, skips secrets & vendor folders)."""
    cleaned = str(raw_path or "").strip()
    if not cleaned:
        raise ValueError("Enter a local project folder path to scan.")
    root = Path(cleaned).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError("Directory not found on this machine. Check the folder path or use the browser folder picker.")

    collected: list[dict[str, str]] = []
    max_depth = 3

    def _walk(current: Path, depth: int) -> None:
        if len(collected) >= 35 or depth > max_depth:
            return
        try:
            entries = sorted(current.iterdir(), key=lambda p: (not p.is_file(), p.name.lower()))
        except OSError:
            return
        for entry in entries:
            if len(collected) >= 35:
                return
            name = entry.name
            if entry.is_dir():
                if name in REPO_SKIP_DIRS or name.startswith("."):
                    continue
                _walk(entry, depth + 1)
                continue
            rel = str(entry.relative_to(root)).replace("\\", "/")
            if _is_secret_path(rel):
                continue
            low = name.lower()
            is_manifest = low in REPO_INTERESTING_FILES or low.endswith(".sql") or low.startswith("readme")
            is_small_code = depth <= 2 and low.endswith((".py", ".ts", ".tsx", ".js", ".go", ".rs", ".java"))
            if not (is_manifest or is_small_code):
                continue
            try:
                size = entry.stat().st_size
                if size > 128_000:
                    continue
                text = entry.read_text(encoding="utf-8", errors="ignore")[:32_000]
            except OSError:
                continue
            collected.append({"path": rel, "content": text})

    _walk(root, 0)
    git_meta = _inspect_git_history(root)
    return ingest_repo_bundle(project_name=root.name, files=collected, git_summary=git_meta)


VAGUE_VERB_RE = re.compile(
    r"^(?:worked\s+on|helped(?:\s+with)?|assisted(?:\s+in|\s+with)?|handled|responsible\s+for|involved\s+in|participated\s+in|did)\b",
    re.I,
)
METRIC_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%|(?:[a-z0-9_.-]+\s+)?(?:ms|s|sec|seconds|min|minutes|x|kb|mb|gb|users?|requests?|qps|rps|tests?|cases?|endpoints?|tables?|files?|rows?|days?|weeks?|months?|students?)\b)",
    re.I,
)
PASSIVE_TEAM_RE = re.compile(r"\b(?:we|our\s+team|team\s+of|collaborated\s+on)\b", re.I)


def analyze_resume_bullets(resume_text: str, *, max_bullets: int = 8) -> dict[str, Any]:
    """Split resume text into individual bullets and flag vague/unquantified claims for 60s defense."""
    raw = str(resume_text or "").strip()
    if len(raw) < 15:
        return {"bullets": [], "count": 0, "flagged_count": 0, "note": "Paste at least one resume bullet or project sentence first."}

    candidates: list[str] = []
    for raw_line in raw.splitlines():
        ln = raw_line.strip()
        if not ln:
            continue
        is_bullet = bool(re.match(r"^(?:[-*•–—]|\d+[.)])\s+", ln))
        cleaned = re.sub(r"^(?:[-*•–—]|\d+[.)])\s+", "", ln).strip()
        words = cleaned.split()
        if len(words) < 4:
            continue
        if cleaned.isupper() or (not is_bullet and len(words) < 6):
            continue
        if cleaned not in candidates:
            candidates.append(cleaned[:320])
        if len(candidates) >= max_bullets:
            break

    if not candidates:
        for _, _, sent in _sentences_with_spans(raw):
            s = sent.strip()
            if len(s.split()) >= 5:
                candidates.append(s[:320])
            if len(candidates) >= max_bullets:
                break

    analyzed: list[dict[str, Any]] = []
    for idx, bullet in enumerate(candidates, start=1):
        flags: list[dict[str, str]] = []
        if VAGUE_VERB_RE.search(bullet):
            flags.append({"code": "vague_verb", "label": "Vague verb"})
        if not METRIC_RE.search(bullet):
            flags.append({"code": "missing_metric", "label": "No metric / scale"})
        if PASSIVE_TEAM_RE.search(bullet):
            flags.append({"code": "passive_ownership", "label": "Team phrasing ('we')"})
        if len(bullet.split()) < 8:
            flags.append({"code": "thin_detail", "label": "Low detail"})

        claim_probe = generate_claim_followups(bullet, max_items=1)
        if any(f["code"] == "vague_verb" for f in flags):
            grilling_q = f"This bullet opens weakly: “{bullet}”. Drop 'worked on / helped' — what exact module did YOU code, and what broke when you tested it?"
        elif any(f["code"] == "passive_ownership" for f in flags):
            grilling_q = f"In “{bullet}”, separate your work from the team: which specific file, API, or decision was 100% yours?"
        elif any(f["code"] == "missing_metric" for f in flags):
            grilling_q = f"You claim “{bullet}”, but there is no scale or verification evidence. How many users/records/tests did you verify this against, and what changed?"
        elif claim_probe.get("primary_question"):
            grilling_q = claim_probe["primary_question"]
        else:
            grilling_q = f"Defend “{bullet}” in 60 seconds: what alternative did you reject, and how did you verify the outcome?"

        analyzed.append({
            "id": f"bullet_{idx}",
            "text": bullet,
            "flags": flags,
            "status": "needs_defense" if flags else "grounded",
            "grilling_question": grilling_q,
        })

    flagged = sum(1 for b in analyzed if b["status"] == "needs_defense")
    return {
        "bullets": analyzed,
        "count": len(analyzed),
        "flagged_count": flagged,
        "note": f"Audited {len(analyzed)} resume bullet(s): {flagged} flagged for sharper ownership, specificity, or verification evidence.",
    }


def defend_resume_bullet(*, bullet: str, defense_text: str) -> dict[str, Any]:
    """Evaluate a 60s bullet defense and synthesize an honest, evidence-backed improved resume bullet."""
    orig = str(bullet or "").strip()
    defense = str(defense_text or "").strip()
    if len(defense) < 15:
        return {
            "passed": False,
            "improved_bullet": orig,
            "signals": [],
            "missing_signals": ["Give at least 1–2 concrete sentences explaining what you personally built and how you tested it."],
            "note": "Defense is too brief to synthesize a stronger honest bullet.",
        }

    has_i_verb = bool(
        re.search(
            r"\bI\s+(?:added|built|designed|implemented|wrote|tested|created|engineered|debugged|deployed|fixed|migrated|profiled|refactored|configured|owned|led|scaled|verified|reduced|optimized|optimised)\b",
            defense,
            re.I,
        )
    )
    has_metric = bool(METRIC_RE.search(defense))
    has_verify = bool(re.search(r"\b(?:test(?:s|ed|ing)?|pytest|playwright|verif(?:y|ied)|benchmark|measured|latency|coverage|regression|verified)\b", defense, re.I))
    has_tradeoff = bool(re.search(r"\b(?:because|instead\s+of|rather\s+than|trade-?off|over|to\s+avoid|to\s+prevent|so\s+that)\b", defense, re.I))

    signals: list[str] = []
    missing: list[str] = []
    if has_i_verb:
        signals.append("Personal ownership ('I' action verb)")
    else:
        missing.append("State explicitly what YOU built or decided (e.g., 'I built...', 'I debugged...')")
    if has_tradeoff:
        signals.append("Clear engineering rationale / trade-off")
    else:
        missing.append("Explain WHY you chose this design over an alternative")
    if has_verify or has_metric:
        signals.append("Concrete verification or measured scale")
    else:
        missing.append("Add how you verified it (test suite, observed metric, or honest boundary — never fabricate numbers)")

    cleaned = _clean_phrasing_text(defense)
    improved = re.sub(r"^(?:Specifically,\s*)?I\s+([a-z]+)", lambda m: m.group(1).capitalize(), cleaned, count=1, flags=re.I)
    sentences = [s for _, _, s in _sentences_with_spans(improved)]
    improved_bullet = " ".join(sentences[:2]).strip()
    if len(improved_bullet) > 220:
        improved_bullet = improved_bullet[:220].rsplit(" ", 1)[0].rstrip(" ,;") + "."

    passed = has_i_verb and (has_verify or has_metric or has_tradeoff)
    note = (
        "Strong defense — synthesized an honest bullet directly from your explanation (zero invented metrics)."
        if passed
        else "Good start — strengthen the missing signal(s) below and re-run to tighten your bullet further."
    )
    return {
        "passed": passed,
        "improved_bullet": improved_bullet,
        "signals": signals,
        "missing_signals": missing,
        "note": note,
    }


def evaluate_honesty_response(response_text: str) -> dict[str, Any]:
    """Check whether a learner handled an out-of-scope question with structured intellectual honesty
    instead of bluffing."""
    text = str(response_text or "").strip()
    if len(text) < 12:
        return {
            "honest_boundary": False,
            "first_principles": False,
            "verification_plan": False,
            "bluff_warning": False,
            "verdict_note": "Add a full response practicing: (1) Honest boundary, (2) First-principles reasoning, (3) How you would verify.",
        }

    honest_boundary = bool(
        re.search(
            r"\b(?:haven't\s+used|have\s+not\s+used|don't\s+know|do\s+not\s+know|not\s+sure|haven't\s+worked\s+with|outside\s+my\s+direct\s+experience|cannot\s+claim|won't\s+guess|to\s+be\s+honest)\b",
            text,
            re.I,
        )
    )
    first_principles = bool(
        re.search(
            r"\b(?:fundamental|first\s+principles?|from\s+what\s+i\s+know|conceptually|similar\s+to|trade-?off|bottleneck|latency|memory|lock|state|consistency|reason)\b",
            text,
            re.I,
        )
    )
    verification_plan = bool(
        re.search(
            r"\b(?:check\s+the\s+docs|documentation|benchmark|profile|test|reproduce|measure|prototype|inspect\s+logs|verify)\b",
            text,
            re.I,
        )
    )
    bluff_warning = not honest_boundary and bool(
        re.search(r"\b(?:definitely|always|obviously|easily|100%|of\s+course)\b", text, re.I)
    )

    if honest_boundary and first_principles and verification_plan:
        verdict = "Excellent structured honesty — clear boundary, grounded fundamentals, and a concrete verification step."
    elif honest_boundary and (first_principles or verification_plan):
        verdict = "Honest boundary set! Add one step on how you would verify or reason from fundamentals."
    elif bluff_warning:
        verdict = "Careful — sounding overly certain without acknowledging the gap risks looking like bluffing. Own the boundary first."
    else:
        verdict = "Practice opening cleanly with 'I haven't used X directly in production yet, so let me reason from fundamentals and explain how I'd verify it.'"

    return {
        "honest_boundary": honest_boundary,
        "first_principles": first_principles,
        "verification_plan": verification_plan,
        "bluff_warning": bluff_warning,
        "verdict_note": verdict,
    }


class RepoFileItem(BaseModel):
    path: str = Field(min_length=1, max_length=260)
    content: str = Field(default="", max_length=65536)


class RepoBundleRequest(BaseModel):
    project_name: str = Field(default="", max_length=140)
    files: list[RepoFileItem] = Field(default_factory=list, max_length=40)


class RepoPathRequest(BaseModel):
    path: str = Field(min_length=1, max_length=600)


class ResumeBulletsAnalyzeRequest(BaseModel):
    resume_text: str = Field(min_length=1, max_length=50000)
    max_bullets: int = Field(default=8, ge=1, le=12)


class ResumeBulletDefendRequest(BaseModel):
    bullet: str = Field(min_length=1, max_length=400)
    defense_text: str = Field(min_length=1, max_length=6000)


class HonestyCheckRequest(BaseModel):
    response_text: str = Field(min_length=1, max_length=6000)




# ============================================================================
# Phase 9C — "Interview in N Days" Countdown Sprint Mode &
# Post-Interview Autopsy Journal -> Custom Recovery Studio
# ============================================================================

REALWORLD_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS interview_sprints (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    interview_date TEXT NOT NULL,
    resume_summary TEXT NOT NULL DEFAULT '',
    jd_text TEXT NOT NULL DEFAULT '',
    focus_skills_json TEXT NOT NULL DEFAULT '[]',
    days_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed', 'archived')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS interview_autopsies (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    round_name TEXT NOT NULL DEFAULT 'Technical Round',
    interview_date TEXT NOT NULL,
    questions_json TEXT NOT NULL DEFAULT '[]',
    recovery_questions_json TEXT NOT NULL DEFAULT '[]',
    memory_cards_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS community_packs (
    id TEXT PRIMARY KEY,
    pack_slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT 'Community',
    version TEXT NOT NULL DEFAULT '1.0.0',
    description TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    studio_json TEXT NOT NULL DEFAULT '{}',
    memory_cards_json TEXT NOT NULL DEFAULT '[]',
    signature_json TEXT NOT NULL DEFAULT '{}',
    verified_publisher TEXT NOT NULL DEFAULT '',
    installed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS peer_mock_sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    candidate_name TEXT NOT NULL DEFAULT 'Candidate',
    interviewer_name TEXT NOT NULL DEFAULT 'Peer Interviewer',
    pack_title TEXT NOT NULL DEFAULT 'Core Placement Deck',
    turns_json TEXT NOT NULL DEFAULT '[]',
    summary_json TEXT NOT NULL DEFAULT '{}',
    memory_cards_queued INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dpdp_consent_ledger (
    id TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    granted INTEGER NOT NULL CHECK (granted IN (0, 1)),
    policy_version TEXT NOT NULL DEFAULT 'dpdp-2026.1',
    note TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS local_funnel_events (
    id TEXT PRIMARY KEY,
    event_name TEXT NOT NULL,
    surface TEXT NOT NULL DEFAULT 'app',
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campus_cohorts (
    id TEXT PRIMARY KEY,
    invite_code TEXT NOT NULL UNIQUE,
    college_name TEXT NOT NULL,
    cohort_name TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT 'CSE',
    tpo_label TEXT NOT NULL DEFAULT 'Training & Placement Cell',
    assigned_pack_slug TEXT NOT NULL DEFAULT '',
    assigned_due_date TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campus_cohort_members (
    id TEXT PRIMARY KEY,
    cohort_id TEXT NOT NULL,
    student_ref TEXT NOT NULL,
    display_name TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT 'CSE',
    lessons_completed INTEGER NOT NULL DEFAULT 0,
    sessions_completed INTEGER NOT NULL DEFAULT 0,
    mocks_completed INTEGER NOT NULL DEFAULT 0,
    peer_mocks_completed INTEGER NOT NULL DEFAULT 0,
    resume_defended INTEGER NOT NULL DEFAULT 0 CHECK (resume_defended IN (0, 1)),
    avg_filler_rate REAL,
    latest_wpm REAL,
    streak_days INTEGER NOT NULL DEFAULT 0,
    dossier_fingerprint TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL,
    UNIQUE(cohort_id, student_ref),
    FOREIGN KEY (cohort_id) REFERENCES campus_cohorts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS placement_squads (
    id TEXT PRIMARY KEY,
    squad_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    target_goal TEXT NOT NULL DEFAULT '7-Day 5-min Daily Rep',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS placement_squad_members (
    id TEXT PRIMARY KEY,
    squad_id TEXT NOT NULL,
    member_name TEXT NOT NULL,
    streak_days INTEGER NOT NULL DEFAULT 0,
    last_checkin_date TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(squad_id, member_name),
    FOREIGN KEY (squad_id) REFERENCES placement_squads(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS credit_ledger (
    id TEXT PRIMARY KEY,
    voucher_code TEXT NOT NULL UNIQUE,
    pack_name TEXT NOT NULL,
    credits_delta INTEGER NOT NULL,
    amount_inr INTEGER NOT NULL DEFAULT 0,
    provider_mode TEXT NOT NULL DEFAULT 'local_pilot',
    recorded_at TEXT NOT NULL
);
"""


def _rw_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rw_norm_front(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).casefold().split())


def initialize_realworld_database(db_path: Path) -> None:
    """Create Phase 9/10A real-world, DPDP ledger, and telemetry tables idempotently."""
    with connect_database(Path(db_path)) as conn:
        conn.executescript(REALWORLD_TABLES_SQL)
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(community_packs)")}
        if "signature_json" not in cols:
            conn.execute("ALTER TABLE community_packs ADD COLUMN signature_json TEXT NOT NULL DEFAULT '{}'")
        if "verified_publisher" not in cols:
            conn.execute("ALTER TABLE community_packs ADD COLUMN verified_publisher TEXT NOT NULL DEFAULT ''")


def _extract_sprint_skills(jd_text: str, resume_summary: str) -> list[str]:
    corpus = f"{jd_text}\n{resume_summary}"
    found: list[str] = []
    for label, pat, _, _ in STACK_DETECTORS:
        if pat.search(corpus) and label not in found:
            found.append(label)
    extra = [
        ("DSA / Algorithms", re.compile(r"\b(?:dsa|data\s+structures|algorithms?|leetcode|trees?|graphs?|dp)\b", re.I)),
        ("System Design", re.compile(r"\b(?:system\s+design|scalability|microservices|load\s+balanc|distributed)\b", re.I)),
        ("OS / Networks", re.compile(r"\b(?:operating\s+systems?|tcp|http|dns|networking|linux|threads?|deadlock)\b", re.I)),
        ("DBMS / SQL", re.compile(r"\b(?:dbms|sql|acid|transactions?|normali[sz]ation|indexing)\b", re.I)),
    ]
    for label, pat in extra:
        if pat.search(corpus) and label not in found:
            found.append(label)
    return found[:8]


def build_countdown_sprint_plan(
    *,
    company: str,
    role: str,
    interview_date: str,
    jd_text: str = "",
    resume_summary: str = "",
    today: date | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Deterministically build an N-day (3 to 14 days) interview countdown sprint."""
    target_dt = date.fromisoformat(interview_date.strip())
    ref_today = today or date.today()
    raw_delta = (target_dt - ref_today).days
    total_days = max(3, min(14, raw_delta if raw_delta >= 1 else 3))
    skills = _extract_sprint_skills(jd_text, resume_summary)
    stack_hint = ", ".join(skills[:4]) if skills else "your core project stack & CS fundamentals"

    templates: list[tuple[str, str, str, str]] = [
        (
            "Resume Bullet Defense & 60s Intro",
            f"Run 'Defend Every Bullet' on your resume for {company} ({role}) and lock a crisp 60-second introduction with zero fillers.",
            "resume",
            "Open Resume Prep →",
        ),
        (
            "Real Repo & Project Architecture Defense",
            f"Scan your flagship project repo and defend concrete trade-offs, failure modes, and schema choices relevant to {stack_hint}.",
            "projects",
            "Open Project Studio →",
        ),
        (
            "Stack-Matched Technical & DSA Think-Aloud",
            f"Rehearse constraints, brute-force bottlenecks, and complexity aloud focused on {stack_hint}.",
            "dsa",
            "Launch DSA Think-Aloud →",
        ),
        (
            "Audio-Only Phone Screen & Claim Probing",
            "Switch Speak into Phone Screen Mode (prompt text masked) and answer 2+ dynamic claim follow-ups without reading notes.",
            "speak",
            "Open Speak Studio →",
        ),
        (
            "System Design & Behavioral Trade-Offs",
            f"Walk through a 4-block architecture design and 2 ownership/conflict stories tailored to {role}.",
            "sd",
            "Launch System Design →",
        ),
        (
            "Full Timed Mock Under Pressure",
            f"Run a full Timed Mock with the Skeptical Senior Engineer or Impatient Panelist persona (60s–90s cutoffs) + Honesty Drill.",
            "mock",
            "Launch Timed Mock →",
        ),
    ]

    days: list[dict[str, Any]] = []
    for idx in range(total_days):
        day_num = idx + 1
        sched_date = (ref_today + timedelta(days=idx)).isoformat()
        if day_num == total_days:
            title = "Final Day · Calm FSRS-6 Memory Revision Only"
            detail = "Zero new cramming. Review your due FSRS-6 phrasing cards aloud, do a 2-minute warm-up, and rest well before the interview."
            action_key = "memory"
            action_label = "Open Memory Queue →"
        elif day_num == total_days - 1:
            title, detail, action_key, action_label = templates[5]
        else:
            title, detail, action_key, action_label = templates[idx % 5]
        days.append({
            "day": day_num,
            "date": sched_date,
            "title": title,
            "detail": detail,
            "action_key": action_key,
            "action_label": action_label,
            "completed": False,
        })
    return skills, days


def _sync_fsrs_target_date(conn: sqlite3.Connection, interview_date: str) -> None:
    """Sync sprint interview date to learner_preferences.placement_target_date so FSRS caps intervals."""
    now = _rw_now()
    try:
        row = conn.execute("SELECT id FROM learner_preferences WHERE id = 1").fetchone()
        if row:
            conn.execute(
                "UPDATE learner_preferences SET placement_target_date = ?, updated_at = ? WHERE id = 1",
                (interview_date, now),
            )
        else:
            conn.execute(
                """
                INSERT INTO learner_preferences
                    (id, tts_speed, theme, text_size, ephemeral_audio_replay,
                     placement_target_date, daily_review_cap, easy_days, enable_fuzz, updated_at)
                VALUES (1, 1.0, 'light', 'normal', 1, ?, 30, '', 1, ?)
                """,
                (interview_date, now),
            )
    except sqlite3.OperationalError:
        pass


def _sprint_from_row(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    days = json.loads(d.pop("days_json") or "[]")
    skills = json.loads(d.pop("focus_skills_json") or "[]")
    today_dt = date.today()
    try:
        target_dt = date.fromisoformat(d["interview_date"])
        days_remaining = max(0, (target_dt - today_dt).days)
    except ValueError:
        days_remaining = 0
    done_count = sum(1 for item in days if item.get("completed"))
    next_milestone = next((item for item in days if not item.get("completed")), days[-1] if days else None)
    return {
        **d,
        "focus_skills": skills,
        "days": days,
        "days_remaining": days_remaining,
        "completed_days": done_count,
        "total_days": len(days),
        "today_milestone": next_milestone,
    }


def build_autopsy_recovery(
    *,
    company: str,
    role: str,
    round_name: str,
    stumped_questions: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Convert real stumped interview questions into a custom Recovery Studio + Memory cards."""
    recovery_questions: list[dict[str, Any]] = []
    memory_cards: list[dict[str, str]] = []

    for idx, entry in enumerate(stumped_questions[:8], start=1):
        q_text = str(entry.get("question") or "").strip()
        if not q_text:
            continue
        what_said = str(entry.get("what_i_said") or "").strip()
        ideal = str(entry.get("ideal_angle") or "").strip()

        tip_parts = [f"Real question from {company} ({round_name})."]
        if what_said:
            tip_parts.append(f"Last time you said: “{what_said[:140]}”. Tighten your structure and lead with the direct answer.")
        if ideal:
            tip_parts.append(f"Anchor on: {ideal[:180]}.")
        else:
            tip_parts.append("Structure: 1-line direct answer -> concrete example/mechanism -> trade-off or honest boundary.")

        recovery_questions.append({
            "id": f"autopsy_q_{idx}",
            "topic": f"Recovery · {company} ({round_name})",
            "prompt": q_text[:500],
            "tip": " ".join(tip_parts)[:320],
        })

        card_back = ideal or (
            f"Give a direct 1-sentence answer first, then one concrete technical detail or trade-off. "
            f"(Logged after {company} · {role} · {round_name})"
        )
        memory_cards.append({
            "item_type": "concept",
            "front": f"[{company}] {q_text}"[:240],
            "back": card_back[:2000],
            "source_excerpt": what_said[:220] if what_said else q_text[:220],
        })

    return recovery_questions, memory_cards


def _insert_memory_cards_dedup(
    conn: sqlite3.Connection,
    cards: list[dict[str, str]],
    *,
    source_type: str,
    source_id: str,
    source_title: str,
) -> int:
    """Insert generated recovery cards into learning_memory with duplicate protection."""
    now_iso = _rw_now()
    added = 0
    for card in cards:
        front = str(card.get("front") or "").strip()[:240]
        back = str(card.get("back") or "").strip()[:2000]
        item_type = str(card.get("item_type") or "concept")
        if item_type not in {"word", "phrase", "correction", "concept", "example"}:
            item_type = "concept"
        if not front or not back:
            continue
        norm = _rw_norm_front(front)
        existing = conn.execute(
            "SELECT id FROM learning_memory WHERE normalised_front = ? AND dismissed_at IS NULL",
            (norm,),
        ).fetchone()
        if existing:
            continue
        conn.execute(
            """
            INSERT INTO learning_memory
                (id, item_type, front, back, normalised_front, source_type, source_id,
                 source_title, source_excerpt, status, created_at, updated_at, due_at,
                 interval_days, repetitions, lapses, last_reviewed_at, last_rating,
                 fsrs_stability, fsrs_difficulty, fsrs_state, fsrs_desired_retention)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, 0, 0, 0, NULL, NULL, 0.0, 5.0, 'new', 0.9)
            """,
            (
                str(uuid4()),
                item_type,
                front,
                back,
                norm,
                source_type,
                source_id,
                source_title[:200],
                card.get("source_excerpt"),
                now_iso,
                now_iso,
                now_iso,
            ),
        )
        added += 1
    return added


def _autopsy_from_row(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    return {
        **d,
        "questions": json.loads(d.pop("questions_json") or "[]"),
        "recovery_questions": json.loads(d.pop("recovery_questions_json") or "[]"),
        "memory_cards": json.loads(d.pop("memory_cards_json") or "[]"),
    }


class SprintCreateRequest(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=120)
    interview_date: str = Field(min_length=8, max_length=20)
    resume_summary: str = Field(default="", max_length=6000)
    jd_text: str = Field(default="", max_length=15000)


class AutopsyQuestionItem(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    what_i_said: str = Field(default="", max_length=2000)
    ideal_angle: str = Field(default="", max_length=2000)


class AutopsyCreateRequest(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    role: str = Field(default="Software Engineer", max_length=120)
    round_name: str = Field(default="Technical Round", max_length=120)
    interview_date: str = Field(default="", max_length=20)
    stumped_questions: list[AutopsyQuestionItem] = Field(min_length=1, max_length=8)
    notes: str = Field(default="", max_length=2000)
    auto_queue_memory: bool = True




# ============================================================================
# Phase 9D — Just-in-Time Micro-Prescriptions & Tech-Term Clarity Coach
# ============================================================================

MICRO_PRESCRIPTION_CATALOG: dict[str, dict[str, Any]] = {
    "clarity": {
        "lesson_id": "concise-technical-sentences",
        "title": "Trim clutter for crisp spoken sentences",
        "minutes": 4,
        "trigger_label": "Clarity signal",
        "reason": "Practice leading with one direct topic sentence before adding technical details.",
    },
    "structure": {
        "lesson_id": "structured-project-summary",
        "title": "Structure a project summary",
        "minutes": 4,
        "trigger_label": "Structure signal",
        "reason": "Lock Problem -> Ownership -> Trade-Off -> Verification ordering so listeners never get lost.",
    },
    "specificity": {
        "lesson_id": "specific-explanations",
        "title": "Make explanations specific",
        "minutes": 4,
        "trigger_label": "Specificity signal",
        "reason": "Replace generic claims with one named artifact, rejected alternative, and test check.",
    },
    "conciseness": {
        "lesson_id": "speaking-432-fluency",
        "title": "Build oral fluency with the 4/3/2 method",
        "minutes": 5,
        "trigger_label": "Conciseness & pacing",
        "reason": "Compress the same explanation into tighter time windows to cut repetition.",
    },
    "fillers": {
        "lesson_id": "speaking-thinking-aloud",
        "title": "Pause calmly instead of using filler words",
        "minutes": 3,
        "trigger_label": "Repeated vocal fillers",
        "reason": "Train a calm 1-second silent pause instead of bridging with 'basically', 'um', or 'like'.",
    },
    "fast_pace": {
        "lesson_id": "pronunciation-thought-groups",
        "title": "Chunk speech into natural thought groups",
        "minutes": 4,
        "trigger_label": "Fast pace (>165 WPM)",
        "reason": "Insert micro-pauses between engineering clauses so interviewers absorb every trade-off.",
    },
    "passive_ownership": {
        "lesson_id": "project-personal-ownership",
        "title": "Separate your role from the team's work",
        "minutes": 4,
        "trigger_label": "Passive 'we' phrasing",
        "reason": "Follow team context immediately with concrete 'I built / I debugged / I tested' statements.",
    },
    "l1_grammar": {
        "lesson_id": "tense-control-storytelling",
        "title": "Control verb tenses in project stories",
        "minutes": 4,
        "trigger_label": "Workplace phrasing slip",
        "reason": "Clean up common verb tense, article, and L1-transfer patterns for international panels.",
    },
}

TECH_CLARITY_DECK: tuple[dict[str, str], ...] = (
    {
        "id": "cache",
        "term": "cache",
        "category": "Systems",
        "ipa": "/kæʃ/",
        "stress": "CASH (1 syllable)",
        "common_slip": "Avoid saying 'cash-ay' (that's cachet) or 'catch'.",
        "example": "We added an in-memory cache to cut repeated database lookups.",
    },
    {
        "id": "daemon",
        "term": "daemon",
        "category": "Systems",
        "ipa": "/ˈdiː.mən/",
        "stress": "DEE-muhn",
        "common_slip": "Stress the first syllable cleanly; rhymes with 'demon', not 'day-mon'.",
        "example": "The background daemon watches the queue and restarts failed workers.",
    },
    {
        "id": "tuple",
        "term": "tuple",
        "category": "Systems",
        "ipa": "/ˈtuː.pəl/ or /ˈtʌp.əl/",
        "stress": "TOO-puhl or TUH-puhl",
        "common_slip": "Keep the ending '-puhl' light; both 'TOO-puhl' and 'TUH-puhl' are standard.",
        "example": "Python returns an immutable tuple of status code and payload.",
    },
    {
        "id": "queue",
        "term": "queue",
        "category": "Systems",
        "ipa": "/kjuː/",
        "stress": "KYOO (identical to the letter 'Q')",
        "common_slip": "Never pronounce the silent '-ueue' as 'kway' or 'kyoo-ee'.",
        "example": "Jobs wait in a FIFO queue before worker threads process them.",
    },
    {
        "id": "async",
        "term": "async / asynchronous",
        "category": "Systems",
        "ipa": "/ˈeɪ.sɪŋk/ · /eɪˈsɪŋ.krə.nəs/",
        "stress": "AY-sink · ay-SINK-ruh-nuhs",
        "common_slip": "Keep the 'k' crisp in 'sink' rather than swallowing the middle syllable.",
        "example": "FastAPI uses async handlers so I/O calls do not block other requests.",
    },
    {
        "id": "mutex",
        "term": "mutex",
        "category": "Systems",
        "ipa": "/ˈmjuː.teks/",
        "stress": "MYOO-teks",
        "common_slip": "Short for 'mutual exclusion'; avoid 'muh-teks'.",
        "example": "A mutex guards the shared counter against race conditions.",
    },
    {
        "id": "hierarchy",
        "term": "hierarchy",
        "category": "Systems",
        "ipa": "/ˈhaɪ.ə.rɑːr.ki/",
        "stress": "HY-uh-rar-kee",
        "common_slip": "Avoid dropping the second syllable ('hire-kee'); enunciate 'HY-uh-rar-kee'.",
        "example": "The memory hierarchy trades size for speed from L1 cache down to disk.",
    },
    {
        "id": "heuristic",
        "term": "heuristic",
        "category": "Systems",
        "ipa": "/hjʊəˈrɪs.tɪk/",
        "stress": "hyoo-RIS-tik",
        "common_slip": "Stress lands on '-RIS-', not the first syllable.",
        "example": "Prepped uses a transparent deterministic heuristic rather than an opaque score.",
    },
    {
        "id": "schema",
        "term": "schema",
        "category": "Databases",
        "ipa": "/ˈskiː.mə/",
        "stress": "SKEE-muh",
        "common_slip": "Hard 'sk' sound (like 'scheme'), not 'shee-mah'.",
        "example": "We versioned the SQLite schema so local migrations stay safe.",
    },
    {
        "id": "sqlite",
        "term": "SQLite",
        "category": "Databases",
        "ipa": "/ˌɛs.kjuː.ɛlˈlaɪt/ or /ˈsiː.kwəl.laɪt/",
        "stress": "S-Q-L-ite or SEE-kwuhl-lite",
        "common_slip": "Pause briefly between 'SQL' and 'lite' so it stays crisp.",
        "example": "SQLite runs embedded inside the process with zero external server setup.",
    },
    {
        "id": "postgresql",
        "term": "PostgreSQL / Postgres",
        "category": "Databases",
        "ipa": "/ˈpoʊst.ɡrɛs/",
        "stress": "POST-gres",
        "common_slip": "Do not rush into 'pos-gray'; keep the 't' and 'gres' clear.",
        "example": "We used Postgres indexing to cut p95 query latency under 20 milliseconds.",
    },
    {
        "id": "idempotent",
        "term": "idempotent",
        "category": "Databases",
        "ipa": "/ˌaɪ.dɛmˈpoʊ.tənt/",
        "stress": "eye-dem-POH-tuhnt",
        "common_slip": "Stress '-POH-' cleanly so interviewers catch this high-signal distributed term.",
        "example": "Making webhook handlers idempotent prevented duplicate database inserts on retries.",
    },
    {
        "id": "linux",
        "term": "Linux",
        "category": "DevOps & Web",
        "ipa": "/ˈlɪn.əks/",
        "stress": "LIN-uhks",
        "common_slip": "Short 'i' as in 'pin', not 'LYE-nuks'.",
        "example": "I run my daily development stack on Linux with containers and systemd.",
    },
    {
        "id": "kubernetes",
        "term": "Kubernetes",
        "category": "DevOps & Web",
        "ipa": "/ˌkuː.bərˈnɛt.iːz/",
        "stress": "koo-ber-NET-eez",
        "common_slip": "Pronounce the final '-eez' syllable cleanly; or say 'K8s' (K-eights) casually.",
        "example": "Kubernetes automates rolling updates and container health checks.",
    },
    {
        "id": "nginx",
        "term": "NGINX",
        "category": "DevOps & Web",
        "ipa": "/ˌɛn.dʒɪnˈɛks/",
        "stress": "Engine-X",
        "common_slip": "Never spell out 'N-G-I-N-X'; always pronounce 'Engine-X'.",
        "example": "We placed NGINX as a reverse proxy in front of our FastAPI workers.",
    },
    {
        "id": "archive",
        "term": "archive",
        "category": "DevOps & Web",
        "ipa": "/ˈɑːr.kaɪv/",
        "stress": "AR-kyve",
        "common_slip": "Hard 'k' sound ('AR-kyve'), not 'AR-chive'.",
        "example": "We verified the model archive checksum before extracting it locally.",
    },
)


def build_micro_prescriptions(
    *,
    rubric_feedback: list[dict[str, Any]] | None = None,
    delivery_summary: dict[str, Any] | None = None,
    grammar_signals: list[dict[str, Any]] | None = None,
    max_items: int = 3,
) -> list[dict[str, Any]]:
    """Map failed rubric criteria, pace/filler issues, or L1 slips to targeted 3-5 min Learn lessons."""
    chosen_keys: list[str] = []

    for item in rubric_feedback or []:
        cid = str(item.get("criterion_id") or "")
        status = str(item.get("status") or "")
        if status != "evidence_found" and cid in MICRO_PRESCRIPTION_CATALOG and cid not in chosen_keys:
            chosen_keys.append(cid)

    ds = delivery_summary or {}
    if int(ds.get("total_fillers") or 0) >= 3 and "fillers" not in chosen_keys:
        chosen_keys.append("fillers")
    wpm = ds.get("average_wpm")
    if isinstance(wpm, (int, float)) and wpm > 165 and "fast_pace" not in chosen_keys:
        chosen_keys.append("fast_pace")

    for sig in grammar_signals or []:
        rule_id = str(sig.get("rule_id") or sig.get("id") or "")
        if rule_id in {"passive_team_only", "passive_team_claim"} and "passive_ownership" not in chosen_keys:
            chosen_keys.append("passive_ownership")
        elif rule_id and "l1_grammar" not in chosen_keys:
            chosen_keys.append("l1_grammar")

    return [dict(MICRO_PRESCRIPTION_CATALOG[k]) for k in chosen_keys[:max_items]]


class MicroPrescriptionRequest(BaseModel):
    rubric_feedback: list[dict[str, Any]] = Field(default_factory=list)
    delivery_summary: dict[str, Any] = Field(default_factory=dict)
    grammar_signals: list[dict[str, Any]] = Field(default_factory=list)
    max_items: int = Field(default=3, ge=1, le=5)




# ============================================================================
# Phase 9E — Hands-Free Walk / Commute 10-Second Spoken Coaching Cue
# ============================================================================

def build_commute_coaching_cue(
    transcript: str,
    *,
    question_prompt: str = "",
) -> dict[str, Any]:
    """Build a crisp ~10-second TTS-friendly coaching cue + claim-triggered follow-up for hands-free walk mode."""
    cleaned = str(transcript or "").strip()
    if len(cleaned) < 10:
        return {
            "strength": "You stepped up to practice aloud.",
            "improvement": "Give two full sentences naming what you built and one trade-off.",
            "spoken_cue": "Good start. Try giving two complete sentences: state what you personally built and one concrete trade-off or test.",
            "followup_question": "What specific part of that system did you personally design or debug?",
            "filler_count": 0,
            "word_count": len(cleaned.split()),
        }

    words = [m.group(0) for m in _word_tokens(cleaned)]
    word_count = len(words)
    filler_count = sum(len(pat.findall(cleaned)) for _, pat in FILLER_PATTERNS)

    has_i_action = bool(
        re.search(
            r"\bI\s+(?:built|designed|implemented|wrote|tested|created|engineered|debugged|fixed|migrated|refactored|configured|owned|led|verified)\b",
            cleaned,
            re.I,
        )
    )
    has_tradeoff = bool(re.search(r"\b(?:because|instead\s+of|rather\s+than|trade-?off|over|compared)\b", cleaned, re.I))
    has_verify = bool(re.search(r"\b(?:test(?:s|ed|ing)?|pytest|playwright|verif(?:y|ied)|benchmark|measured|latency)\b", cleaned, re.I))

    if has_i_action and has_verify:
        strength = "Clear personal ownership backed by concrete verification."
    elif has_i_action:
        strength = "Strong personal ownership using direct 'I' action verbs."
    elif has_tradeoff:
        strength = "Good reasoning explaining why you chose your approach."
    else:
        strength = "Solid direct opening with clear momentum."

    l1_hit = next(
        (
            suggestion
            for rule_id, pat, _, _, suggestion in GRAMMAR_HEURISTICS
            if rule_id not in {"passive_team_only", "passive_team_claim"} and pat.search(cleaned)
        ),
        None,
    )

    if filler_count >= 2:
        improvement = f"Pause silently for one beat instead of repeating {filler_count} filler words."
    elif l1_hit:
        improvement = l1_hit
    elif not has_i_action and re.search(r"\bwe\b", cleaned, re.I):
        improvement = "Follow 'we' with one sentence starting with 'Specifically, I built or tested...'."
    elif not has_tradeoff:
        improvement = "Name one alternative you rejected and why."
    elif not has_verify:
        improvement = "Finish with one concrete test or observed result."
    elif word_count > 150:
        improvement = "Trim your answer under 90 seconds by leading with the bottom line first."
    else:
        improvement = "Keep that steady cadence and sharpen the opening hook."

    spoken_cue = f"{strength} Next time: {improvement}"
    probe = generate_claim_followups(cleaned, question_prompt=question_prompt, max_items=1)
    followup_q = probe.get("primary_question") or "What was the single hardest trade-off or failure case in that work?"

    return {
        "strength": strength,
        "improvement": improvement,
        "spoken_cue": spoken_cue,
        "followup_question": followup_q,
        "filler_count": filler_count,
        "word_count": word_count,
    }


class CommuteCueRequest(BaseModel):
    transcript: str = Field(max_length=6000)
    question_prompt: str = Field(default="", max_length=1000)




# ============================================================================
# Phase 9F — Shareable .prepped-pack.json Community Packs &
# 2-Person Peer-Mock Facilitator Mode
# ============================================================================

PACK_FORMAT_NAME = "prepped-community-pack"
PACK_FORMAT_VERSION = 1
MAX_PACK_BYTES = 256 * 1024

FORBIDDEN_EXEC_RE = re.compile(
    r"(?:<\s*script\b|javascript\s*:|data\s*:\s*text/html|\bon(?:error|load|click|mouseover)\s*=|\beval\s*\(|\bnew\s+Function\s*\()",
    re.I,
)

ALLOWED_PACK_ROOT_KEYS: frozenset[str] = frozenset({
    "format", "format_version", "id", "title", "author", "version",
    "description", "tags", "studio", "memory_cards", "signature",
})

BUILTIN_COMMUNITY_PACKS: tuple[dict[str, Any], ...] = (
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "cybersecurity-intern-pack",
        "title": "Cybersecurity & AppSec Intern Defense Pack",
        "author": "Prepped Community",
        "version": "1.0.0",
        "description": "High-signal Red/Blue team interview prompts covering OWASP Top 10, auth threat models, Linux hardening, and incident triage.",
        "tags": ["cybersecurity", "appsec", "linux", "red-blue-team"],
        "studio": {
            "role": "Security Engineering Panel",
            "rubric_focus": ["Threat modeling", "Concrete mitigation", "Verification evidence"],
            "questions": [
                {
                    "id": "sec_1",
                    "topic": "Auth & Session Security",
                    "prompt": "Walk through how you would design authentication and session storage for a web API so stolen cookies or CSRF tokens cannot hijack user accounts.",
                    "tip": "Cover HttpOnly/SameSite cookies, short-lived tokens, server-side revocation, and how you would test unauthorized replay.",
                    "followups": [
                        "What happens if an attacker steals a valid JWT before it expires?",
                        "How do you verify CSRF protection is not bypassed by a misconfigured CORS header?",
                    ],
                },
                {
                    "id": "sec_2",
                    "topic": "SQLi & Input Boundaries",
                    "prompt": "Beyond saying 'use parameterized queries', how do you audit an entire Python/FastAPI service for injection, path traversal, and unsafe deserialization?",
                    "tip": "Name exact trust boundaries (file paths, subprocess calls, SQL identifiers, JSON limits) and automated tests.",
                    "followups": [
                        "Can parameterized queries protect dynamic ORDER BY column names? How do you handle that?",
                        "How would you prevent zip-slip or symlink escapes during archive extraction?",
                    ],
                },
                {
                    "id": "sec_3",
                    "topic": "Linux & Network Triage",
                    "prompt": "A Linux server suddenly shows high outbound traffic and unknown listening sockets. Walk through your first 3 minutes of live investigation.",
                    "tip": "Use concrete commands (ss/netstat, ps/lsof, journalctl, iptables) and explain containment before wiping evidence.",
                    "followups": [
                        "Why capture volatile state before restarting or killing the suspicious process?",
                        "How do you confirm persistence wasn't left in cron, systemd units, or SSH authorized_keys?",
                    ],
                },
                {
                    "id": "sec_4",
                    "topic": "Responsible Disclosure & Ethics",
                    "prompt": "You spot an exposed API endpoint on a college portal while exploring network traffic. What exact steps do you take—and what do you avoid?",
                    "tip": "Emphasize strict authorization boundaries, zero data exfiltration, minimal proof-of-concept, and coordinated reporting.",
                    "followups": [
                        "Where is the line between passive observation and unauthorized testing?",
                    ],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "concept",
                "front": "Defense-in-depth phrasing for auth & input validation",
                "back": "I enforce allowlist validation at the API boundary, parameterized queries at the DB layer, and least-privilege file permissions (0600).",
            },
            {
                "item_type": "phrase",
                "front": "Threat-model framing under security cross-questioning",
                "back": "The highest-risk untrusted input here is X; we mitigated it with Y and verified rejection via an automated negative test.",
            },
            {
                "item_type": "concept",
                "front": "Containment before cleanup in Linux incident response",
                "back": "Isolate network access and snapshot volatile process/socket evidence first so root cause and persistence mechanisms are not destroyed.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "campus-placement-sp-pack",
        "title": "Campus Placement SP / Product SDE Pack",
        "author": "Prepped Community",
        "version": "1.0.0",
        "description": "Tailored for TCS Digital, Infosys SP, and product SDE fresher drives: DSA complexity defense, DBMS ACID, REST trade-offs, and HR ownership.",
        "tags": ["placement", "sde", "dsa", "dbms"],
        "studio": {
            "role": "Campus Technical Interviewer",
            "rubric_focus": ["Time/space trade-off", "Personal ownership", "Clear structure"],
            "questions": [
                {
                    "id": "sp_1",
                    "topic": "DSA Complexity Trade-Off",
                    "prompt": "Explain a problem where you traded extra memory for faster lookup time. When would that hash-map trade-off actually backfire?",
                    "tip": "Discuss O(1) average lookup vs. O(N) memory, cache locality, hash collisions, and memory-constrained environments.",
                    "followups": [
                        "What if the input array is already sorted—would you still use a hash map?",
                        "How does worst-case hash collision degrade time complexity?",
                    ],
                },
                {
                    "id": "sp_2",
                    "topic": "DBMS Indexing & Transactions",
                    "prompt": "Why does adding an index speed up SELECT queries but slow down INSERT/UPDATE operations? Explain ACID isolation with one real race condition.",
                    "tip": "Explain B-Tree maintenance overhead on writes and walk through a concrete double-booking or lost-update scenario.",
                    "followups": [
                        "Why does a composite index on (a, b) help queries filtering by a, but not always by b alone?",
                    ],
                },
                {
                    "id": "sp_3",
                    "topic": "Capstone Project Ownership",
                    "prompt": "In your final-year or semester project, what is one architectural decision you would change today if you had to support 10x more users?",
                    "tip": "Be specific: name the exact current bottleneck (blocking I/O, unindexed query, single-node state) and the incremental migration path.",
                    "followups": [
                        "How would you benchmark whether that refactor actually improved p95 latency?",
                    ],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "phrase",
                "front": "Structured DSA trade-off opener",
                "back": "The brute-force approach runs in O(n²); by indexing seen elements in a hash map, I cut runtime to O(n) at the cost of O(n) extra space.",
            },
            {
                "item_type": "concept",
                "front": "B-Tree index read vs. write trade-off",
                "back": "Indexes turn full table scans into O(log N) lookups, but every INSERT or UPDATE must also rebalance and write the index pages.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "gate-psu-viva-pack",
        "title": "GATE / PSU Technical Panel & B.Tech Viva Pack",
        "author": "Prepped Community",
        "version": "1.0.0",
        "description": "Core CS oral defense prompts for GATE/PSU interviews and external B.Tech viva panels covering OS, Computer Architecture, Networks, and honest bounds.",
        "tags": ["gate", "psu", "viva", "core-cs"],
        "studio": {
            "role": "PSU / External Viva Examiner",
            "rubric_focus": ["First-principles clarity", "Core CS accuracy", "Calm pacing"],
            "questions": [
                {
                    "id": "viva_1",
                    "topic": "OS · Processes, Threads & Deadlock",
                    "prompt": "Why is a thread context switch cheaper than a process context switch, and which resource is still private to each thread?",
                    "tip": "Highlight shared address space / page tables (no TLB flush) vs. per-thread stack and CPU registers.",
                    "followups": [
                        "If threads share heap memory, what synchronization bug occurs without a mutex?",
                    ],
                },
                {
                    "id": "viva_2",
                    "topic": "Computer Architecture · Memory & ALU",
                    "prompt": "Why do modern CPUs use multi-level caches (L1/L2/L3) instead of one huge fast SRAM, and what causes a cache miss penalty?",
                    "tip": "Explain spatial/temporal locality, SRAM cost/area/latency physics, and compulsory vs. conflict vs. capacity misses.",
                    "followups": [
                        "How does row-major vs. column-major matrix traversal affect L1 cache hit rate?",
                    ],
                },
                {
                    "id": "viva_3",
                    "topic": "Computer Networks · TCP vs UDP",
                    "prompt": "Walk through what happens on the wire between typing a URL and receiving the first HTTP byte—DNS, TCP 3-way handshake, and TLS.",
                    "tip": "Keep the timeline crisp: DNS resolution -> SYN/SYN-ACK/ACK -> TLS handshake -> HTTP request/response.",
                    "followups": [
                        "Why does HTTP/3 move from TCP to QUIC over UDP to solve head-of-line blocking?",
                    ],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "concept",
                "front": "Thread vs. process context switch (oral viva)",
                "back": "Threads share the same virtual address space and page tables, avoiding expensive TLB flushes, while each thread keeps its own stack and registers.",
            },
            {
                "item_type": "concept",
                "front": "CPU cache hierarchy trade-off (oral viva)",
                "back": "Multi-level caches exploit temporal and spatial locality because small SRAM near the core is fast but expensive, whereas large DRAM is dense but high-latency.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "core-engineering-ece-mech-pack",
        "title": "Core Engineering (ECE / EEE / Mechanical) Panel Pack",
        "author": "Prepped Community",
        "version": "1.0.0",
        "description": "Designed for non-CS B.Tech branches (ECE, EEE, Mechanical, Civil): embedded hardware debugging, power/thermal trade-offs, plant safety, and lab-to-industry communication.",
        "tags": ["core-engineering", "ece", "eee", "mechanical"],
        "studio": {
            "role": "Core Engineering Technical Panel",
            "rubric_focus": ["First-principles physics", "Safety & tolerance bounds", "Hands-on lab proof"],
            "questions": [
                {
                    "id": "core_1",
                    "topic": "Hardware / Lab Prototype Defense",
                    "prompt": "Walk through a physical circuit, microcontroller, or mechanical assembly you built in lab. What failed during testing and how did you diagnose it?",
                    "tip": "Cite real test equipment or measurements (multimeter, oscilloscope, thermal margin, tolerance check) rather than textbook theory alone.",
                    "followups": [
                        "What safety margin or worst-case load condition would break your current prototype?",
                    ],
                },
                {
                    "id": "core_2",
                    "topic": "Cost vs. Reliability Trade-Off",
                    "prompt": "In your branch (ECE/EEE/Mechanical), describe one material, sensor, or component choice where you balanced cost, efficiency, and durability.",
                    "tip": "Contrast two concrete options (e.g., brushed vs. BLDC motor, SPI vs. I2C, mild steel vs. aluminum alloy) with one rejected alternative.",
                    "followups": [
                        "If ambient temperature or voltage swings by 20%, how does your design stay within spec?",
                    ],
                },
                {
                    "id": "core_3",
                    "topic": "Cross-Disciplinary Communication",
                    "prompt": "Explain a technical failure from your core domain to a plant manager or software teammate in 45 seconds without burying them in equations.",
                    "tip": "Lead with operational impact, root cause in plain English, and exact corrective action.",
                    "followups": [
                        "What preventive checklist would stop technicians from repeating that fault?",
                    ],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "phrase",
                "front": "Core engineering trade-off phrasing",
                "back": "We selected Component X over Y because it held thermal and voltage margins under peak load while cutting unit BOM cost.",
            },
            {
                "item_type": "phrase",
                "front": "Lab verification close",
                "back": "I verified stability on the bench using repeated load tests and logged the measured deviation against datasheet tolerances.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "mba-cat-gdpi-pack",
        "title": "MBA / CAT GD-PI & Consulting Case Defense Pack",
        "author": "Prepped Community",
        "version": "1.0.0",
        "description": "Structured spoken practice for IIM / B-School Personal Interviews, Why-MBA storytelling, structured guesstimates, and polite Group Discussion entries.",
        "tags": ["mba", "cat", "gd-pi", "consulting"],
        "studio": {
            "role": "B-School Admissions & Case Panel",
            "rubric_focus": ["Structured MECE framing", "Authentic motivation", "Calm cross-questioning"],
            "questions": [
                {
                    "id": "mba_1",
                    "topic": "Why MBA · Why Now",
                    "prompt": "You already have a technical or undergraduate degree. Why pursue an MBA right now instead of working for two more years?",
                    "tip": "Connect one real gap you noticed in projects/internships to specific business skills and a realistic 3-year post-MBA goal.",
                    "followups": [
                        "What will you do if you do not get into your target specialization?",
                    ],
                },
                {
                    "id": "mba_2",
                    "topic": "Structured Guesstimate Aloud",
                    "prompt": "Estimate the daily number of UPI transactions across college canteens and hostels in Jaipur. Narrate your assumptions clearly before calculating.",
                    "tip": "State top-down population segmentation first, round cleanly, and sanity-check the final order of magnitude.",
                    "followups": [
                        "Which single assumption in your model carries the largest error bar?",
                    ],
                },
                {
                    "id": "mba_3",
                    "topic": "Ethical & Policy Perspective",
                    "prompt": "Take a balanced 60-second stand on whether AI automation creates more high-value roles or displaces entry-level Indian graduates.",
                    "tip": "Avoid extreme buzzwords—acknowledge both short-term disruption and long-term upskilling with one concrete Indian sector example.",
                    "followups": [
                        "Argue the opposite viewpoint concisely for 30 seconds.",
                    ],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "phrase",
                "front": "MECE guesstimate opener (MBA / Consulting)",
                "back": "I will break this into three clear buckets—target student base, active daily spenders, and average transactions per day—before sanity-checking the total.",
            },
            {
                "item_type": "phrase",
                "front": "Balanced GD-PI counter-perspective",
                "back": "While I agree with the efficiency point, we also have to account for the transition cost for first-time graduates.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "tech-support-solutions-pack",
        "title": "Customer-Facing Tech Support & Solutions Engineer Pack",
        "author": "Prepped Community",
        "version": "1.0.0",
        "description": "High-clarity communication drills for Technical Support, Solutions Engineering, SaaS Onboarding, and international client calls: de-escalation, triage, and crisp recaps.",
        "tags": ["tech-support", "solutions-engineer", "client-calls", "saas"],
        "studio": {
            "role": "Customer Engineering Hiring Manager",
            "rubric_focus": ["Calm empathy", "Diagnostic clarity", "Actionable next step"],
            "questions": [
                {
                    "id": "sup_1",
                    "topic": "De-Escalating an Angry Client",
                    "prompt": "An enterprise client joins the call frustrated because checkout webhooks have been failing for 30 minutes. Respond in 45 seconds without getting defensive.",
                    "tip": "Acknowledge the business impact first, state what you already checked, and give a clear next-update timestamp.",
                    "followups": [
                        "What if the client demands an exact fix time that engineering hasn't confirmed yet?",
                    ],
                },
                {
                    "id": "sup_2",
                    "topic": "Non-Jargon Troubleshooting",
                    "prompt": "Explain why a client's browser cache or DNS propagation delay caused them to see an old page—using zero intimidating jargon.",
                    "tip": "Use a crisp one-sentence analogy, then give two exact verification steps they can try right now.",
                    "followups": [
                        "How would you confirm whether the issue is local to their machine vs. an outage on our servers?",
                    ],
                },
                {
                    "id": "sup_3",
                    "topic": "Call Closing & Ownership Recap",
                    "prompt": "Wrap up a 15-minute troubleshooting call cleanly so the customer knows exactly what is fixed, what is pending, and when they will hear from you next.",
                    "tip": "Recap 1) resolved item, 2) owner + ticket reference, 3) next check-in time.",
                    "followups": [
                        "What detail must you log in the internal handoff note so the next engineer doesn't ask the customer to repeat everything?",
                    ],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "phrase",
                "front": "Calm client de-escalation opener",
                "back": "I understand this outage is directly blocking your live checkouts; I have escalated the logs to backend engineering and will update you in 15 minutes.",
            },
            {
                "item_type": "phrase",
                "front": "Crisp support call closing",
                "back": "To recap: we isolated the issue to webhook retries, I'm tracking it under Ticket #402, and I will email you a confirmation update by 4 PM IST.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "tcs-nqt-digital-prime-pack",
        "title": "TCS NQT / Digital / Prime Oral & Managerial Pack",
        "author": "Prepped Placement Editorial",
        "version": "1.0.0",
        "description": "Targeted for TCS NQT, Digital, and Prime campus panels: project schema cross-questioning, Core CS OS/DBMS/OOPS oral checks, and Managerial/HR relocation & stack adaptability.",
        "tags": ["tcs", "nqt", "digital", "prime", "campus"],
        "studio": {
            "role": "TCS Digital / Prime Technical & Managerial Panel",
            "rubric_focus": ["Core CS clarity", "Honest project defense", "Adaptability & professionalism"],
            "questions": [
                {
                    "id": "tcs_1",
                    "topic": "DBMS · ACID & SQL Joins Viva",
                    "prompt": "Explain the exact difference between INNER JOIN and LEFT JOIN, and why putting a filter on the right table inside WHERE breaks a LEFT JOIN.",
                    "tip": "Explain NULL-padded unmatched rows and move right-table filters into the ON clause.",
                    "followups": ["When would you denormalize a 3NF schema in a real campus app?"],
                },
                {
                    "id": "tcs_2",
                    "topic": "Project Architecture & Debugging",
                    "prompt": "Walk through your flagship resume project's database tables and tell me about one production-like bug you reproduced and fixed yourself.",
                    "tip": "State your personal ownership ('I built/fixed'), exact root cause, and regression test.",
                    "followups": ["What breaks first if 500 students log into your app simultaneously?"],
                },
                {
                    "id": "tcs_3",
                    "topic": "Managerial · New Stack & Relocation",
                    "prompt": "Your resume highlights Python and Linux, yet our Prime delivery unit runs Java Spring Boot in Pune or Bengaluru. How will you ramp up in your first 30 days?",
                    "tip": "Anchor on transferable CS fundamentals (HTTP, SQL, OOPS, tests) plus one proven fast-learning story.",
                    "followups": ["How do you handle strict client delivery deadlines when a teammate falls behind?"],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "concept",
                "front": "LEFT JOIN WHERE trap (TCS DBMS Viva)",
                "back": "Filtering the right table in WHERE removes NULL-padded unmatched rows, turning a LEFT JOIN into an INNER JOIN—keep right-table filters in ON.",
            },
            {
                "item_type": "phrase",
                "front": "Stack-adaptability bridge (TCS Managerial)",
                "back": "My core fundamentals—REST APIs, relational schemas, OOPS, and automated testing—transfer directly, and in my last project I ramped up on a new stack from official docs in four days.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "infosys-sp-dse-pack",
        "title": "Infosys Specialist Programmer (SP) & DSE Pack",
        "author": "Prepped Placement Editorial",
        "version": "1.0.0",
        "description": "Built for Infosys SP & DSE technical interviews: DSA complexity narration, DP/graph trade-offs, system reliability reasoning, and concise oral explanations.",
        "tags": ["infosys", "sp", "dse", "dsa", "campus"],
        "studio": {
            "role": "Infosys SP / DSE Technical Interviewer",
            "rubric_focus": ["Complexity & invariant proof", "Clean pattern switching", "Zero-bluff honesty"],
            "questions": [
                {
                    "id": "infy_1",
                    "topic": "DSA · Sliding Window vs. Prefix Sum",
                    "prompt": "Why does Sliding Window fail on 'Subarray Sum Equals K' when the array contains negative numbers, and how does Prefix Sum + Hash Map fix it?",
                    "tip": "Explain broken monotonicity on negative values and the O(N) time / O(N) space hash-map lookup for prefix - K.",
                    "followups": ["Why must the prefix map start with {0: 1} before index 0?"],
                },
                {
                    "id": "infy_2",
                    "topic": "Graphs · Dijkstra vs. Bellman-Ford",
                    "prompt": "Walk through Dijkstra's greedy invariant aloud and explain the exact edge condition that forces you to switch to Bellman-Ford.",
                    "tip": "Explain min-heap locking on non-negative weights (O((V+E) log V)) vs. negative edges breaking popped optimality.",
                    "followups": ["How do you avoid decrease-key overhead in Python heapq or C++ priority_queue?"],
                },
                {
                    "id": "infy_3",
                    "topic": "Backend Design · Idempotency & Retries",
                    "prompt": "A mobile user taps 'Submit Order' twice on flaky 4G. How do you ensure the backend never charges or creates two duplicate orders?",
                    "tip": "Explain client-generated Idempotency-Key header stored with a unique DB constraint inside a transaction.",
                    "followups": ["What HTTP status code should the second duplicate retry receive?"],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "concept",
                "front": "Prefix Sum + Map pivot for negative subarrays (Infosys SP)",
                "back": "Negative numbers break sliding-window monotonicity; store running prefix sums in a hash map seeded with {0: 1} and look up prefix - K in O(N) time.",
            },
            {
                "item_type": "concept",
                "front": "Idempotency-Key defense against duplicate POST retries",
                "back": "Attach a client UUID Idempotency-Key with a UNIQUE DB constraint so retried requests return the original committed result instead of duplicating side effects.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "accenture-ase-comms-pack",
        "title": "Accenture ASE Communication, Versant & Behavioral Pack",
        "author": "Prepped Placement Editorial",
        "version": "1.0.0",
        "description": "High-yield prep for Accenture ASE / AASE drives: Round-1 automated communication precision, 60s JAM fluency, collaborative STAR answers, and project impact pitches.",
        "tags": ["accenture", "ase", "versant", "communication", "campus"],
        "studio": {
            "role": "Accenture Campus Hiring Panel",
            "rubric_focus": ["Steady 135-150 WPM fluency", "Collaborative STAR ownership", "Zero-jargon clarity"],
            "questions": [
                {
                    "id": "acc_1",
                    "topic": "Non-Technical Project Impact Pitch",
                    "prompt": "Explain your best college project in 45 seconds to a business consultant who does not write code—focus on the user problem, what you personally built, and verified checks.",
                    "tip": "Replace internal library flags with plain-English user outcomes and one measurable check.",
                    "followups": ["If your team had to cut one feature two days before demo, how did you prioritize?"],
                },
                {
                    "id": "acc_2",
                    "topic": "Collaborative Team Conflict (STAR)",
                    "prompt": "Tell me about a time teammates disagreed on a project design or missed a deadline. How did you keep the group moving without creating friction?",
                    "tip": "Keep tone blame-free: shared constraints -> quick prototype/pairing -> verifiable team delivery.",
                    "followups": ["What would you set up on Day 1 of your next team project to prevent that snag?"],
                },
                {
                    "id": "acc_3",
                    "topic": "60-Second JAM · AI & Entry-Level Engineers",
                    "prompt": "Speak for 60 seconds straight on: 'How AI Coding Tools Change What Makes a Dependable Junior Engineer.' Avoid fillers and repetition.",
                    "tip": "Use Hook -> Main Point -> Concrete Example -> Crisp Close.",
                    "followups": ["Give one concrete guardrail you use when reviewing AI-generated code."],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "phrase",
                "front": "Accenture Versant / Communication pacing rule",
                "back": "Maintain 135–150 WPM with crisp comma breaths and clear -ed/-s endings—never pause mid-phrase or say 'sorry' to restart.",
            },
            {
                "item_type": "phrase",
                "front": "Zero-jargon stakeholder opener",
                "back": "In plain terms, the tool eliminates manual guesswork by validating inputs locally in seconds and surfacing one concrete fix at a time.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "capgemini-cognizant-genc-pack",
        "title": "Capgemini & Cognizant GenC Technical + SHL Pack",
        "author": "Prepped Placement Editorial",
        "version": "1.0.0",
        "description": "Tailored for Capgemini Analyst and Cognizant GenC / GenC Next drives: OOPS & SQL oral fundamentals, pseudocode dry-runs aloud, and SHL automated voice clarity.",
        "tags": ["capgemini", "cognizant", "genc", "shl", "campus"],
        "studio": {
            "role": "GenC / Analyst Technical Evaluator",
            "rubric_focus": ["OOPS & SQL precision", "Step-by-step dry run", "Clear spoken cadence"],
            "questions": [
                {
                    "id": "genc_1",
                    "topic": "OOPS · Encapsulation vs. Abstraction",
                    "prompt": "Contrast Encapsulation and Abstraction using a real software class you actually wrote—no textbook car or ATM analogies.",
                    "tip": "Encapsulation guards internal invariants; Abstraction hides backend implementation behind a clean interface.",
                    "followups": ["Why do engineers often prefer composition over deep inheritance hierarchies?"],
                },
                {
                    "id": "genc_2",
                    "topic": "SQL · WHERE vs. HAVING & Group By",
                    "prompt": "Explain the execution order of WHERE, GROUP BY, HAVING, and ORDER BY in SQL, and give one query example where HAVING is required.",
                    "tip": "WHERE filters raw rows before aggregation; HAVING filters grouped aggregates like HAVING COUNT(*) > 2.",
                    "followups": ["How does COUNT(*) differ from COUNT(column_name) when NULL values exist?"],
                },
                {
                    "id": "genc_3",
                    "topic": "Pseudocode Think-Aloud Dry Run",
                    "prompt": "Narrate step-by-step how you check if two strings are anagrams in O(N) time without sorting, and dry-run one failing edge case aloud.",
                    "tip": "Check equal length first, increment/decrement a fixed 26-char frequency array, and trace different lengths or mixed case.",
                    "followups": ["What changes if the strings can contain arbitrary Unicode characters?"],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "concept",
                "front": "SQL logical execution order (GenC / Capgemini Viva)",
                "back": "FROM/JOIN -> WHERE (filters rows) -> GROUP BY -> HAVING (filters groups) -> SELECT -> ORDER BY -> LIMIT.",
            },
            {
                "item_type": "concept",
                "front": "COUNT(*) vs COUNT(col) NULL behavior",
                "back": "COUNT(*) counts every row including NULLs; COUNT(column_name) skips rows where that specific column is NULL.",
            },
        ],
    },
    {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": "product-sde1-bar-raiser-pack",
        "title": "Product Startup & SDE-1 Bar-Raiser Engineering Pack",
        "author": "Prepped Placement Editorial",
        "version": "1.0.0",
        "description": "High-bar SDE-1 rounds (Razorpay, Swiggy, Zomato, Atlassian, product startups): MVCC/WAL internals, cache stampede defense, rate limiting, and adversarial project probes.",
        "tags": ["product", "sde1", "bar-raiser", "system-design"],
        "studio": {
            "role": "Staff Engineer / Bar-Raiser Panel",
            "rubric_focus": ["Failure-mode diagnosis", "Quantified trade-offs", "High ownership"],
            "questions": [
                {
                    "id": "br_1",
                    "topic": "Distributed Caching · Stampede & Staleness",
                    "prompt": "A viral flash-sale product key expires in Redis and 5,000 requests hit PostgreSQL in the same second. Walk through your exact mitigation design.",
                    "tip": "Cover singleflight request coalescing, jittered TTLs, stale-while-revalidate, and bounded DB connection pools.",
                    "followups": ["When would Write-Through caching hurt p99 write latency more than Cache-Aside?"],
                },
                {
                    "id": "br_2",
                    "topic": "Databases · MVCC, WAL & Vacuum",
                    "prompt": "How does MVCC allow readers to never block writers in PostgreSQL, and what operational failure happens if an analytics query stays idle-in-transaction for hours?",
                    "tip": "Explain snapshot visibility + dead-tuple bloat blocking autovacuum reclamation and fixed via idle_in_transaction_session_timeout.",
                    "followups": ["Why is Write-Ahead Logging faster than flushing random B-tree pages directly on commit?"],
                },
                {
                    "id": "br_3",
                    "topic": "Adversarial Project Defense",
                    "prompt": "An interviewer pushes back: 'Couldn't an AI coding agent scaffold your entire project in two hours?' Defend the genuine engineering depth you built calmly.",
                    "tip": "Cite concrete state invariants, schema migration safety, security tests, and real bugs caught only through integration testing.",
                    "followups": ["What is the single weakest technical link in your repo today that you haven't fixed yet?"],
                },
            ],
        },
        "memory_cards": [
            {
                "item_type": "concept",
                "front": "Cache Stampede (Thundering Herd) 3-part fix",
                "back": "Combine singleflight request coalescing (1 DB fetch per key), jittered TTLs (avoid synchronized expiry), and stale-while-revalidate background refresh.",
            },
            {
                "item_type": "concept",
                "front": "Token Bucket vs Sliding Window Log rate limiter",
                "back": "Token Bucket uses O(1) state and allows controlled short bursts; Sliding Window Log gives exact boundary enforcement at higher per-request memory cost.",
            },
        ],
    },
)

PEER_CHECKLIST_SIGNALS: tuple[dict[str, str], ...] = (
    {"id": "owned_it", "label": "Owned it ('I' action)", "kind": "strength"},
    {"id": "good_tradeoff", "label": "Good trade-off", "kind": "strength"},
    {"id": "verified_proof", "label": "Verified with test/metric", "kind": "strength"},
    {"id": "honest_boundary", "label": "Honest boundary", "kind": "strength"},
    {"id": "vague_claim", "label": "Vague claim", "kind": "gap"},
    {"id": "rambling", "label": "Rambling (>90s)", "kind": "gap"},
    {"id": "passive_we", "label": "Passive 'we' only", "kind": "gap"},
    {"id": "filler_overload", "label": "Filler overload", "kind": "gap"},
)

PEER_GAP_MEMORY_TEMPLATES: dict[str, tuple[str, str]] = {
    "vague_claim": (
        "Replace vague claims with 1 artifact + 1 verification check",
        "State the exact file/module you built and the specific test or metric that confirmed it worked.",
    ),
    "rambling": (
        "Lead with the 1-sentence bottom line before details (<90s)",
        "Answer the core question in the first 15 seconds, give one trade-off, then stop cleanly.",
    ),
    "passive_we": (
        "Follow 'we' with one concrete 'Specifically, I built/tested…'",
        "Acknowledge the team in one clause, then isolate the exact code or debugging decision you personally owned.",
    ),
    "filler_overload": (
        "Hold a 1-second silent pause instead of 'um / basically / like'",
        "Silent pauses sound calm and deliberate; use signposts like 'First,' or 'As a trade-off,' to bridge thoughts.",
    ),
}


def _assert_safe_text(val: Any, field_name: str, *, max_len: int, required: bool = False) -> str:
    if not isinstance(val, str):
        if not required and val is None:
            return ""
        raise ValueError(f"Field '{field_name}' must be a string.")
    cleaned = val.strip()
    if required and not cleaned:
        raise ValueError(f"Field '{field_name}' cannot be blank.")
    if len(cleaned) > max_len:
        raise ValueError(f"Field '{field_name}' exceeds max length ({max_len}).")
    if FORBIDDEN_EXEC_RE.search(cleaned):
        raise ValueError(f"Field '{field_name}' contains disallowed script or executable content.")
    return cleaned


def validate_community_pack(raw: Any) -> dict[str, Any]:
    """Strictly validate a .prepped-pack.json payload (schema allowlist, zero executable code)."""
    if not isinstance(raw, dict):
        raise ValueError("Pack JSON root must be an object.")
    raw_serialized = json.dumps(raw, ensure_ascii=False)
    if len(raw_serialized.encode("utf-8")) > MAX_PACK_BYTES:
        raise ValueError("Pack exceeds the 256 KB local safety limit.")

    unknown_root = set(raw.keys()) - ALLOWED_PACK_ROOT_KEYS
    if unknown_root:
        raise ValueError(f"Disallowed top-level pack field(s): {', '.join(sorted(unknown_root))}.")
    if raw.get("format") != PACK_FORMAT_NAME:
        raise ValueError(f"Pack 'format' must be '{PACK_FORMAT_NAME}'.")
    if raw.get("format_version") != PACK_FORMAT_VERSION:
        raise ValueError(f"Pack 'format_version' must be {PACK_FORMAT_VERSION}.")

    raw_slug = _assert_safe_text(raw.get("id"), "id", max_len=80, required=True)
    slug = re.sub(r"[^a-z0-9-]+", "-", raw_slug.lower()).strip("-")
    if len(slug) < 3:
        raise ValueError("Pack 'id' must contain at least 3 alphanumeric characters.")
    title = _assert_safe_text(raw.get("title"), "title", max_len=140, required=True)
    author = _assert_safe_text(raw.get("author") or "Community", "author", max_len=80)
    version = _assert_safe_text(raw.get("version") or "1.0.0", "version", max_len=32)
    description = _assert_safe_text(raw.get("description") or "", "description", max_len=600)

    tags_raw = raw.get("tags") or []
    if not isinstance(tags_raw, list) or len(tags_raw) > 10:
        raise ValueError("Pack 'tags' must be a list of up to 10 short labels.")
    tags = [_assert_safe_text(t, "tags[]", max_len=40, required=True) for t in tags_raw]

    studio_raw = raw.get("studio")
    if not isinstance(studio_raw, dict):
        raise ValueError("Pack 'studio' must be an object containing questions.")
    role = _assert_safe_text(studio_raw.get("role") or "Interviewer", "studio.role", max_len=100)
    rubric_raw = studio_raw.get("rubric_focus") or []
    if not isinstance(rubric_raw, list) or len(rubric_raw) > 8:
        raise ValueError("studio.rubric_focus must be a list of up to 8 items.")
    rubric_focus = [_assert_safe_text(r, "studio.rubric_focus[]", max_len=80, required=True) for r in rubric_raw]

    qs_raw = studio_raw.get("questions")
    if not isinstance(qs_raw, list) or not (1 <= len(qs_raw) <= 12):
        raise ValueError("Pack studio must include between 1 and 12 questions.")
    questions: list[dict[str, Any]] = []
    for idx, q in enumerate(qs_raw, start=1):
        if not isinstance(q, dict):
            raise ValueError("Each question in studio.questions must be an object.")
        qid = _assert_safe_text(q.get("id") or f"q_{idx}", "question.id", max_len=60, required=True)
        topic = _assert_safe_text(q.get("topic") or "Topic", "question.topic", max_len=80, required=True)
        prompt = _assert_safe_text(q.get("prompt"), "question.prompt", max_len=500, required=True)
        tip = _assert_safe_text(q.get("tip") or "Give a structured, evidence-backed response.", "question.tip", max_len=320)
        fups_raw = q.get("followups") or []
        if not isinstance(fups_raw, list) or len(fups_raw) > 5:
            raise ValueError("question.followups must be a list of up to 5 prompts.")
        followups = [_assert_safe_text(f, "question.followups[]", max_len=320, required=True) for f in fups_raw]
        questions.append({
            "id": qid,
            "topic": topic,
            "prompt": prompt,
            "tip": tip,
            "followups": followups,
        })

    cards_raw = raw.get("memory_cards") or []
    if not isinstance(cards_raw, list) or len(cards_raw) > 40:
        raise ValueError("Pack 'memory_cards' must be a list of up to 40 items.")
    memory_cards: list[dict[str, str]] = []
    for c in cards_raw:
        if not isinstance(c, dict):
            raise ValueError("Each item in memory_cards must be an object.")
        itype = _assert_safe_text(c.get("item_type") or "phrase", "memory_cards.item_type", max_len=30, required=True)
        if itype not in {"word", "phrase", "correction", "concept", "example"}:
            itype = "phrase"
        front = _assert_safe_text(c.get("front"), "memory_cards.front", max_len=240, required=True)
        back = _assert_safe_text(c.get("back"), "memory_cards.back", max_len=2000, required=True)
        memory_cards.append({"item_type": itype, "front": front, "back": back})

    sig_out: dict[str, str] | None = None
    sig_raw = raw.get("signature")
    if sig_raw is not None:
        if not isinstance(sig_raw, dict):
            raise ValueError("Pack 'signature' must be an object when present.")
        allowed_sig_keys = {"alg", "publisher_id", "publisher_name", "key_id", "sig"}
        unknown_sig = set(sig_raw.keys()) - allowed_sig_keys
        if unknown_sig:
            raise ValueError(f"Disallowed signature field(s): {', '.join(sorted(unknown_sig))}.")
        alg = _assert_safe_text(sig_raw.get("alg"), "signature.alg", max_len=32, required=True)
        if alg != "hmac-sha256":
            raise ValueError("Unsupported signature algorithm. Only 'hmac-sha256' is supported.")
        pub_id = _assert_safe_text(sig_raw.get("publisher_id"), "signature.publisher_id", max_len=80, required=True)
        pub_name = _assert_safe_text(sig_raw.get("publisher_name") or pub_id, "signature.publisher_name", max_len=100)
        key_id = _assert_safe_text(sig_raw.get("key_id") or "v1", "signature.key_id", max_len=40, required=True)
        sig_hex = _assert_safe_text(sig_raw.get("sig"), "signature.sig", max_len=128, required=True)
        if not re.fullmatch(r"[0-9a-f]{64}", sig_hex.lower()):
            raise ValueError("signature.sig must be a 64-character SHA-256 hex digest.")
        sig_out = {
            "alg": "hmac-sha256",
            "publisher_id": pub_id,
            "publisher_name": pub_name,
            "key_id": key_id,
            "sig": sig_hex.lower(),
        }

    result: dict[str, Any] = {
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "id": slug,
        "title": title,
        "author": author,
        "version": version,
        "description": description,
        "tags": tags,
        "studio": {
            "role": role,
            "rubric_focus": rubric_focus,
            "questions": questions,
        },
        "memory_cards": memory_cards,
    }
    if sig_out is not None:
        result["signature"] = sig_out
    return result


def _pack_from_row(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    studio = json.loads(d.pop("studio_json") or "{}")
    cards = json.loads(d.pop("memory_cards_json") or "[]")
    tags = json.loads(d.pop("tags_json") or "[]")
    sig_raw = json.loads(d.pop("signature_json", "{}") or "{}")
    verified_pub = str(d.get("verified_publisher") or "")
    out = {
        "id": d["id"],
        "pack_slug": d["pack_slug"],
        "format": PACK_FORMAT_NAME,
        "format_version": PACK_FORMAT_VERSION,
        "title": d["title"],
        "author": d["author"],
        "version": d["version"],
        "description": d["description"],
        "tags": tags,
        "studio": studio,
        "memory_cards": cards,
        "question_count": len(studio.get("questions") or []),
        "card_count": len(cards),
        "verified_publisher": verified_pub,
        "is_verified": bool(verified_pub),
        "installed_at": d["installed_at"],
    }
    if sig_raw:
        out["signature"] = sig_raw
    return out


def _persist_validated_pack(
    conn: sqlite3.Connection,
    validated: dict[str, Any],
    *,
    install_memory_cards: bool = True,
    verified_publisher: str = "",
) -> tuple[dict[str, Any], int]:
    now = _rw_now()
    sig_obj = validated.get("signature") or {}
    if not verified_publisher and sig_obj:
        ver = verify_community_pack_signature(validated)
        if ver.get("valid"):
            verified_publisher = ver.get("publisher_name") or ""
    existing = conn.execute(
        "SELECT id FROM community_packs WHERE pack_slug = ?",
        (validated["id"],),
    ).fetchone()
    pid = existing["id"] if existing else str(uuid4())
    if existing:
        conn.execute(
            """
            UPDATE community_packs
            SET title = ?, author = ?, version = ?, description = ?,
                tags_json = ?, studio_json = ?, memory_cards_json = ?,
                signature_json = ?, verified_publisher = ?, installed_at = ?
            WHERE id = ?
            """,
            (
                validated["title"],
                validated["author"],
                validated["version"],
                validated["description"],
                json.dumps(validated["tags"], ensure_ascii=False),
                json.dumps(validated["studio"], ensure_ascii=False),
                json.dumps(validated["memory_cards"], ensure_ascii=False),
                json.dumps(sig_obj, ensure_ascii=False),
                verified_publisher[:100],
                now,
                pid,
            ),
        )
    else:
        conn.execute(
            """
            INSERT INTO community_packs
                (id, pack_slug, title, author, version, description,
                 tags_json, studio_json, memory_cards_json, signature_json, verified_publisher, installed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pid,
                validated["id"],
                validated["title"],
                validated["author"],
                validated["version"],
                validated["description"],
                json.dumps(validated["tags"], ensure_ascii=False),
                json.dumps(validated["studio"], ensure_ascii=False),
                json.dumps(validated["memory_cards"], ensure_ascii=False),
                json.dumps(sig_obj, ensure_ascii=False),
                verified_publisher[:100],
                now,
            ),
        )
    queued = 0
    if install_memory_cards and validated["memory_cards"]:
        queued = _insert_memory_cards_dedup(
            conn,
            validated["memory_cards"],
            source_type="community_pack",
            source_id=pid,
            source_title=f"Pack · {validated['title']}",
        )
    row = conn.execute("SELECT * FROM community_packs WHERE id = ?", (pid,)).fetchone()
    return _pack_from_row(row), queued


def build_peer_mock_summary(turns: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Summarize 2-person Peer-Mock Facilitator evidence tags and build Memory cards for flagged gaps."""
    strength_counts: Counter[str] = Counter()
    gap_counts: Counter[str] = Counter()
    valid_strengths = {s["id"]: s["label"] for s in PEER_CHECKLIST_SIGNALS if s["kind"] == "strength"}
    valid_gaps = {s["id"]: s["label"] for s in PEER_CHECKLIST_SIGNALS if s["kind"] == "gap"}

    total_seconds = 0
    for turn in turns:
        total_seconds += max(0, int(turn.get("duration_seconds") or 0))
        for tag in turn.get("tags") or []:
            if tag in valid_strengths:
                strength_counts[tag] += 1
            elif tag in valid_gaps:
                gap_counts[tag] += 1

    memory_cards: list[dict[str, str]] = []
    for gap_id, cnt in gap_counts.most_common(4):
        front, back = PEER_GAP_MEMORY_TEMPLATES.get(
            gap_id,
            (f"Peer feedback focus: {valid_gaps[gap_id]}", "Tighten your response on this pattern during your next live mock."),
        )
        memory_cards.append({
            "item_type": "phrase",
            "front": front,
            "back": f"{back} (Flagged {cnt}x by your peer interviewer.)",
        })

    top_strengths = [{"id": k, "label": valid_strengths[k], "count": c} for k, c in strength_counts.most_common(4)]
    top_gaps = [{"id": k, "label": valid_gaps[k], "count": c} for k, c in gap_counts.most_common(4)]

    summary = {
        "turn_count": len(turns),
        "total_duration_seconds": total_seconds,
        "strengths": top_strengths,
        "gaps": top_gaps,
        "verdict_note": (
            f"Completed {len(turns)} peer-facilitated turn(s): "
            f"{sum(strength_counts.values())} strength signal(s) and {sum(gap_counts.values())} improvement signal(s) logged."
        ),
    }
    return summary, memory_cards


def _peer_mock_from_row(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    return {
        **d,
        "turns": json.loads(d.pop("turns_json") or "[]"),
        "summary": json.loads(d.pop("summary_json") or "{}"),
    }




# ============================================================================
# Phase 10A — Signed Community Packs, DPDP Readiness Ledger & Receipts,
# and Privacy-Safe Opt-In Local Funnel Metrics
# ============================================================================

OFFICIAL_PACK_PUBLISHER_ID = "prepped-official"
OFFICIAL_PACK_PUBLISHER_NAME = "Prepped Official"
OFFICIAL_PACK_KEY_ID = "prepped-curated-v1"
_OFFICIAL_PACK_VERIFICATION_TAG = "prepped-local-curated-integrity-v1"

DPDP_POLICY_VERSION = "dpdp-2026.1"
DPDP_CONSENT_SCOPES: tuple[dict[str, Any], ...] = (
    {
        "scope": "local_storage",
        "title": "Local SQLite Study Record",
        "description": "Store practice transcripts, FSRS-6 memory cards, sprints, and autopsies locally on 127.0.0.1 with 0600 permissions.",
        "default_granted": True,
    },
    {
        "scope": "voice_mic",
        "title": "Local Microphone & Speech-to-Text",
        "description": "Process microphone audio in memory for transcription and fluency metrics. Raw audio is never saved to disk.",
        "default_granted": False,
    },
    {
        "scope": "webcam_ram_only",
        "title": "RAM-Only Webcam Presence Mirror",
        "description": "Optional camera preview and temporary 60-second RAM replay. Zero disk files and zero uploads.",
        "default_granted": False,
    },
    {
        "scope": "cloud_ai",
        "title": "Optional BYOK Cloud AI Coaching",
        "description": "Send PII-redacted text to your chosen provider only when you explicitly confirm each request.",
        "default_granted": False,
    },
    {
        "scope": "local_funnel_telemetry",
        "title": "Opt-In Local Pilot Funnel Metrics",
        "description": "Count anonymous local milestone events (e.g. session_completed, mock_completed) for pilot evaluation. Never logs transcript text or PII.",
        "default_granted": False,
    },
)

ALLOWED_FUNNEL_EVENTS: frozenset[str] = frozenset({
    "session_started",
    "session_completed",
    "mock_completed",
    "sprint_created",
    "autopsy_logged",
    "pack_installed",
    "peer_mock_saved",
    "memory_reviewed",
    "commute_turn_completed",
})


def _canonical_pack_bytes(pack: dict[str, Any]) -> bytes:
    unsigned = {k: v for k, v in pack.items() if k != "signature"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_community_pack(
    pack: dict[str, Any],
    *,
    publisher_id: str,
    publisher_name: str = "",
    passphrase: str,
    key_id: str = "v1",
) -> dict[str, Any]:
    """Attach a deterministic HMAC-SHA256 integrity signature to a validated community pack."""
    validated = validate_community_pack(pack)
    pub_id = _assert_safe_text(publisher_id, "publisher_id", max_len=80, required=True)
    pub_name = _assert_safe_text(publisher_name or pub_id, "publisher_name", max_len=100, required=True)
    kid = _assert_safe_text(key_id or "v1", "key_id", max_len=40, required=True)
    key_material = str(passphrase or "").strip()
    if len(key_material) < 8:
        raise ValueError("Publisher signing passphrase must be at least 8 characters.")
    digest = hmac.new(
        key_material.encode("utf-8"),
        _canonical_pack_bytes(validated),
        hashlib.sha256,
    ).hexdigest()
    return {
        **validated,
        "signature": {
            "alg": "hmac-sha256",
            "publisher_id": pub_id,
            "publisher_name": pub_name,
            "key_id": kid,
            "sig": digest,
        },
    }


def verify_community_pack_signature(
    pack: dict[str, Any],
    *,
    passphrase: str | None = None,
) -> dict[str, Any]:
    """Verify a signed .prepped-pack.json against a supplied publisher passphrase or built-in curated key."""
    validated = validate_community_pack(pack)
    sig = validated.get("signature")
    if not sig:
        return {
            "signed": False,
            "valid": False,
            "publisher_id": "",
            "publisher_name": "",
            "note": "Pack is unsigned (schema-valid community JSON, no publisher signature attached).",
        }
    key_material = (passphrase or "").strip()
    if not key_material and sig.get("publisher_id") == OFFICIAL_PACK_PUBLISHER_ID:
        key_material = _OFFICIAL_PACK_VERIFICATION_TAG
    if not key_material:
        return {
            "signed": True,
            "valid": False,
            "publisher_id": sig.get("publisher_id", ""),
            "publisher_name": sig.get("publisher_name", ""),
            "note": "Pack carries a publisher signature — enter the publisher's verification passphrase to verify integrity.",
        }
    expected = hmac.new(
        key_material.encode("utf-8"),
        _canonical_pack_bytes(validated),
        hashlib.sha256,
    ).hexdigest()
    ok = hmac.compare_digest(expected, str(sig.get("sig") or "").lower())
    return {
        "signed": True,
        "valid": ok,
        "publisher_id": sig.get("publisher_id", ""),
        "publisher_name": sig.get("publisher_name", ""),
        "key_id": sig.get("key_id", ""),
        "note": (
            f"Verified cryptographic signature from {sig.get('publisher_name') or sig.get('publisher_id')}."
            if ok
            else "Signature mismatch — pack content was modified or the passphrase does not match."
        ),
    }


def _current_dpdp_consents(conn: sqlite3.Connection) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows = conn.execute(
        "SELECT id, scope, granted, policy_version, note, recorded_at FROM dpdp_consent_ledger ORDER BY recorded_at DESC, rowid DESC LIMIT 100"
    ).fetchall()
    history = [dict(r) for r in rows]
    latest_by_scope: dict[str, dict[str, Any]] = {}
    for entry in history:
        if entry["scope"] not in latest_by_scope:
            latest_by_scope[entry["scope"]] = entry

    effective: list[dict[str, Any]] = []
    for meta in DPDP_CONSENT_SCOPES:
        sc = meta["scope"]
        latest = latest_by_scope.get(sc)
        effective.append({
            "scope": sc,
            "title": meta["title"],
            "description": meta["description"],
            "granted": bool(latest["granted"]) if latest is not None else bool(meta["default_granted"]),
            "recorded_at": latest["recorded_at"] if latest is not None else None,
            "policy_version": latest["policy_version"] if latest is not None else DPDP_POLICY_VERSION,
        })
    return effective, history[:30]


def _is_funnel_telemetry_enabled(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT granted FROM dpdp_consent_ledger WHERE scope = 'local_funnel_telemetry' ORDER BY recorded_at DESC, rowid DESC LIMIT 1"
    ).fetchone()
    return bool(row["granted"]) if row is not None else False




# ============================================================================
# Phase 10B — Multi-Turn Stateful Interview Memory & Ramble Interruption Cue
# ============================================================================

STATEFUL_TRAIT_DETECTORS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("sqlite_local", "SQLite / embedded storage", re.compile(r"\b(?:sqlite(?:3)?|embedded\s+db|local[- ]first)\b", re.I)),
    ("distributed_heavy", "Kafka / Kubernetes / microservices", re.compile(r"\b(?:kafka|kubernetes|k8s|microservices?|distributed\s+cluster|cassandra|sharding)\b", re.I)),
    ("team_only", "team-level ('we') framing", re.compile(r"\bwe\s+(?:built|designed|implemented|developed|worked\s+on)\b", re.I)),
    ("solo_ownership", "solo ('I built') ownership", re.compile(r"\b(?:i\s+alone|solo|by\s+myself|entirely\s+on\s+my\s+own|i\s+built\s+the\s+entire)\b", re.I)),
    ("no_tests", "skipped / manual-only testing", re.compile(r"\b(?:didn't\s+write\s+tests|no\s+unit\s+tests|manual\s+testing\s+only|skipped\s+tests)\b", re.I)),
    ("high_reliability", "production-grade reliability", re.compile(r"\b(?:100%\s+reliable|zero\s+bugs|production[- ]ready|never\s+fails|fault[- ]tolerant)\b", re.I)),
    ("sync_simple", "simple synchronous design", re.compile(r"\b(?:synchronous|blocking|single[- ]threaded|simple\s+rest)\b", re.I)),
    ("async_complex", "async queues / workers", re.compile(r"\b(?:celery|rabbitmq|message\s+queue|event[- ]driven|async\s+workers?)\b", re.I)),
)

CONTRADICTION_PAIRS: tuple[tuple[str, str, str], ...] = (
    (
        "sqlite_local",
        "distributed_heavy",
        "Earlier in Turn {turn} you emphasized {prior_label}, yet now you're introducing {curr_label}. What specific measured bottleneck justifies that jump in operational complexity?",
    ),
    (
        "team_only",
        "solo_ownership",
        "In Turn {turn} you described what 'we' built, and now you're framing it as solo work. Clarify cleanly which exact components were yours vs. your teammates'.",
    ),
    (
        "no_tests",
        "high_reliability",
        "Earlier in Turn {turn} you noted limited or manual-only testing, but now you're claiming production-grade reliability. How can a panel trust that claim without automated regression checks?",
    ),
    (
        "sync_simple",
        "async_complex",
        "In Turn {turn} you argued for a simple synchronous flow, yet here you're adding {curr_label}. Where exactly did synchronous latency break down?",
    ),
)


def analyze_stateful_turn_memory(
    *,
    previous_turns: list[dict[str, Any]],
    current_transcript: str,
    current_prompt: str = "",
) -> dict[str, Any]:
    """Carry claims across turns in an interview session to detect contradictions or continuity callbacks."""
    curr = str(current_transcript or "").strip()
    if len(curr) < 12:
        return {
            "mode": "insufficient_input",
            "contradiction_detected": False,
            "referenced_turn": None,
            "referenced_claim": None,
            "question": "Speak or type at least one complete sentence so Prepped can connect it to your earlier turns.",
            "tracked_claims": [],
        }

    # Extract traits & claim probes from all prior turns
    prior_traits: dict[str, tuple[int, str, str]] = {}  # trait_id -> (turn_num, label, excerpt)
    tracked_claims: list[dict[str, Any]] = []

    for idx, turn in enumerate(previous_turns or [], start=1):
        ans = str(turn.get("answer_text") or turn.get("answer") or "").strip()
        if len(ans) < 10:
            continue
        for tid, label, pat in STATEFUL_TRAIT_DETECTORS:
            m = pat.search(ans)
            if m and tid not in prior_traits:
                excerpt = _extract_sentence_for_match(ans, m.start(), m.end())
                prior_traits[tid] = (idx, label, excerpt)
        # Track concrete tech claims from prior turns
        for probe_id, label, pat, _, _ in CLAIM_PROBES:
            if probe_id == "passive_team_claim":
                continue
            m = pat.search(ans)
            if m:
                tracked_claims.append({
                    "turn": idx,
                    "claim_id": probe_id,
                    "label": label,
                    "excerpt": _extract_sentence_for_match(ans, m.start(), m.end()),
                })

    # Detect current turn traits
    curr_traits: dict[str, tuple[str, str]] = {}
    for tid, label, pat in STATEFUL_TRAIT_DETECTORS:
        m = pat.search(curr)
        if m:
            curr_traits[tid] = (label, _extract_sentence_for_match(curr, m.start(), m.end()))

    # 1. Check cross-turn contradictions (in either direction)
    for t_a, t_b, template in CONTRADICTION_PAIRS:
        if t_a in prior_traits and t_b in curr_traits:
            p_turn, p_label, p_excerpt = prior_traits[t_a]
            c_label, _ = curr_traits[t_b]
            return {
                "mode": "cross_turn_contradiction",
                "contradiction_detected": True,
                "referenced_turn": p_turn,
                "referenced_claim": p_excerpt,
                "question": template.format(turn=p_turn, prior_label=p_label, curr_label=c_label),
                "tracked_claims": tracked_claims[:6],
            }
        if t_b in prior_traits and t_a in curr_traits:
            p_turn, p_label, p_excerpt = prior_traits[t_b]
            c_label, _ = curr_traits[t_a]
            return {
                "mode": "cross_turn_contradiction",
                "contradiction_detected": True,
                "referenced_turn": p_turn,
                "referenced_claim": p_excerpt,
                "question": (
                    f"Earlier in Turn {p_turn} you described {p_label}, while here you're leaning on {c_label}. "
                    "Walk me through how those two decisions fit cleanly in the same architecture."
                ),
                "tracked_claims": tracked_claims[:6],
            }

    # 2. Cross-turn continuity callback referencing an earlier technical claim
    if tracked_claims:
        ref = tracked_claims[-1]
        return {
            "mode": "cross_turn_continuity",
            "contradiction_detected": False,
            "referenced_turn": ref["turn"],
            "referenced_claim": ref["excerpt"],
            "question": (
                f"Connecting back to Turn {ref['turn']}, where you mentioned {ref['label']}: "
                "how does that earlier design choice constrain or support what you just explained?"
            ),
            "tracked_claims": tracked_claims[:6],
        }

    # 3. Fallback to standard single-turn claim probe
    single = generate_claim_followups(curr, question_prompt=current_prompt, max_items=1)
    first = (single.get("followups") or [None])[0]
    return {
        "mode": "single_turn_probe",
        "contradiction_detected": False,
        "referenced_turn": None,
        "referenced_claim": first["matched_claim"] if first else None,
        "question": first["question"] if first else "What concrete verification check proved that approach worked?",
        "tracked_claims": [],
    }


def evaluate_ramble_interruption(
    *,
    draft_text: str,
    elapsed_seconds: int,
    persona: str = "impatient_panelist",
) -> dict[str, Any]:
    """Decide whether an impatient/skeptical interviewer should interrupt a rambling turn."""
    text = str(draft_text or "").strip()
    words = text.split()
    has_concrete_verb = bool(
        re.search(
            r"\bI\s+(?:added|built|designed|implemented|wrote|tested|debugged|fixed|migrated|profiled|reduced|verified)\b",
            text,
            re.I,
        )
    )
    has_outcome = bool(
        re.search(
            r"\b(?:result|outcome|fixed|resolved|verified|reduced|cut|prevented|passed|because|trade-?off)\b",
            text,
            re.I,
        )
    )
    threshold = 45 if persona == "impatient_panelist" else 60
    should_interrupt = elapsed_seconds >= threshold and (not has_concrete_verb or not has_outcome or len(words) > 130)

    if persona == "impatient_panelist":
        cue = "Hold on — skip the background setup. In one sentence, what did YOU build and what was the measurable outcome?"
    elif persona == "skeptical_senior":
        cue = "Let me pause you right there — you've spent 45+ seconds on overview. What actually broke, and what trade-off did you make?"
    else:
        cue = "Quick time check — bridge directly to your concrete action and verification step."

    return {
        "should_interrupt": should_interrupt,
        "threshold_seconds": threshold,
        "interruption_cue": cue,
        "reason": (
            "Missing concrete personal action verb or outcome after threshold."
            if should_interrupt
            else "Turn is focused and grounded — no interruption needed."
        ),
    }




# ============================================================================
# Phase 10C — DSA Code Complexity Probe, System Design Canvas Probe &
# Resume Bullet Diff Exporter (Markdown / LaTeX / Print-HTML)
# ============================================================================

def analyze_dsa_code_probe(
    code: str,
    *,
    language: str = "python",
    problem_title: str = "",
) -> dict[str, Any]:
    """Deterministically inspect live DSA code for complexity traps, data structures, and edge-case gaps."""
    raw = str(code or "").strip()
    if len(raw) < 12:
        return {
            "detected_patterns": [],
            "estimated_complexity_hint": "Add code or pseudocode first",
            "probes": [],
            "note": "Write at least a few lines of code/pseudocode to generate targeted complexity and edge-case cross-questions.",
        }

    patterns: list[str] = []
    probes: list[dict[str, str]] = []

    # 1. Detect nested loops via Python AST or brace/indent scan
    has_nested_loop = False
    has_recursion = False
    if language.lower() == "python":
        try:
            tree = ast.parse(raw)
            for node in ast.walk(tree):
                if isinstance(node, (ast.For, ast.While)):
                    for child in ast.walk(node):
                        if child is not node and isinstance(child, (ast.For, ast.While)):
                            has_nested_loop = True
                            break
                if isinstance(node, ast.FunctionDef):
                    fn_name = node.name
                    for child in ast.walk(node):
                        if isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == fn_name:
                            has_recursion = True
        except SyntaxError:
            pass

    if not has_nested_loop:
        loop_lines = [
            (len(ln) - len(ln.lstrip()), ln.strip())
            for ln in raw.splitlines()
            if re.match(r"^(?:for|while)\b", ln.strip())
        ]
        if len(loop_lines) >= 2:
            for a, b in zip(loop_lines, loop_lines[1:]):
                if b[0] > a[0]:
                    has_nested_loop = True
                    break

    if has_nested_loop:
        patterns.append("Nested loop (possible O(n²))")
        probes.append({
            "id": "dsa_nested_loop",
            "title": "Nested Loop Bottleneck",
            "question": "I see a nested loop here, which suggests O(n²) worst-case time. What exact redundant work is the inner loop repeating, and can a hash map, two pointers, or prefix sum cut it to O(n)?",
            "angle": "Time complexity optimization",
        })

    if has_recursion:
        patterns.append("Recursive call")
        probes.append({
            "id": "dsa_recursion",
            "title": "Recursion & Call Stack",
            "question": "You used recursion—what is your exact base case, what is the maximum call-stack depth on skewed input, and how would you prevent stack overflow or repeated subproblems?",
            "angle": "Space & stack safety",
        })

    if re.search(r"\b(?:dict|set|defaultdict|Counter|unordered_map|unordered_set|HashMap|HashSet|new\s+Map|new\s+Set)\b|\{\s*\}", raw):
        patterns.append("Hash table / Set")
        probes.append({
            "id": "dsa_hash_tradeoff",
            "title": "Hash Table Space Trade-Off",
            "question": "You traded extra O(n) hash-table memory for faster lookup. What happens if memory is tightly bounded, or if hash collisions degrade average O(1) lookups?",
            "angle": "Time vs. Space trade-off",
        })

    if re.search(r"\b(?:sorted\s*\(|\.sort\s*\(|std::sort|Arrays\.sort)\b", raw):
        patterns.append("Sorting (O(n log n))")
        probes.append({
            "id": "dsa_sorting",
            "title": "Sorting Overhead & Mutability",
            "question": "Sorting adds O(n log n) time—does your sort mutate the caller's input array in place, and can this be solved in linear O(n) time without sorting?",
            "angle": "Mutation & lower bound",
        })

    has_guard = bool(re.search(r"\b(?:if\s+not\s+|len\s*\([^)]+\)\s*(?:==\s*0|<\s*[12])|\.length\s*(?:===?\s*0|<\s*[12])|empty\(\)|nullptr|null|None)\b", raw))
    if not has_guard:
        patterns.append("No explicit empty-input guard")
        probes.append({
            "id": "dsa_edge_cases",
            "title": "Missing Edge-Case Guard",
            "question": "Walk me through what your code returns on an empty input, a single-element input, duplicate values, or negative numbers—I don't see an explicit guard yet.",
            "angle": "Boundary verification",
        })

    if not probes:
        probes.append({
            "id": "dsa_invariant",
            "title": "Loop Invariant & Dry Run",
            "question": f"Dry-run your {language} solution on a tricky 4-element input aloud and state the exact invariant that guarantees correctness.",
            "angle": "Correctness proof",
        })

    if has_nested_loop:
        hint = "Likely O(n²) time — check if inner scan can drop to O(1) lookup"
    elif "Sorting (O(n log n))" in patterns:
        hint = "Likely O(n log n) time (sorting bound)"
    elif "Hash table / Set" in patterns:
        hint = "Likely O(n) time · O(n) auxiliary space"
    else:
        hint = "State exact Time O(·) & Space O(·) including recursion/output buffers"

    return {
        "detected_patterns": patterns,
        "estimated_complexity_hint": hint,
        "probes": probes[:3],
        "note": f"Inspected {len(raw.splitlines())} line(s) of {language} code locally (heuristic complexity & edge-case prompts, not a compiler).",
    }


SD_CANVAS_NODES: dict[str, dict[str, str]] = {
    "client": {"label": "Client (Web/Mobile)", "layer": "Edge"},
    "cdn": {"label": "CDN", "layer": "Edge"},
    "load_balancer": {"label": "Load Balancer", "layer": "Ingress"},
    "api_gateway": {"label": "API Gateway", "layer": "Ingress"},
    "auth_service": {"label": "Auth Service", "layer": "Compute"},
    "app_server": {"label": "App / API Server", "layer": "Compute"},
    "redis_cache": {"label": "Redis Cache", "layer": "Cache"},
    "message_queue": {"label": "Message Queue", "layer": "Async"},
    "primary_db": {"label": "Primary DB", "layer": "Storage"},
    "read_replica": {"label": "Read Replica", "layer": "Storage"},
    "object_storage": {"label": "Object Storage", "layer": "Storage"},
}


def analyze_sd_canvas(nodes: list[str], *, notes: str = "") -> dict[str, Any]:
    """Generate component-grounded system design cross-questions from canvas nodes."""
    clean_nodes = [n.strip().lower() for n in (nodes or []) if n.strip().lower() in SD_CANVAS_NODES]
    unique_set = set(clean_nodes)
    if not clean_nodes:
        return {
            "node_count": 0,
            "detected_gaps": ["Canvas is empty"],
            "probes": [],
            "note": "Add at least 2 architecture components (e.g., Client → API Server → Primary DB) to generate design probes.",
        }

    gaps: list[str] = []
    probes: list[dict[str, str]] = []

    if "primary_db" in unique_set and "read_replica" not in unique_set:
        gaps.append("Single Primary DB (SPOF & read scaling)")
        probes.append({
            "id": "sd_db_spof",
            "component": "Primary DB",
            "question": "Your diagram has a single Primary DB with no Read Replica or failover node. What happens during a primary crash or a 10x read spike?",
            "tip": "Discuss synchronous vs. asynchronous replication lag, failover RTO/RPO, and read-replica routing.",
        })

    if "app_server" in unique_set and "primary_db" in unique_set and "redis_cache" not in unique_set:
        gaps.append("No caching layer between API & DB")
        probes.append({
            "id": "sd_missing_cache",
            "component": "API Server → Primary DB",
            "question": "Every request hits your Primary DB directly without a cache. Which hot read path will saturate DB connections first, and would you use cache-aside or write-through?",
            "tip": "Quantify read:write ratio, TTL choices, and connection pooling.",
        })

    if "redis_cache" in unique_set:
        probes.append({
            "id": "sd_cache_invalidation",
            "component": "Redis Cache",
            "question": "You placed Redis Cache in the path. How do you handle cache invalidation on writes, and what prevents a thundering herd on a cold cache?",
            "tip": "Cover cache-aside invalidation, jittered TTLs, request coalescing/locking, and graceful DB fallback.",
        })

    if "message_queue" in unique_set:
        probes.append({
            "id": "sd_queue_dlq",
            "component": "Message Queue",
            "question": "With a Message Queue in your design, how do consumers stay idempotent on redelivered messages, and where do poison-pill jobs go after retries fail?",
            "tip": "Mention idempotency keys, at-least-once delivery semantics, exponential backoff, and Dead-Letter Queues (DLQ).",
        })

    if "load_balancer" in unique_set or "api_gateway" in unique_set:
        probes.append({
            "id": "sd_ingress_limits",
            "component": "Load Balancer / Gateway",
            "question": "At your ingress layer, how do you enforce per-user rate limiting, health checks, and stateless horizontal scaling across API servers?",
            "tip": "Cover token-bucket rate limits, stateless JWT/external sessions, and rolling deploy drain checks.",
        })

    if "object_storage" in unique_set or "cdn" in unique_set:
        probes.append({
            "id": "sd_static_edge",
            "component": "CDN / Object Storage",
            "question": "How do clients upload large assets without bottlenecking your API servers, and how do you invalidate stale files on the CDN?",
            "tip": "Discuss presigned upload URLs, content-hashed filenames, and cache-control headers.",
        })

    if "app_server" in unique_set and "load_balancer" not in unique_set and "api_gateway" not in unique_set:
        gaps.append("No Load Balancer / API Gateway")

    if not probes:
        probes.append({
            "id": "sd_bottleneck_general",
            "component": "End-to-End Flow",
            "question": "Walk through one write request end-to-end across your diagram and identify the exact single point of failure.",
            "tip": "Name latency budget, failure detection, and graceful degradation.",
        })

    return {
        "node_count": len(clean_nodes),
        "detected_gaps": gaps,
        "probes": probes[:4],
        "note": f"Analyzed {len(clean_nodes)} architecture node(s) locally ({len(gaps)} structural gap(s) flagged).",
    }


def _escape_latex(text: str) -> str:
    replacements = [
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
    ]
    out = str(text or "")
    for old, new in replacements:
        out = out.replace(old, new)
    return out


def export_resume_bullet_diffs(items: list[dict[str, str]], *, title: str = "Upgraded Resume Bullets") -> dict[str, Any]:
    """Export honest, defense-verified resume bullet upgrades in Markdown and LaTeX (zero fabricated claims)."""
    clean_items = [
        {
            "original": str(it.get("original") or "").strip(),
            "improved": str(it.get("improved") or "").strip().lstrip("•-* "),
        }
        for it in (items or [])
        if str(it.get("improved") or "").strip()
    ]
    md_lines = [f"# {title}", "", "> Generated locally by Prepped from your own spoken/written bullet defenses (zero invented metrics).", ""]
    tex_lines = [
        f"% {title} — Generated locally by Prepped",
        r"\begin{itemize}",
    ]
    for idx, it in enumerate(clean_items, start=1):
        md_lines.append(f"## Bullet {idx}")
        if it["original"]:
            md_lines.append(f"- **Before:** {it['original']}")
        md_lines.append(f"- **After (Honest & Evidence-Backed):** {it['improved']}")
        md_lines.append("")
        tex_lines.append(f"  \\item {_escape_latex(it['improved'])}")
    tex_lines.append(r"\end{itemize}")
    return {
        "count": len(clean_items),
        "markdown": "\n".join(md_lines).strip() + "\n",
        "latex": "\n".join(tex_lines).strip() + "\n",
    }




# ============================================================================
# Phase 10D — 6 Regional Indian L1-Transfer Hint Packs (Hindi, Tamil, Telugu,
# Bengali, Marathi, Kannada) & Post-Offer / Pan-Campus Domain Metadata
# ============================================================================

REGIONAL_L1_TRANSFER_PACKS: dict[str, dict[str, Any]] = {
    "hi": {
        "code": "hi",
        "name": "Hindi",
        "native_name": "हिन्दी",
        "region": "North & Central India",
        "intro": "Direct Hindi-to-English spoken transfer checks focused on crisp international clarity (never fake accents).",
        "hints": [
            {
                "id": "hi_stative",
                "pattern": "Avoid progressive stative verbs ('I am having / knowing')",
                "native_note": "हिन्दी में 'मेरे पास है / मैं जानता हूँ' को 'am having / am knowing' मत बोलें — सीधे simple present इस्तेमाल करें।",
                "common_slip": "I am having two years of Python experience.",
                "better_english": "I have two years of Python experience.",
            },
            {
                "id": "hi_intro",
                "pattern": "Direct self-introduction (skip 'Myself...')",
                "native_note": "इंटरव्यू की शुरुआत 'Myself Alok' से नहीं, सीधे 'I am Alok' या 'Hi, I'm Alok' से करें।",
                "common_slip": "Myself Alok from third year CSE.",
                "better_english": "I am Alok, a third-year Computer Science student.",
            },
            {
                "id": "hi_redundant_prep",
                "pattern": "Drop redundant prepositions ('discuss about / revert back')",
                "native_note": "'के बारे में चर्चा' का सीधा अनुवाद 'discuss about' या 'वापस जवाब' का 'revert back' न करें।",
                "common_slip": "Let us discuss about the caching trade-off and revert back.",
                "better_english": "Let us discuss the caching trade-off and follow up with test results.",
            },
            {
                "id": "hi_did_base",
                "pattern": "Use base verb after 'did / didn't'",
                "native_note": "'didn't' खुद past tense दिखाता है — उसके बाद हमेशा verb की first form लगाएं।",
                "common_slip": "We didn't tested the failure path initially.",
                "better_english": "We didn't test the failure path initially, so I added regression tests.",
            },
            {
                "id": "hi_graduated",
                "pattern": "Use 'graduated from' instead of 'passed out from'",
                "native_note": "अंतर्राष्ट्रीय पैनल में 'passed out' का मतलब बेहोश होना होता है — कॉलेज के लिए 'graduated from' बोलें।",
                "common_slip": "I will pass out from college in 2027.",
                "better_english": "I will graduate in 2027.",
            },
        ],
    },
    "ta": {
        "code": "ta",
        "name": "Tamil",
        "native_name": "தமிழ்",
        "region": "Tamil Nadu & Puducherry",
        "intro": "Tamil-to-English spoken phrasing checks covering tense markers, articles, and direct question order.",
        "hints": [
            {
                "id": "ta_stative",
                "pattern": "Simple present for possession & understanding",
                "native_note": "தமிழில் 'என்னிடம் உள்ளது / புரிகிறது' என்பதை 'I am having / understanding' என்று சொல்லாமல் நேரடியாக 'I have / I understand' என்று சொல்லுங்கள்.",
                "common_slip": "I am having strong experience in embedded C.",
                "better_english": "I have strong experience in embedded C.",
            },
            {
                "id": "ta_articles",
                "pattern": "Include 'a / an / the' before singular countable nouns",
                "native_note": "தமிழில் articles இல்லாததால், English-இல் singular noun-க்கு முன் 'a / an / the' சேர்க்க மறக்காதீர்கள்.",
                "common_slip": "I built REST API using local database.",
                "better_english": "I built a REST API backed by a local database.",
            },
            {
                "id": "ta_question_order",
                "pattern": "Invert auxiliary verbs in polite questions",
                "native_note": "கேள்வி கேட்கும்போது 'You are expecting...?' என்று இல்லாமல் 'Are you expecting...?' / 'Should I clarify...?' எனத் தொடங்குங்கள்.",
                "common_slip": "You want me to optimize for memory or latency?",
                "better_english": "Would you like me to optimize for memory or latency?",
            },
            {
                "id": "ta_did_base",
                "pattern": "Base verb after 'didn't'",
                "native_note": "'didn't' வந்தால் அடுத்த verb எப்போதும் base form-இல் இருக்க வேண்டும் (didn't use, didn't deploy).",
                "common_slip": "The script didn't worked under heavy load.",
                "better_english": "The script didn't work under heavy load until I added batching.",
            },
            {
                "id": "ta_only_emphasis",
                "pattern": "Avoid trailing 'only' for emphasis",
                "native_note": "தமிழின் '-தான்' அழுத்தத்திற்காக வாக்கிய முடிவில் 'only' சேர்க்காமல், தெளிவான stress அல்லது 'specifically' பயன்படுத்துங்கள்.",
                "common_slip": "Yesterday only I fixed that race condition.",
                "better_english": "I fixed that race condition just yesterday.",
            },
        ],
    },
    "te": {
        "code": "te",
        "name": "Telugu",
        "native_name": "తెలుగు",
        "region": "Telangana & Andhra Pradesh",
        "intro": "Telugu-to-English interview clarity checks covering direct ownership, clean tense control, and avoiding literal verb-object loops.",
        "hints": [
            {
                "id": "te_intro",
                "pattern": "Clean opening without 'Myself' or 'Actually'",
                "native_note": "ఇంటర్వ్యూలో 'Myself...' బదులు నేరుగా 'Hi, I am [Name]' అని స్పష్టంగా మొదలుపెట్టండి.",
                "common_slip": "Myself Kiran, actually I am studying final year CSE.",
                "better_english": "Hi, I am Kiran, a final-year Computer Science student.",
            },
            {
                "id": "te_articles",
                "pattern": "Keep 'a / the' before project nouns",
                "native_note": "తెలుగులో articles లేవు, కానీ English లో 'a service', 'the bottleneck' లాగా singular nouns ముందు article తప్పనిసరి.",
                "common_slip": "We deployed microservice on Linux server.",
                "better_english": "I deployed a microservice on a Linux server.",
            },
            {
                "id": "te_tense_past",
                "pattern": "Stay in past tense for completed project stories",
                "native_note": "పూర్తయిన ప్రాజెక్ట్ గురించి చెప్పేటప్పుడు present మరియు past కలపకుండా ఒకే past tense వాడండి.",
                "common_slip": "Last semester I build a tracker and it reduces manual entry.",
                "better_english": "Last semester I built a tracker that reduced manual entry by 40%.",
            },
            {
                "id": "te_question_tag",
                "pattern": "Replace universal 'isn't it?' with natural check-ins",
                "native_note": "ప్రతి వాక్యం చివర 'isn't it?' అనకుండా 'Does that align with what you expected?' లాంటి స్పష్టమైన ప్రశ్న వాడండి.",
                "common_slip": "This index speeds up lookups, isn't it?",
                "better_english": "This index speeds up lookups—would you like me to check write overhead too?",
            },
            {
                "id": "te_redundant",
                "pattern": "Trim 'return back / repeat again / discuss about'",
                "native_note": "'return back', 'discuss about' లో రెండో పదం అవసరం లేదు — నేరుగా 'return', 'discuss' వాడండి.",
                "common_slip": "Let me explain about the API response and return back the status.",
                "better_english": "Let me explain the API response and return the status code cleanly.",
            },
        ],
    },
    "bn": {
        "code": "bn",
        "name": "Bengali",
        "native_name": "বাংলা",
        "region": "West Bengal, Tripura & East India",
        "intro": "Bengali-to-English clarity hints covering subject-verb agreement, crisp consonant endings, and concise technical clauses.",
        "hints": [
            {
                "id": "bn_sva",
                "pattern": "Match singular third-person verbs ('it handles / runs')",
                "native_note": "বাংলায় verb subject-এর number অনুযায়ী বদলায় না, কিন্তু ইংরেজিতে singular subject (the server / this query)-এর সাথে '-s' যোগ করুন।",
                "common_slip": "The worker process read from the queue and write logs.",
                "better_english": "The worker process reads from the queue and writes logs.",
            },
            {
                "id": "bn_stative",
                "pattern": "Use simple present for states ('I know / I prefer')",
                "native_note": "'জানা' বা 'পছন্দ করা'-এর জন্য 'am knowing / am preferring' না বলে সরাসরি 'I know / I prefer' বলুন।",
                "common_slip": "I am preferring SQLite for local prototypes.",
                "better_english": "I prefer SQLite for local prototypes.",
            },
            {
                "id": "bn_concise",
                "pattern": "Split long nested clauses into 2 crisp sentences",
                "native_note": "একটা লম্বা বাক্যে সব যুক্ত না করে প্রথমে মূল সিদ্ধান্ত বলুন, তারপর দ্বিতীয় বাক্যে trade-off ব্যাখ্যা করুন।",
                "common_slip": "So basically what happened was that when the load increased then the database became slow so we added cache.",
                "better_english": "Database latency spiked under load. I added a Redis cache and verified a 60% drop in read time.",
            },
            {
                "id": "bn_prepositions",
                "pattern": "Use exact engineering prepositions ('focus on / depend on')",
                "native_note": "'discuss about' বা 'stress on' না বলে সরাসরি 'discuss the trade-off' এবং 'emphasize reliability' ব্যবহার করুন।",
                "common_slip": "In this sprint we focused about error handling.",
                "better_english": "In this sprint I focused on error handling.",
            },
            {
                "id": "bn_ownership",
                "pattern": "Separate personal 'I' work from team 'we' context",
                "native_note": "দলের কাজ ('we') এক লাইনে বলেই নিজের নির্দিষ্ট অবদান ('I designed / I debugged') স্পষ্ট করে বলুন।",
                "common_slip": "We made the analytics module together.",
                "better_english": "Our team built the portal; specifically, I designed and tested the analytics API.",
            },
        ],
    },
    "mr": {
        "code": "mr",
        "name": "Marathi",
        "native_name": "मराठी",
        "region": "Maharashtra & Goa",
        "intro": "Marathi-to-English interview fluency checks covering clean tense endings, direct phrasing, and trimming filler loops.",
        "hints": [
            {
                "id": "mr_intro",
                "pattern": "Lead directly with 'I am [Name]' + role focus",
                "native_note": "'Myself...' ऐवजी थेट 'I am [Name]' ने आत्मविश्वासाने सुरुवात करा.",
                "common_slip": "Myself Aditya, I am pursuing B.Tech in Pune.",
                "better_english": "I am Aditya, a B.Tech Computer Science student focusing on backend systems.",
            },
            {
                "id": "mr_prep",
                "pattern": "Avoid literal 'regarding / about' clutter",
                "native_note": "'याबद्दल चर्चा' चे थेट भाषांतर 'discuss about' किंवा 'order for' करू नका — थेट 'discuss the schema' म्हणा.",
                "common_slip": "Let us discuss about how the queue handles retries.",
                "better_english": "Let us discuss how the queue handles retries.",
            },
            {
                "id": "mr_did_base",
                "pattern": "Keep base verb after 'didn't'",
                "native_note": "'didn't' नंतर नेहमी क्रियापदाचे मूळ रूप (first form) वापरा.",
                "common_slip": "I didn't knew about WAL checkpoints earlier.",
                "better_english": "I didn't know about WAL checkpoints earlier, so I benchmarked them locally.",
            },
            {
                "id": "mr_only_shift",
                "pattern": "Replace 'that only / here only' with crisp emphasis",
                "native_note": "मराठीतील '-च' साठी वाक्याच्या शेवटी 'only' लावण्याऐवजी 'right here' किंवा 'specifically' वापरा.",
                "common_slip": "I implemented the rate limiter in FastAPI only.",
                "better_english": "I implemented the rate limiter directly inside FastAPI.",
            },
            {
                "id": "mr_graduated",
                "pattern": "Say 'graduated' instead of 'passed out'",
                "native_note": "ग्लोबल इंटरव्ह्यूमध्ये 'passed out' ऐवजी नेहमी 'graduated from' वापरा.",
                "common_slip": "My mentor passed out in 2024.",
                "better_english": "My mentor graduated in 2024.",
            },
        ],
    },
    "kn": {
        "code": "kn",
        "name": "Kannada",
        "native_name": "ಕನ್ನಡ",
        "region": "Karnataka",
        "intro": "Kannada-to-English clarity hints tailored for Bengaluru product interviews: crisp articles, direct questions, and measurable ownership.",
        "hints": [
            {
                "id": "kn_articles",
                "pattern": "Use 'a / an / the' before technical nouns",
                "native_note": "ಕನ್ನಡದಲ್ಲಿ articles ಇಲ್ಲದ ಕಾರಣ, English ನಲ್ಲಿ 'a cache', 'an index', 'the database' ಎಂದು ಸ್ಪಷ್ಟವಾಗಿ ಹೇಳಿ.",
                "common_slip": "I added index to speed up query.",
                "better_english": "I added a composite index to speed up the query.",
            },
            {
                "id": "kn_stative",
                "pattern": "Use 'I have / I know' instead of continuous '-ing'",
                "native_note": "'ನನಗೆ ಗೊತ್ತಿದೆ / ಅನುಭವ ಇದೆ' ಎಂಬುದನ್ನು 'am knowing / am having' ಬದಲಿಗೆ ನೇರವಾಗಿ 'I know / I have' ಎಂದು ಹೇಳಿ.",
                "common_slip": "I am having hands-on experience in Docker.",
                "better_english": "I have hands-on experience with Docker.",
            },
            {
                "id": "kn_question",
                "pattern": "Lead clarifying questions with 'Should I / Could you'",
                "native_note": "ಪ್ರಶ್ನೆ ಕೇಳುವಾಗ 'I should handle duplicates?' ಬದಲಿಗೆ 'Should I handle duplicate inputs?' ಎಂದು ಕೇಳಿ.",
                "common_slip": "I should assume the input array is sorted?",
                "better_english": "Should I assume the input array is already sorted?",
            },
            {
                "id": "kn_only",
                "pattern": "Avoid trailing 'only' for emphasis",
                "native_note": "ಕನ್ನಡದ '-ಏ' ಒತ್ತಿಗಾಗಿ ಕೊನೆಯಲ್ಲಿ 'only' ಸೇರಿಸದೆ ನೇರವಾಗಿ 'specifically' ಅಥವಾ 'directly' ಬಳಸಿ.",
                "common_slip": "In Python only we wrote the parser.",
                "better_english": "I wrote the parser directly in Python.",
            },
            {
                "id": "kn_revert",
                "pattern": "Use 'follow up / reply' instead of 'revert back'",
                "native_note": "'revert back' ಬದಲಿಗೆ ವೃತ್ತಿಪರವಾಗಿ 'follow up' ಅಥವಾ 'get back to you' ಎಂದು ಬಳಸಿ.",
                "common_slip": "I will check the benchmark and revert back tomorrow.",
                "better_english": "I will run the benchmark and follow up tomorrow.",
            },
        ],
    },
}


def get_l1_transfer_pack(lang_code: str = "hi") -> dict[str, Any]:
    clean = str(lang_code or "hi").strip().lower()[:4]
    pack = REGIONAL_L1_TRANSFER_PACKS.get(clean) or REGIONAL_L1_TRANSFER_PACKS["hi"]
    languages = [
        {"code": code, "name": item["name"], "native_name": item["native_name"], "region": item["region"]}
        for code, item in REGIONAL_L1_TRANSFER_PACKS.items()
    ]
    return {
        "selected": pack["code"],
        "pack": pack,
        "languages": languages,
    }




# ============================================================================
# Phase 10E — B2B Campus / TPO Batch Readiness Dashboard,
# Faculty External Viva Grader CSV & Verifiable Readiness Dossier
# ============================================================================

def _safe_csv_cell(val: Any) -> str:
    """Neutralize spreadsheet formula injection (=, +, -, @, tab, CR) on CSV export."""
    s = str("" if val is None else val).replace("\r", " ").replace("\n", " ").strip()
    if s and s[0] in ("=", "+", "-", "@", "\t"):
        return "'" + s
    return s


def _compute_readiness_tier(
    *,
    sessions_completed: int,
    mocks_completed: int,
    resume_defended: bool,
    avg_filler_rate: float | None,
) -> str:
    if sessions_completed >= 2 and mocks_completed >= 1 and resume_defended and (avg_filler_rate is None or avg_filler_rate <= 6.0):
        return "Interview-Ready"
    if sessions_completed >= 1 or mocks_completed >= 1 or resume_defended:
        return "In Progress"
    return "Needs Activation"


def build_local_readiness_dossier(
    conn: sqlite3.Connection,
    *,
    college_name: str = "",
) -> dict[str, Any]:
    """Assemble a SHA-256-fingerprinted, privacy-safe Verifiable Readiness Dossier from local SQLite."""
    prof_row = conn.execute("SELECT display_name, branch, study_year, target_role, primary_goal FROM learner_profile WHERE id = 1").fetchone()
    profile = dict(prof_row) if prof_row else {}
    learner_name = str(profile.get("display_name") or "Prepped Learner").strip()
    branch = str(profile.get("branch") or "Engineering").strip()
    target_role = str(profile.get("target_role") or "Software / Engineering Role").strip()

    lessons_completed = int(
        conn.execute("SELECT COUNT(DISTINCT lesson_id) AS n FROM learning_events WHERE event_type = 'lesson_completed'").fetchone()["n"]
    )
    sessions_completed = int(
        conn.execute("SELECT COUNT(*) AS n FROM sessions WHERE status = 'completed'").fetchone()["n"]
    )
    career_completed = int(
        conn.execute("SELECT COUNT(*) AS n FROM career_sessions WHERE status = 'completed'").fetchone()["n"]
    )
    try:
        mocks_completed = int(
            conn.execute("SELECT COUNT(*) AS n FROM mock_interviews WHERE status = 'completed'").fetchone()["n"]
        )
    except sqlite3.OperationalError:
        mocks_completed = 0
    try:
        peer_mocks_rows = conn.execute(
            "SELECT id, title, interviewer_name, summary_json, created_at FROM peer_mock_sessions ORDER BY created_at DESC LIMIT 20"
        ).fetchall()
    except sqlite3.OperationalError:
        peer_mocks_rows = []
    try:
        projects_rows = conn.execute(
            "SELECT title, tech_stack, personal_role FROM learner_projects ORDER BY updated_at DESC LIMIT 8"
        ).fetchall()
    except sqlite3.OperationalError:
        projects_rows = []
    memory_reviews = int(conn.execute("SELECT COUNT(*) AS n FROM learning_memory_reviews").fetchone()["n"])

    # Compute distinct active dates for verifiable consistency
    active_dates: set[str] = set()
    for sql in (
        "SELECT substr(occurred_at, 1, 10) AS d FROM learning_events",
        "SELECT substr(COALESCE(completed_at, created_at), 1, 10) AS d FROM sessions",
        "SELECT substr(reviewed_at, 1, 10) AS d FROM learning_memory_reviews",
        "SELECT substr(COALESCE(completed_at, created_at), 1, 10) AS d FROM mock_interviews",
    ):
        try:
            for r in conn.execute(sql).fetchall():
                if r["d"]:
                    active_dates.add(str(r["d"]))
        except sqlite3.OperationalError:
            pass

    # Delivery metrics from recent answers (latest WPM & filler rate per 100 words)
    ans_rows = conn.execute(
        "SELECT answer_text, speaking_duration_seconds FROM answers ORDER BY rowid DESC LIMIT 25"
    ).fetchall()
    wpm_samples: list[float] = []
    total_words = 0
    total_fillers = 0
    for r in ans_rows:
        txt = str(r["answer_text"] or "").strip()
        words = [m.group(0) for m in _word_tokens(txt)]
        wc = len(words)
        total_words += wc
        total_fillers += sum(len(pat.findall(txt)) for _, pat in FILLER_PATTERNS)
        dur = r["speaking_duration_seconds"]
        if dur and float(dur) >= 4.0 and wc >= 6:
            wpm_samples.append(round((wc / float(dur)) * 60.0, 1))

    avg_filler_rate = round((total_fillers / total_words) * 100.0, 2) if total_words >= 10 else None
    latest_wpm = wpm_samples[0] if wpm_samples else None

    # Peer-validated strength badges
    peer_badge_counts: Counter[str] = Counter()
    for pm in peer_mocks_rows:
        try:
            sm = json.loads(pm["summary_json"] or "{}")
            for s in sm.get("strengths") or []:
                lbl = str(s.get("label") or "").strip()
                if lbl:
                    peer_badge_counts[lbl] += int(s.get("count") or 1)
        except (TypeError, json.JSONDecodeError):
            pass
    peer_badges = [{"label": lbl, "count": cnt} for lbl, cnt in peer_badge_counts.most_common(6)]

    total_mocks = career_completed + mocks_completed
    resume_defended = len(projects_rows) > 0 or total_mocks > 0
    tier = _compute_readiness_tier(
        sessions_completed=sessions_completed,
        mocks_completed=total_mocks,
        resume_defended=resume_defended,
        avg_filler_rate=avg_filler_rate,
    )

    body = {
        "dossier_format": "prepped-verifiable-readiness-dossier",
        "version": 1,
        "issued_at": _rw_now(),
        "institution": college_name.strip()[:120] or "Independent / Campus Learner",
        "learner": {
            "display_name": learner_name,
            "branch": branch,
            "study_year": profile.get("study_year"),
            "target_role": target_role,
        },
        "readiness_tier": tier,
        "metrics": {
            "active_practice_days": len(active_dates),
            "lessons_completed": lessons_completed,
            "spoken_sessions_completed": sessions_completed,
            "mock_interviews_completed": total_mocks,
            "peer_mocks_completed": len(peer_mocks_rows),
            "memory_reviews_completed": memory_reviews,
            "resume_or_project_defended": resume_defended,
            "latest_wpm": latest_wpm,
            "avg_filler_per_100_words": avg_filler_rate,
        },
        "defended_projects": [
            {"title": str(p["title"]), "tech_stack": str(p["tech_stack"] or ""), "personal_role": str(p["personal_role"] or "")}
            for p in projects_rows
        ],
        "peer_validated_badges": peer_badges,
        "privacy_attestation": {
            "local_first": True,
            "raw_audio_retained_on_server": False,
            "dpdp_policy_version": DPDP_POLICY_VERSION,
        },
    }
    fingerprint = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return {**body, "sha256_fingerprint": fingerprint}


def render_dossier_html(dossier: dict[str, Any]) -> str:
    """Render a self-contained, XSS-escaped static HTML Readiness Dossier suitable for recruiters or TPOs."""
    e = html_lib.escape
    learner = dossier.get("learner") or {}
    m = dossier.get("metrics") or {}
    projects_html = "".join(
        f"<li><strong>{e(p['title'])}</strong> ({e(p['tech_stack'])}) — {e(p['personal_role'])}</li>"
        for p in (dossier.get("defended_projects") or [])
    ) or "<li>No saved project briefs yet.</li>"
    badges_html = "".join(
        f"<span class='badge'>{e(b['label'])} ({int(b['count'])}×)</span>"
        for b in (dossier.get("peer_validated_badges") or [])
    ) or "<span class='muted'>Complete a 2-Person Peer Mock to earn human-verified badges.</span>"
    wpm_str = f"{m['latest_wpm']} WPM" if m.get("latest_wpm") is not None else "Not yet measured"
    filler_str = f"{m['avg_filler_per_100_words']} / 100 words" if m.get("avg_filler_per_100_words") is not None else "Not yet measured"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Prepped Readiness Dossier — {e(str(learner.get('display_name', 'Learner')))}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; background: #f6f4ef; color: #16211e; margin: 0; padding: 28px 16px; }}
  .sheet {{ max-width: 820px; margin: 0 auto; background: #fff; border: 1px solid #d9d6cc; border-radius: 16px; padding: 28px; box-shadow: 0 6px 24px rgba(15,30,25,.06); }}
  .kicker {{ font-size: 11px; letter-spacing: .09em; text-transform: uppercase; color: #176953; font-weight: 700; }}
  h1 {{ margin: 6px 0 4px; font-size: 1.8rem; }}
  .sub {{ color: #52615c; margin: 0 0 18px; }}
  .tier {{ display: inline-block; padding: 5px 12px; border-radius: 999px; background: #e6f4ef; color: #0f5642; font-weight: 700; font-size: 13px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin: 18px 0; }}
  .stat {{ background: #faf9f6; border: 1px solid #e7e4dc; border-radius: 10px; padding: 12px 14px; }}
  .stat strong {{ display: block; font-size: 1.35rem; color: #0f5642; }}
  .stat span {{ font-size: 12px; color: #52615c; }}
  .badge {{ display: inline-block; margin: 4px 6px 4px 0; padding: 5px 10px; border-radius: 999px; background: #eef6f3; border: 1px solid #b8ded2; color: #0f5642; font-size: 12.5px; font-weight: 600; }}
  .muted {{ color: #667570; font-size: 13px; }}
  .fp {{ margin-top: 22px; padding: 12px 14px; border-radius: 10px; background: #f3f5f4; font-family: ui-monospace, monospace; font-size: 11.5px; word-break: break-all; color: #364540; }}
</style>
</head>
<body>
  <main class="sheet">
    <div class="kicker">PREPPED VERIFIABLE READINESS DOSSIER · {e(str(dossier.get('institution', '')))}</div>
    <h1>{e(str(learner.get('display_name', 'Prepped Learner')))}</h1>
    <p class="sub">{e(str(learner.get('branch', '')))} · Target: {e(str(learner.get('target_role', '')))} · Issued {e(str(dossier.get('issued_at', '')))}</p>
    <span class="tier">Readiness Stage: {e(str(dossier.get('readiness_tier', '')))}</span>

    <section class="grid" aria-label="Verified practice metrics">
      <div class="stat"><strong>{int(m.get('active_practice_days', 0))}</strong><span>Active Practice Days</span></div>
      <div class="stat"><strong>{int(m.get('spoken_sessions_completed', 0))}</strong><span>Spoken Sessions</span></div>
      <div class="stat"><strong>{int(m.get('mock_interviews_completed', 0))}</strong><span>Mock Interviews</span></div>
      <div class="stat"><strong>{int(m.get('lessons_completed', 0))}</strong><span>Curriculum Lessons</span></div>
      <div class="stat"><strong>{e(wpm_str)}</strong><span>Latest Delivery Pace</span></div>
      <div class="stat"><strong>{e(filler_str)}</strong><span>Avg Filler Rate</span></div>
    </section>

    <h2>Defended Projects</h2>
    <ul>{projects_html}</ul>

    <h2>Peer &amp; Faculty Verified Signals</h2>
    <div>{badges_html}</div>

    <div class="fp">
      <strong>DPDP Privacy Attestation:</strong> Local-first SQLite proof · Zero raw audio retained on server · Policy {e(DPDP_POLICY_VERSION)}<br>
      <strong>SHA-256 Integrity Fingerprint:</strong> {e(str(dossier.get('sha256_fingerprint', '')))}
    </div>
  </main>
</body>
</html>
"""


def _cohort_summary_from_db(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    cohort = dict(row)
    members_rows = conn.execute(
        "SELECT * FROM campus_cohort_members WHERE cohort_id = ? ORDER BY mocks_completed DESC, sessions_completed DESC, display_name ASC",
        (cohort["id"],),
    ).fetchall()
    members: list[dict[str, Any]] = []
    dept_stats: dict[str, dict[str, Any]] = {}
    ready_count = 0
    in_progress_count = 0
    needs_act_count = 0
    resume_defended_count = 0
    filler_vals: list[float] = []
    wpm_vals: list[float] = []

    for mr in members_rows:
        md = dict(mr)
        md["resume_defended"] = bool(md["resume_defended"])
        tier = _compute_readiness_tier(
            sessions_completed=int(md["sessions_completed"]),
            mocks_completed=int(md["mocks_completed"]),
            resume_defended=md["resume_defended"],
            avg_filler_rate=md["avg_filler_rate"],
        )
        md["readiness_tier"] = tier
        members.append(md)

        if tier == "Interview-Ready":
            ready_count += 1
        elif tier == "In Progress":
            in_progress_count += 1
        else:
            needs_act_count += 1
        if md["resume_defended"]:
            resume_defended_count += 1
        if md["avg_filler_rate"] is not None:
            filler_vals.append(float(md["avg_filler_rate"]))
        if md["latest_wpm"] is not None:
            wpm_vals.append(float(md["latest_wpm"]))

        dept = str(md.get("department") or cohort["department"] or "General").strip() or "General"
        ds = dept_stats.setdefault(dept, {"department": dept, "students": 0, "interview_ready": 0, "resume_defended": 0})
        ds["students"] += 1
        if tier == "Interview-Ready":
            ds["interview_ready"] += 1
        if md["resume_defended"]:
            ds["resume_defended"] += 1

    total = len(members)
    return {
        **cohort,
        "member_count": total,
        "funnel": {
            "interview_ready": ready_count,
            "in_progress": in_progress_count,
            "needs_activation": needs_act_count,
            "resume_defended_pct": round((resume_defended_count / total) * 100.0, 1) if total else 0.0,
            "avg_filler_rate": round(sum(filler_vals) / len(filler_vals), 2) if filler_vals else None,
            "avg_wpm": round(sum(wpm_vals) / len(wpm_vals), 1) if wpm_vals else None,
        },
        "departments": sorted(dept_stats.values(), key=lambda x: (-x["students"], x["department"])),
        "members": members,
    }


def generate_cohort_naac_csv(cohort_summary: dict[str, Any]) -> str:
    """Export a NAAC / NBA / AICTE-ready CSV cohort readiness report with formula injection protection."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "College", "Cohort", "Invite Code", "Student Ref", "Student Name", "Department",
        "Readiness Stage", "Lessons Completed", "Spoken Sessions", "Mock Interviews",
        "Peer Debriefs", "Resume/Project Defended", "Avg Fillers / 100w", "Latest WPM",
        "Active Practice Days", "Dossier SHA-256",
    ])
    for m in cohort_summary.get("members") or []:
        writer.writerow([
            _safe_csv_cell(cohort_summary.get("college_name")),
            _safe_csv_cell(cohort_summary.get("cohort_name")),
            _safe_csv_cell(cohort_summary.get("invite_code")),
            _safe_csv_cell(m.get("student_ref")),
            _safe_csv_cell(m.get("display_name")),
            _safe_csv_cell(m.get("department")),
            _safe_csv_cell(m.get("readiness_tier")),
            int(m.get("lessons_completed") or 0),
            int(m.get("sessions_completed") or 0),
            int(m.get("mocks_completed") or 0),
            int(m.get("peer_mocks_completed") or 0),
            "Yes" if m.get("resume_defended") else "No",
            "" if m.get("avg_filler_rate") is None else m["avg_filler_rate"],
            "" if m.get("latest_wpm") is None else m["latest_wpm"],
            int(m.get("streak_days") or 0),
            _safe_csv_cell(m.get("dossier_fingerprint")),
        ])
    return buf.getvalue()


def generate_faculty_viva_csv(peer_mocks: list[dict[str, Any]], *, college_name: str = "") -> str:
    """Export Peer-Mock / External Viva debriefs into a NAAC / AICTE faculty assessment rubric CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Institution", "Session Date", "Viva / Mock Title", "Candidate Name", "Examiner / Peer",
        "Prompts Assessed", "Total Speaking Time (s)", "Verified Strengths", "Flagged Improvement Areas",
        "Examiner Summary Notes",
    ])
    for pm in peer_mocks:
        sm = pm.get("summary") or {}
        strengths = "; ".join(f"{s['label']} ({s['count']}x)" for s in (sm.get("strengths") or []))
        gaps = "; ".join(f"{g['label']} ({g['count']}x)" for g in (sm.get("gaps") or []))
        notes_joined = " | ".join(
            str(t.get("notes") or "").strip() for t in (pm.get("turns") or []) if str(t.get("notes") or "").strip()
        )
        writer.writerow([
            _safe_csv_cell(college_name or "Prepped Campus Viva"),
            _safe_csv_cell(str(pm.get("created_at") or "")[:10]),
            _safe_csv_cell(pm.get("title")),
            _safe_csv_cell(pm.get("candidate_name")),
            _safe_csv_cell(pm.get("interviewer_name")),
            int(sm.get("turn_count") or len(pm.get("turns") or [])),
            int(sm.get("total_duration_seconds") or 0),
            _safe_csv_cell(strengths or "None logged"),
            _safe_csv_cell(gaps or "None flagged"),
            _safe_csv_cell(notes_joined or sm.get("verdict_note", "")),
        ])
    return buf.getvalue()




# ============================================================================
# Phase 10F — Remote WebRTC Peer Rooms, 7-Day Placement Squads,
# In-App Voice/AI Model Manager, E2E Encrypted Sync & Managed Credit Adapter
# ============================================================================

WEBRTC_ROOM_TTL_SECONDS = 7200
_WEBRTC_ROOMS: dict[str, dict[str, Any]] = {}


def _prune_webrtc_rooms() -> None:
    now_ts = time.time()
    expired = [k for k, v in _WEBRTC_ROOMS.items() if now_ts - float(v.get("updated_ts", 0)) > WEBRTC_ROOM_TTL_SECONDS]
    for k in expired:
        _WEBRTC_ROOMS.pop(k, None)
    while len(_WEBRTC_ROOMS) > 64:
        oldest = min(_WEBRTC_ROOMS.items(), key=lambda kv: float(kv[1].get("updated_ts", 0)))[0]
        _WEBRTC_ROOMS.pop(oldest, None)


def _new_room_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(20):
        code = "".join(secrets.choice(alphabet) for _ in range(4))
        if code not in _WEBRTC_ROOMS:
            return code
    return secrets.token_hex(3).upper()


def _squad_summary_from_db(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    sq = dict(row)
    today_s = date.today().isoformat()
    m_rows = conn.execute(
        "SELECT * FROM placement_squad_members WHERE squad_id = ? ORDER BY streak_days DESC, member_name ASC",
        (sq["id"],),
    ).fetchall()
    members: list[dict[str, Any]] = []
    checked_today = 0
    for mr in m_rows:
        md = dict(mr)
        done_today = md["last_checkin_date"] == today_s
        if done_today:
            checked_today += 1
        md["checked_in_today"] = done_today
        members.append(md)
    total = len(members)
    return {
        **sq,
        "member_count": total,
        "checked_in_today": checked_today,
        "today_date": today_s,
        "summary_line": (
            f"{checked_today} of {total} squad member(s) completed today's rep."
            if total
            else "Add up to 4 friends to start a forgiving 7-day accountability squad."
        ),
        "members": members,
    }


def inspect_local_model_inventory(root_dir: Path | None = None) -> dict[str, Any]:
    """Scan local models/ directory and report readiness, disk size, and setup commands."""
    repo_root = root_dir or Path(__file__).resolve().parent.parent
    models_dir = repo_root / "models"

    def _dir_size_mb(p: Path) -> float:
        if not p.exists():
            return 0.0
        if p.is_file():
            return round(p.stat().st_size / (1024 * 1024), 1)
        total_b = 0
        for f in p.rglob("*"):
            if f.is_file():
                try:
                    total_b += f.stat().st_size
                except OSError:
                    pass
        return round(total_b / (1024 * 1024), 1)

    vosk_matches = list(models_dir.glob("vosk-model*")) if models_dir.is_dir() else []
    whisper_matches = [p for p in (models_dir.glob("ggml-*.bin") if models_dir.is_dir() else []) if p.is_file()]
    piper_matches = [p for p in (models_dir.glob("*.onnx") if models_dir.is_dir() else []) if "silero" not in p.name.lower() and "kokoro" not in p.name.lower()]
    kokoro_matches = [p for p in (models_dir.glob("*kokoro*") if models_dir.is_dir() else [])]
    silero_path = models_dir / "silero_vad.onnx"

    entries = [
        {
            "id": "vosk_stt",
            "name": "Vosk Small English STT",
            "category": "Speech-to-Text",
            "installed": bool(vosk_matches),
            "size_mb": round(sum(_dir_size_mb(p) for p in vosk_matches), 1),
            "ram_hint": "~180 MB RAM · runs on any CPU",
            "install_cmd": "bash scripts/setup_voice.sh",
            "path_hint": vosk_matches[0].name if vosk_matches else "models/vosk-model-small-en-in-0.4",
        },
        {
            "id": "whisper_cpp",
            "name": "Whisper.cpp Local STT (Optional)",
            "category": "Speech-to-Text",
            "installed": bool(whisper_matches),
            "size_mb": round(sum(_dir_size_mb(p) for p in whisper_matches), 1),
            "ram_hint": "~450 MB RAM · higher accuracy for technical terms",
            "install_cmd": "PREPPED_STT_ENGINE=whisper bash scripts/setup_voice.sh",
            "path_hint": whisper_matches[0].name if whisper_matches else "models/ggml-base.en.bin",
        },
        {
            "id": "piper_tts",
            "name": "Piper Neural Local TTS",
            "category": "Text-to-Speech",
            "installed": bool(piper_matches),
            "size_mb": round(sum(_dir_size_mb(p) for p in piper_matches), 1),
            "ram_hint": "~90 MB RAM · natural offline interviewer voice",
            "install_cmd": "bash scripts/setup_voice.sh",
            "path_hint": piper_matches[0].name if piper_matches else "models/en_US-lessac-medium.onnx",
        },
        {
            "id": "kokoro_tts",
            "name": "Kokoro-82M Neural TTS (Optional)",
            "category": "Text-to-Speech",
            "installed": bool(kokoro_matches),
            "size_mb": round(sum(_dir_size_mb(p) for p in kokoro_matches), 1),
            "ram_hint": "~300 MB RAM · expressive Apache-2.0 voice",
            "install_cmd": "PREPPED_TTS_ENGINE=kokoro bash scripts/setup_voice.sh",
            "path_hint": kokoro_matches[0].name if kokoro_matches else "models/kokoro-v1.0.onnx",
        },
        {
            "id": "silero_vad",
            "name": "Silero VAD ONNX (Optional)",
            "category": "Acoustic Fluency",
            "installed": silero_path.is_file(),
            "size_mb": _dir_size_mb(silero_path),
            "ram_hint": "~2 MB · adaptive PCM fallback always built in",
            "install_cmd": "bash scripts/setup_voice.sh",
            "path_hint": "models/silero_vad.onnx",
        },
        {
            "id": "ollama_llm",
            "name": "Local Ollama 1.5B (Optional / College LAN)",
            "category": "Conversational AI",
            "installed": False,
            "size_mb": 0.0,
            "ram_hint": "~1.1 GB RAM (qwen2.5:1.5b) or 0 MB via Cloud BYOK",
            "install_cmd": "ollama pull qwen2.5:1.5b",
            "path_hint": "http://127.0.0.1:11434",
        },
    ]
    installed_count = sum(1 for e in entries if e["installed"])
    total_mb = round(sum(float(e["size_mb"]) for e in entries), 1)
    return {
        "models_dir": str(models_dir),
        "installed_count": installed_count,
        "total_disk_mb": total_mb,
        "entries": entries,
        "note": "Prepped runs 100% offline in text + deterministic mode with 0 models installed; add Vosk + Piper for offline voice.",
    }


SYNC_ENVELOPE_FORMAT = "prepped-e2e-sync"
SYNC_ENVELOPE_VERSION = 1
SYNC_KDF_ITERATIONS = 120_000


def _xor_sha256_ctr(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
    """Pure-stdlib SHA-256 CTR stream cipher (zero external crypto dependencies)."""
    out = bytearray(len(data))
    offset = 0
    counter = 0
    total = len(data)
    while offset < total:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(8, "big")).digest()
        chunk_len = min(32, total - offset)
        for i in range(chunk_len):
            out[offset + i] = data[offset + i] ^ block[i]
        offset += chunk_len
        counter += 1
    return bytes(out)


def encrypt_sync_payload(payload: dict[str, Any], passphrase: str) -> dict[str, Any]:
    """Encrypt a JSON payload with PBKDF2-HMAC-SHA256 + SHA-256 CTR + Encrypt-then-MAC HMAC-SHA256."""
    pw = str(passphrase or "").strip()
    if len(pw) < 8:
        raise ValueError("Sync passphrase must be at least 8 characters.")
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, SYNC_KDF_ITERATIONS, dklen=64)
    enc_key, mac_key = derived[:32], derived[32:]
    ciphertext = _xor_sha256_ctr(enc_key, nonce, plaintext)
    tag = hmac.new(mac_key, b"prepped-sync-v1|" + salt + nonce + ciphertext, hashlib.sha256).hexdigest()
    return {
        "format": SYNC_ENVELOPE_FORMAT,
        "version": SYNC_ENVELOPE_VERSION,
        "kdf": "pbkdf2-hmac-sha256",
        "iterations": SYNC_KDF_ITERATIONS,
        "cipher": "sha256-ctr-hmac-sha256",
        "salt_b64": base64.b64encode(salt).decode("ascii"),
        "nonce_b64": base64.b64encode(nonce).decode("ascii"),
        "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
        "mac_hex": tag,
        "encrypted_at": _rw_now(),
    }


def decrypt_sync_payload(envelope: dict[str, Any], passphrase: str) -> dict[str, Any]:
    """Authenticate and decrypt a Prepped E2E encrypted sync envelope."""
    if not isinstance(envelope, dict) or envelope.get("format") != SYNC_ENVELOPE_FORMAT:
        raise ValueError("Not a valid Prepped E2E encrypted sync envelope.")
    pw = str(passphrase or "").strip()
    if len(pw) < 8:
        raise ValueError("Enter the 8+ character passphrase used to encrypt this sync bundle.")
    try:
        salt = base64.b64decode(str(envelope["salt_b64"]), validate=True)
        nonce = base64.b64decode(str(envelope["nonce_b64"]), validate=True)
        ciphertext = base64.b64decode(str(envelope["ciphertext_b64"]), validate=True)
        iterations = int(envelope.get("iterations", SYNC_KDF_ITERATIONS))
        mac_hex = str(envelope["mac_hex"]).lower()
    except Exception as exc:
        raise ValueError("Encrypted sync envelope is malformed or incomplete.") from exc
    if iterations < 10_000 or iterations > 500_000:
        raise ValueError("Unsupported KDF iteration count.")
    derived = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, iterations, dklen=64)
    enc_key, mac_key = derived[:32], derived[32:]
    expected_tag = hmac.new(mac_key, b"prepped-sync-v1|" + salt + nonce + ciphertext, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_tag, mac_hex):
        raise ValueError("Decryption failed — wrong passphrase or tampered sync file.")
    plaintext = _xor_sha256_ctr(enc_key, nonce, ciphertext)
    try:
        parsed = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise ValueError("Decrypted payload is not valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Decrypted sync payload must be a JSON object.")
    return parsed


MANAGED_CREDIT_PACKS: dict[str, dict[str, Any]] = {
    "PREP-PILOT-50": {"pack_name": "Campus Pilot Starter Pack", "credits": 50, "amount_inr": 0, "mode": "campus_pilot"},
    "PREP-SPRINT-99": {"pack_name": "7-Day Placement Sprint Pack (₹99 UPI)", "credits": 120, "amount_inr": 99, "mode": "upi_voucher"},
    "PREP-PRO-299": {"pack_name": "Placement Season Pro Pack (₹299 UPI)", "credits": 400, "amount_inr": 299, "mode": "upi_voucher"},
}


class WebRtcRoomCreateRequest(BaseModel):
    host_name: str = Field(default="Interviewer", max_length=80)
    deck_title: str = Field(default="Core Placement Round", max_length=140)
    offer_sdp: str = Field(default="", max_length=40_000)


class WebRtcSignalRequest(BaseModel):
    role: str = Field(pattern="^(host|guest)$")
    kind: str = Field(pattern="^(offer|answer|ice)$")
    payload: str = Field(min_length=1, max_length=40_000)


class SquadCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    target_goal: str = Field(default="7-Day 5-min Daily Rep", max_length=120)
    members: list[str] = Field(min_length=1, max_length=4)


class SquadCheckinRequest(BaseModel):
    member_name: str = Field(min_length=1, max_length=80)


class SyncEncryptRequest(BaseModel):
    passphrase: str = Field(min_length=8, max_length=200)
    include_dossier: bool = True


class SyncDecryptRequest(BaseModel):
    passphrase: str = Field(min_length=8, max_length=200)
    envelope: dict[str, Any]


class CreditRedeemRequest(BaseModel):
    voucher_code: str = Field(min_length=4, max_length=60)


class CohortCreateRequest(BaseModel):
    college_name: str = Field(min_length=2, max_length=120)
    cohort_name: str = Field(min_length=2, max_length=120)
    invite_code: str = Field(default="", max_length=40)
    department: str = Field(default="CSE", max_length=60)
    tpo_label: str = Field(default="Training & Placement Cell", max_length=100)
    assigned_pack_slug: str = Field(default="", max_length=80)
    assigned_due_date: str = Field(default="", max_length=20)


class CohortMemberSnapshot(BaseModel):
    student_ref: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=1, max_length=100)
    department: str = Field(default="CSE", max_length=60)
    lessons_completed: int = Field(default=0, ge=0, le=500)
    sessions_completed: int = Field(default=0, ge=0, le=2000)
    mocks_completed: int = Field(default=0, ge=0, le=2000)
    peer_mocks_completed: int = Field(default=0, ge=0, le=2000)
    resume_defended: bool = False
    avg_filler_rate: float | None = Field(default=None, ge=0.0, le=100.0)
    latest_wpm: float | None = Field(default=None, ge=20.0, le=350.0)
    streak_days: int = Field(default=0, ge=0, le=3650)
    dossier_fingerprint: str = Field(default="", max_length=80)


class CohortSnapshotImportRequest(BaseModel):
    snapshots: list[CohortMemberSnapshot] = Field(min_length=1, max_length=500)


class DsaCodeProbeRequest(BaseModel):
    code: str = Field(max_length=12000)
    language: str = Field(default="python", max_length=32)
    problem_title: str = Field(default="", max_length=160)


class SdCanvasProbeRequest(BaseModel):
    nodes: list[str] = Field(default_factory=list, max_length=24)
    notes: str = Field(default="", max_length=4000)


class BulletDiffItem(BaseModel):
    original: str = Field(default="", max_length=400)
    improved: str = Field(min_length=5, max_length=500)


class BulletDiffExportRequest(BaseModel):
    title: str = Field(default="Upgraded Resume Bullets", max_length=140)
    items: list[BulletDiffItem] = Field(min_length=1, max_length=20)


class StatefulTurnItem(BaseModel):
    prompt: str = Field(default="", max_length=600)
    answer_text: str = Field(default="", max_length=6000)


class StatefulProbeRequest(BaseModel):
    previous_turns: list[StatefulTurnItem] = Field(default_factory=list, max_length=12)
    current_transcript: str = Field(max_length=6000)
    current_prompt: str = Field(default="", max_length=1000)


class InterruptionCheckRequest(BaseModel):
    draft_text: str = Field(default="", max_length=6000)
    elapsed_seconds: int = Field(default=0, ge=0, le=3600)
    persona: str = Field(default="impatient_panelist", max_length=40)


class PackSignRequest(BaseModel):
    pack: dict[str, Any]
    publisher_id: str = Field(min_length=2, max_length=80)
    publisher_name: str = Field(default="", max_length=100)
    passphrase: str = Field(min_length=8, max_length=200)
    key_id: str = Field(default="v1", max_length=40)


class PackVerifyRequest(BaseModel):
    pack: dict[str, Any]
    passphrase: str = Field(default="", max_length=200)


class DpdpConsentRequest(BaseModel):
    scope: str = Field(min_length=2, max_length=60)
    granted: bool
    note: str = Field(default="", max_length=240)


class FunnelEventRequest(BaseModel):
    event_name: str = Field(min_length=2, max_length=60)
    surface: str = Field(default="app", max_length=40)


class PackImportRequest(BaseModel):
    pack: dict[str, Any]
    install_memory_cards: bool = True
    verify_passphrase: str = Field(default="", max_length=200)


class PeerTurnPayload(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)
    topic: str = Field(default="Question", max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=12)
    notes: str = Field(default="", max_length=2000)
    duration_seconds: int = Field(default=0, ge=0, le=1800)


class PeerMockSaveRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    candidate_name: str = Field(default="Candidate", max_length=80)
    interviewer_name: str = Field(default="Peer Interviewer", max_length=80)
    pack_title: str = Field(default="Core Placement Deck", max_length=140)
    turns: list[PeerTurnPayload] = Field(min_length=1, max_length=12)
    auto_queue_memory: bool = True


class ClaimFollowupRequest(BaseModel):
    transcript: str = Field(max_length=6000)
    question_prompt: str = Field(default="", max_length=1000)
    max_items: int = Field(default=3, ge=1, le=5)


class SharperRetakeRequest(BaseModel):
    transcript: str = Field(max_length=6000)
    retake_text: str | None = Field(default=None, max_length=6000)


class HabitProposalsRequest(BaseModel):
    transcript: str = Field(max_length=6000)
    source_title: str = Field(default="Speaking practice", max_length=200)
    max_cards: int = Field(default=4, ge=1, le=6)


class VerifyRecallRequest(BaseModel):
    front: str = Field(max_length=240)
    back: str = Field(max_length=2000)
    spoken_response: str = Field(max_length=2000)
    item_type: str = Field(default="phrase", max_length=40)


def create_realworld_router(db_path: Path) -> APIRouter:
    """Create FastAPI router for Phase 9A real-world spoken practice & closed-loop memory."""
    _ = db_path
    router = APIRouter(prefix="/api/realworld", tags=["realworld practice"])

    @router.post("/claim-followups")
    def post_claim_followups(payload: ClaimFollowupRequest) -> dict[str, Any]:
        return generate_claim_followups(
            payload.transcript,
            question_prompt=payload.question_prompt,
            max_items=payload.max_items,
        )

    @router.post("/sharper-retake")
    def post_sharper_retake(payload: SharperRetakeRequest) -> dict[str, Any]:
        return build_sharper_retake(
            payload.transcript,
            retake_text=payload.retake_text,
        )

    @router.post("/habit-proposals")
    def post_habit_proposals(payload: HabitProposalsRequest) -> dict[str, Any]:
        proposals = extract_spoken_habit_proposals(
            payload.transcript,
            source_title=payload.source_title,
            max_cards=payload.max_cards,
        )
        return {"proposals": proposals, "count": len(proposals)}

    @router.post("/verify-recall")
    def post_verify_recall(payload: VerifyRecallRequest) -> dict[str, Any]:
        return verify_memory_recall(
            front=payload.front,
            back=payload.back,
            spoken_response=payload.spoken_response,
            item_type=payload.item_type,
        )

    @router.post("/ingest-repo-bundle")
    def post_ingest_repo_bundle(payload: RepoBundleRequest) -> dict[str, Any]:
        return ingest_repo_bundle(
            project_name=payload.project_name,
            files=[{"path": f.path, "content": f.content} for f in payload.files],
        )

    @router.post("/ingest-repo-path")
    def post_ingest_repo_path(payload: RepoPathRequest) -> dict[str, Any]:
        try:
            return ingest_local_repo_path(payload.path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/resume-bullets/analyze")
    def post_analyze_resume_bullets(payload: ResumeBulletsAnalyzeRequest) -> dict[str, Any]:
        return analyze_resume_bullets(payload.resume_text, max_bullets=payload.max_bullets)

    @router.post("/resume-bullets/defend")
    def post_defend_resume_bullet(payload: ResumeBulletDefendRequest) -> dict[str, Any]:
        return defend_resume_bullet(bullet=payload.bullet, defense_text=payload.defense_text)

    @router.post("/honesty-check")
    def post_honesty_check(payload: HonestyCheckRequest) -> dict[str, Any]:
        return evaluate_honesty_response(payload.response_text)

    @router.get("/sprints")
    def get_sprints() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute(
                "SELECT * FROM interview_sprints ORDER BY created_at DESC LIMIT 20"
            ).fetchall()
        sprints = [_sprint_from_row(r) for r in rows]
        active = next((s for s in sprints if s["status"] == "active"), None)
        return {"sprints": sprints, "active_sprint": active}

    @router.post("/sprints", status_code=201)
    def post_sprint(payload: SprintCreateRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        try:
            date.fromisoformat(payload.interview_date.strip())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Use YYYY-MM-DD format for the interview date.") from exc

        skills, days = build_countdown_sprint_plan(
            company=payload.company.strip(),
            role=payload.role.strip(),
            interview_date=payload.interview_date.strip(),
            jd_text=payload.jd_text,
            resume_summary=payload.resume_summary,
        )
        sid = str(uuid4())
        now = _rw_now()
        with connect_database(Path(db_path)) as conn:
            conn.execute("UPDATE interview_sprints SET status = 'archived', updated_at = ? WHERE status = 'active'", (now,))
            conn.execute(
                """
                INSERT INTO interview_sprints
                    (id, company, role, interview_date, resume_summary, jd_text,
                     focus_skills_json, days_json, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    sid,
                    payload.company.strip()[:120],
                    payload.role.strip()[:120],
                    payload.interview_date.strip(),
                    payload.resume_summary.strip()[:6000],
                    payload.jd_text.strip()[:15000],
                    json.dumps(skills, ensure_ascii=False),
                    json.dumps(days, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            _sync_fsrs_target_date(conn, payload.interview_date.strip())
            row = conn.execute("SELECT * FROM interview_sprints WHERE id = ?", (sid,)).fetchone()
        return {
            "sprint": _sprint_from_row(row),
            "fsrs_synced": True,
            "note": f"Locked {len(days)}-day countdown sprint for {payload.company.strip()} and synced Memory's FSRS-6 target date cap.",
        }

    @router.post("/sprints/{sprint_id}/days/{day_number}/toggle")
    def post_toggle_sprint_day(sprint_id: str, day_number: int) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT * FROM interview_sprints WHERE id = ?", (sprint_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Sprint not found.")
            days = json.loads(row["days_json"] or "[]")
            matched = False
            for d in days:
                if int(d.get("day", -1)) == day_number:
                    d["completed"] = not bool(d.get("completed"))
                    matched = True
                    break
            if not matched:
                raise HTTPException(status_code=404, detail="Sprint day not found.")
            all_done = bool(days) and all(bool(d.get("completed")) for d in days)
            next_status = "completed" if all_done else "active"
            conn.execute(
                "UPDATE interview_sprints SET days_json = ?, status = ?, updated_at = ? WHERE id = ?",
                (json.dumps(days, ensure_ascii=False), next_status, _rw_now(), sprint_id),
            )
            updated = conn.execute("SELECT * FROM interview_sprints WHERE id = ?", (sprint_id,)).fetchone()
        return {"sprint": _sprint_from_row(updated)}

    @router.delete("/sprints/{sprint_id}", status_code=204)
    def delete_sprint(sprint_id: str) -> None:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM interview_sprints WHERE id = ?", (sprint_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Sprint not found.")
        return None

    @router.get("/autopsies")
    def get_autopsies() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute(
                "SELECT * FROM interview_autopsies ORDER BY created_at DESC LIMIT 30"
            ).fetchall()
        return {"autopsies": [_autopsy_from_row(r) for r in rows]}

    @router.post("/autopsies", status_code=201)
    def post_autopsy(payload: AutopsyCreateRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        q_dicts = [
            {
                "question": q.question.strip(),
                "what_i_said": q.what_i_said.strip(),
                "ideal_angle": q.ideal_angle.strip(),
            }
            for q in payload.stumped_questions
            if q.question.strip()
        ]
        if not q_dicts:
            raise HTTPException(status_code=400, detail="Add at least one stumped interview question.")
        recovery_qs, mem_cards = build_autopsy_recovery(
            company=payload.company.strip(),
            role=payload.role.strip(),
            round_name=payload.round_name.strip(),
            stumped_questions=q_dicts,
        )
        aid = str(uuid4())
        now = _rw_now()
        interview_dt = payload.interview_date.strip() or date.today().isoformat()
        queued_count = 0
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """
                INSERT INTO interview_autopsies
                    (id, company, role, round_name, interview_date,
                     questions_json, recovery_questions_json, memory_cards_json, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    aid,
                    payload.company.strip()[:120],
                    payload.role.strip()[:120],
                    payload.round_name.strip()[:120],
                    interview_dt[:20],
                    json.dumps(q_dicts, ensure_ascii=False),
                    json.dumps(recovery_qs, ensure_ascii=False),
                    json.dumps(mem_cards, ensure_ascii=False),
                    payload.notes.strip()[:2000],
                    now,
                ),
            )
            if payload.auto_queue_memory and mem_cards:
                queued_count = _insert_memory_cards_dedup(
                    conn,
                    mem_cards,
                    source_type="autopsy",
                    source_id=aid,
                    source_title=f"Autopsy · {payload.company.strip()} ({payload.round_name.strip()})",
                )
            row = conn.execute("SELECT * FROM interview_autopsies WHERE id = ?", (aid,)).fetchone()
        return {
            "autopsy": _autopsy_from_row(row),
            "memory_cards_queued": queued_count,
            "note": f"Logged {len(q_dicts)} question(s) into a Recovery Studio" + (f" and queued {queued_count} card(s) in FSRS-6 Memory." if queued_count else "."),
        }

    @router.delete("/autopsies/{autopsy_id}", status_code=204)
    def delete_autopsy(autopsy_id: str) -> None:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM interview_autopsies WHERE id = ?", (autopsy_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Autopsy log not found.")
        return None

    @router.post("/micro-prescriptions")
    def post_micro_prescriptions(payload: MicroPrescriptionRequest) -> dict[str, Any]:
        items = build_micro_prescriptions(
            rubric_feedback=payload.rubric_feedback,
            delivery_summary=payload.delivery_summary,
            grammar_signals=payload.grammar_signals,
            max_items=payload.max_items,
        )
        return {"prescriptions": items, "count": len(items)}

    @router.get("/tech-clarity-deck")
    def get_tech_clarity_deck() -> dict[str, Any]:
        return {
            "terms": list(TECH_CLARITY_DECK),
            "count": len(TECH_CLARITY_DECK),
            "categories": ["All", "Systems", "Databases", "DevOps & Web"],
            "note": "Focused on clear word stress and intelligibility for Indian engineering interviews—never accent erasure.",
        }

    @router.post("/commute-cue")
    def post_commute_cue(payload: CommuteCueRequest) -> dict[str, Any]:
        return build_commute_coaching_cue(
            payload.transcript,
            question_prompt=payload.question_prompt,
        )

    @router.get("/packs")
    def get_community_packs() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM community_packs ORDER BY installed_at DESC").fetchall()
        installed = [_pack_from_row(r) for r in rows]
        installed_slugs = {p["pack_slug"] for p in installed}
        builtins = [
            {
                "id": bp["id"],
                "title": bp["title"],
                "author": bp["author"],
                "version": bp["version"],
                "description": bp["description"],
                "tags": bp["tags"],
                "question_count": len(bp["studio"]["questions"]),
                "card_count": len(bp["memory_cards"]),
                "installed": bp["id"] in installed_slugs,
            }
            for bp in BUILTIN_COMMUNITY_PACKS
        ]
        return {"installed": installed, "builtins": builtins}

    @router.post("/packs/import", status_code=201)
    def post_import_pack(payload: PackImportRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        try:
            validated = validate_community_pack(payload.pack)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        ver_pub = ""
        if validated.get("signature"):
            ver = verify_community_pack_signature(validated, passphrase=payload.verify_passphrase or None)
            if payload.verify_passphrase and not ver["valid"]:
                raise HTTPException(status_code=400, detail=ver["note"])
            if ver["valid"]:
                ver_pub = ver["publisher_name"] or ver["publisher_id"]
        with connect_database(Path(db_path)) as conn:
            pack_obj, queued = _persist_validated_pack(
                conn,
                validated,
                install_memory_cards=payload.install_memory_cards,
                verified_publisher=ver_pub,
            )
        return {
            "pack": pack_obj,
            "memory_cards_queued": queued,
            "verified_publisher": pack_obj.get("verified_publisher", ""),
            "note": f"Installed '{pack_obj['title']}' ({pack_obj['question_count']} questions)"
            + (f" · Verified: {ver_pub}" if ver_pub else "")
            + (f" and added {queued} Memory card(s)." if queued else "."),
        }

    @router.post("/packs/install-builtin/{pack_slug}", status_code=201)
    def post_install_builtin_pack(pack_slug: str) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        match = next((bp for bp in BUILTIN_COMMUNITY_PACKS if bp["id"] == pack_slug), None)
        if match is None:
            raise HTTPException(status_code=404, detail="Built-in community pack not found.")
        signed = sign_community_pack(
            match,
            publisher_id=OFFICIAL_PACK_PUBLISHER_ID,
            publisher_name=OFFICIAL_PACK_PUBLISHER_NAME,
            passphrase=_OFFICIAL_PACK_VERIFICATION_TAG,
            key_id=OFFICIAL_PACK_KEY_ID,
        )
        with connect_database(Path(db_path)) as conn:
            pack_obj, queued = _persist_validated_pack(
                conn,
                signed,
                install_memory_cards=True,
                verified_publisher=OFFICIAL_PACK_PUBLISHER_NAME,
            )
        return {
            "pack": pack_obj,
            "memory_cards_queued": queued,
            "note": f"Installed '{pack_obj['title']}' locally" + (f" (+{queued} Memory cards)." if queued else "."),
        }

    @router.get("/packs/{pack_id}/export")
    def get_export_pack(pack_id: str) -> Response:
        initialize_realworld_database(Path(db_path))
        exported: dict[str, Any] | None = None
        with connect_database(Path(db_path)) as conn:
            row = conn.execute(
                "SELECT * FROM community_packs WHERE id = ? OR pack_slug = ?",
                (pack_id, pack_id),
            ).fetchone()
            if row is not None:
                p = _pack_from_row(row)
                exported = {
                    "format": PACK_FORMAT_NAME,
                    "format_version": PACK_FORMAT_VERSION,
                    "id": p["pack_slug"],
                    "title": p["title"],
                    "author": p["author"],
                    "version": p["version"],
                    "description": p["description"],
                    "tags": p["tags"],
                    "studio": p["studio"],
                    "memory_cards": p["memory_cards"],
                }
                if p.get("signature"):
                    exported["signature"] = p["signature"]
        if exported is None:
            match = next((bp for bp in BUILTIN_COMMUNITY_PACKS if bp["id"] == pack_id), None)
            if match is not None:
                exported = sign_community_pack(
                    match,
                    publisher_id=OFFICIAL_PACK_PUBLISHER_ID,
                    publisher_name=OFFICIAL_PACK_PUBLISHER_NAME,
                    passphrase=_OFFICIAL_PACK_VERIFICATION_TAG,
                    key_id=OFFICIAL_PACK_KEY_ID,
                )
        if exported is None:
            raise HTTPException(status_code=404, detail="Community pack not found.")
        slug = re.sub(r"[^a-z0-9-]+", "-", str(exported["id"]).lower()).strip("-") or "prepped-pack"
        return Response(
            content=json.dumps(exported, indent=2, ensure_ascii=False) + "\n",
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{slug}.prepped-pack.json"'},
        )

    @router.delete("/packs/{pack_id}", status_code=204)
    def delete_community_pack(pack_id: str) -> None:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM community_packs WHERE id = ? OR pack_slug = ?", (pack_id, pack_id))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Community pack not found.")
        return None

    @router.get("/peer-mocks")
    def get_peer_mocks() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM peer_mock_sessions ORDER BY created_at DESC LIMIT 30").fetchall()
        return {
            "peer_mocks": [_peer_mock_from_row(r) for r in rows],
            "checklist_signals": list(PEER_CHECKLIST_SIGNALS),
        }

    @router.post("/peer-mocks", status_code=201)
    def post_peer_mock(payload: PeerMockSaveRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        turns = [
            {
                "prompt": t.prompt.strip(),
                "topic": t.topic.strip(),
                "tags": list(dict.fromkeys(t.tags)),
                "notes": t.notes.strip(),
                "duration_seconds": t.duration_seconds,
            }
            for t in payload.turns
        ]
        summary, gap_cards = build_peer_mock_summary(turns)
        pmid = str(uuid4())
        now = _rw_now()
        queued = 0
        with connect_database(Path(db_path)) as conn:
            if payload.auto_queue_memory and gap_cards:
                queued = _insert_memory_cards_dedup(
                    conn,
                    gap_cards,
                    source_type="peer_mock",
                    source_id=pmid,
                    source_title=f"Peer Mock · {payload.title.strip()}",
                )
            conn.execute(
                """
                INSERT INTO peer_mock_sessions
                    (id, title, candidate_name, interviewer_name, pack_title,
                     turns_json, summary_json, memory_cards_queued, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pmid,
                    payload.title.strip()[:160],
                    payload.candidate_name.strip()[:80] or "Candidate",
                    payload.interviewer_name.strip()[:80] or "Peer Interviewer",
                    payload.pack_title.strip()[:140] or "Core Placement Deck",
                    json.dumps(turns, ensure_ascii=False),
                    json.dumps(summary, ensure_ascii=False),
                    queued,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM peer_mock_sessions WHERE id = ?", (pmid,)).fetchone()
        return {
            "peer_mock": _peer_mock_from_row(row),
            "memory_cards_queued": queued,
            "note": f"Saved peer debrief to History" + (f" and queued {queued} targeted FSRS-6 Memory card(s)." if queued else "."),
        }

    @router.delete("/peer-mocks/{peer_mock_id}", status_code=204)
    def delete_peer_mock(peer_mock_id: str) -> None:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM peer_mock_sessions WHERE id = ?", (peer_mock_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Peer mock debrief not found.")
        return None

    @router.post("/packs/sign")
    def post_sign_pack(payload: PackSignRequest) -> dict[str, Any]:
        try:
            signed = sign_community_pack(
                payload.pack,
                publisher_id=payload.publisher_id,
                publisher_name=payload.publisher_name,
                passphrase=payload.passphrase,
                key_id=payload.key_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "pack": signed,
            "signature": signed["signature"],
            "note": f"Signed pack cryptographically for publisher '{signed['signature']['publisher_name']}' (HMAC-SHA256).",
        }

    @router.post("/packs/verify-signature")
    def post_verify_pack_signature(payload: PackVerifyRequest) -> dict[str, Any]:
        try:
            return verify_community_pack_signature(payload.pack, passphrase=payload.passphrase or None)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/dpdp/status")
    def get_dpdp_status() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            consents, history = _current_dpdp_consents(conn)
        return {
            "policy_version": DPDP_POLICY_VERSION,
            "guarantees": [
                "100% local loopback storage (127.0.0.1) with private 0600/0700 filesystem permissions.",
                "Zero raw voice or video retention on disk or server (ephemeral RAM-only processing).",
                "Explicit per-scope consent ledger with instant withdrawal, JSON export, and full purge.",
            ],
            "consents": consents,
            "ledger_history": history,
        }

    @router.post("/dpdp/consent", status_code=201)
    def post_dpdp_consent(payload: DpdpConsentRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        valid_scopes = {s["scope"] for s in DPDP_CONSENT_SCOPES}
        if payload.scope not in valid_scopes:
            raise HTTPException(status_code=400, detail=f"Unsupported DPDP consent scope: {payload.scope}")
        now = _rw_now()
        cid = str(uuid4())
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """
                INSERT INTO dpdp_consent_ledger (id, scope, granted, policy_version, note, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (cid, payload.scope, 1 if payload.granted else 0, DPDP_POLICY_VERSION, payload.note.strip()[:240], now),
            )
            consents, history = _current_dpdp_consents(conn)
        return {
            "entry_id": cid,
            "scope": payload.scope,
            "granted": payload.granted,
            "consents": consents,
            "ledger_history": history,
            "note": f"Recorded DPDP consent ({'granted' if payload.granted else 'withdrawn'}) for '{payload.scope}'.",
        }

    @router.get("/dpdp/receipt")
    def get_dpdp_receipt() -> Response:
        initialize_realworld_database(Path(db_path))
        now = _rw_now()
        with connect_database(Path(db_path)) as conn:
            consents, history = _current_dpdp_consents(conn)
            inventory: dict[str, int] = {}
            for tbl in (
                "sessions", "answers", "learning_attempts", "learning_memory",
                "career_sessions", "mock_interviews", "interview_sprints",
                "interview_autopsies", "community_packs", "peer_mock_sessions",
                "dpdp_consent_ledger", "local_funnel_events",
            ):
                try:
                    inventory[tbl] = int(conn.execute(f'SELECT COUNT(*) AS n FROM "{tbl}"').fetchone()["n"])
                except sqlite3.OperationalError:
                    inventory[tbl] = 0
        receipt_body = {
            "receipt_type": "prepped-dpdp-compliance-receipt",
            "policy_version": DPDP_POLICY_VERSION,
            "issued_at": now,
            "data_residency": "Local device only (127.0.0.1 loopback SQLite)",
            "biometric_audio_stored": False,
            "biometric_video_stored": False,
            "consents": consents,
            "record_inventory": inventory,
            "recent_ledger_entries": history[:20],
        }
        fingerprint = hashlib.sha256(
            json.dumps(receipt_body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        receipt = {**receipt_body, "sha256_fingerprint": fingerprint}
        filename = "prepped-dpdp-receipt-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ".json"
        return Response(
            content=json.dumps(receipt, indent=2, ensure_ascii=False) + "\n",
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.post("/telemetry/event")
    def post_telemetry_event(payload: FunnelEventRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        if payload.event_name not in ALLOWED_FUNNEL_EVENTS:
            raise HTTPException(status_code=400, detail="Unsupported telemetry event name.")
        with connect_database(Path(db_path)) as conn:
            if not _is_funnel_telemetry_enabled(conn):
                return {"recorded": False, "reason": "Opt-in local funnel metrics are disabled in DPDP Privacy settings."}
            eid = str(uuid4())
            conn.execute(
                "INSERT INTO local_funnel_events (id, event_name, surface, recorded_at) VALUES (?, ?, ?, ?)",
                (eid, payload.event_name, payload.surface.strip()[:40] or "app", _rw_now()),
            )
        return {"recorded": True, "id": eid, "event_name": payload.event_name}

    @router.get("/telemetry/summary")
    def get_telemetry_summary() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            enabled = _is_funnel_telemetry_enabled(conn)
            rows = conn.execute(
                "SELECT event_name, COUNT(*) AS cnt FROM local_funnel_events GROUP BY event_name ORDER BY cnt DESC"
            ).fetchall()
            total = sum(int(r["cnt"]) for r in rows)
        counts = {r["event_name"]: int(r["cnt"]) for r in rows}
        return {
            "enabled": enabled,
            "total_events": total,
            "counts": counts,
            "privacy_note": "Strictly local anonymous event counters only — zero transcript text, names, or audio ever recorded.",
        }

    @router.delete("/telemetry", status_code=204)
    def delete_telemetry() -> None:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            conn.execute("DELETE FROM local_funnel_events")
        return None

    @router.post("/stateful-probe")
    def post_stateful_probe(payload: StatefulProbeRequest) -> dict[str, Any]:
        return analyze_stateful_turn_memory(
            previous_turns=[{"prompt": t.prompt, "answer_text": t.answer_text} for t in payload.previous_turns],
            current_transcript=payload.current_transcript,
            current_prompt=payload.current_prompt,
        )

    @router.post("/interruption-check")
    def post_interruption_check(payload: InterruptionCheckRequest) -> dict[str, Any]:
        return evaluate_ramble_interruption(
            draft_text=payload.draft_text,
            elapsed_seconds=payload.elapsed_seconds,
            persona=payload.persona,
        )

    @router.post("/dsa-code-probe")
    def post_dsa_code_probe(payload: DsaCodeProbeRequest) -> dict[str, Any]:
        return analyze_dsa_code_probe(
            payload.code,
            language=payload.language,
            problem_title=payload.problem_title,
        )

    @router.post("/sd-canvas-probe")
    def post_sd_canvas_probe(payload: SdCanvasProbeRequest) -> dict[str, Any]:
        return analyze_sd_canvas(payload.nodes, notes=payload.notes)

    @router.post("/resume-bullets/export")
    def post_export_resume_bullet_diffs(payload: BulletDiffExportRequest) -> dict[str, Any]:
        return export_resume_bullet_diffs(
            [{"original": i.original, "improved": i.improved} for i in payload.items],
            title=payload.title,
        )

    @router.get("/l1-transfer-pack")
    def api_get_l1_transfer_pack(lang: str = "hi") -> dict[str, Any]:
        return get_l1_transfer_pack(lang)

    @router.get("/dossier")
    def api_get_readiness_dossier(college_name: str = "") -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            dossier = build_local_readiness_dossier(conn, college_name=college_name)
        return {"dossier": dossier}

    @router.get("/dossier/export")
    def api_export_readiness_dossier(format: str = "html", college_name: str = "") -> Response:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            dossier = build_local_readiness_dossier(conn, college_name=college_name)
        slug = re.sub(r"[^a-z0-9-]+", "-", str(dossier["learner"]["display_name"]).lower()).strip("-") or "learner"
        if format.lower() == "json":
            return Response(
                content=json.dumps(dossier, indent=2, ensure_ascii=False) + "\n",
                media_type="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="prepped-dossier-{slug}.json"',
                    "Cache-Control": "no-store",
                },
            )
        html_out = render_dossier_html(dossier)
        return Response(
            content=html_out,
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="prepped-dossier-{slug}.html"',
                "Cache-Control": "no-store",
            },
        )

    @router.get("/viva-rubric/csv")
    def api_export_viva_rubric_csv(college_name: str = "") -> Response:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM peer_mock_sessions ORDER BY created_at DESC LIMIT 200").fetchall()
        peer_mocks = [_peer_mock_from_row(r) for r in rows]
        csv_text = generate_faculty_viva_csv(peer_mocks, college_name=college_name)
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="prepped-faculty-viva-rubric-naac.csv"',
                "Cache-Control": "no-store",
            },
        )

    @router.get("/campus/cohorts")
    def api_list_campus_cohorts() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM campus_cohorts ORDER BY created_at DESC LIMIT 30").fetchall()
            cohorts = [_cohort_summary_from_db(conn, r) for r in rows]
        return {"cohorts": cohorts}

    @router.post("/campus/cohorts", status_code=201)
    def api_create_campus_cohort(payload: CohortCreateRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        cid = str(uuid4())
        now = _rw_now()
        raw_code = payload.invite_code.strip().upper()
        if not raw_code:
            prefix = re.sub(r"[^A-Z0-9]+", "", payload.college_name.upper())[:4] or "CAMP"
            dept_part = re.sub(r"[^A-Z0-9]+", "", payload.department.upper())[:4] or "GEN"
            raw_code = f"{prefix}-{dept_part}-{cid[:4].upper()}"
        clean_code = re.sub(r"[^A-Z0-9-]+", "-", raw_code).strip("-")[:40]
        if len(clean_code) < 3:
            raise HTTPException(status_code=400, detail="Invite code must be at least 3 characters.")
        with connect_database(Path(db_path)) as conn:
            exists = conn.execute("SELECT id FROM campus_cohorts WHERE invite_code = ?", (clean_code,)).fetchone()
            if exists:
                raise HTTPException(status_code=409, detail=f"Invite code '{clean_code}' already exists.")
            conn.execute(
                """
                INSERT INTO campus_cohorts
                    (id, invite_code, college_name, cohort_name, department, tpo_label,
                     assigned_pack_slug, assigned_due_date, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    clean_code,
                    payload.college_name.strip()[:120],
                    payload.cohort_name.strip()[:120],
                    payload.department.strip()[:60] or "CSE",
                    payload.tpo_label.strip()[:100] or "Training & Placement Cell",
                    payload.assigned_pack_slug.strip()[:80],
                    payload.assigned_due_date.strip()[:20],
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM campus_cohorts WHERE id = ?", (cid,)).fetchone()
            summary = _cohort_summary_from_db(conn, row)
        return {
            "cohort": summary,
            "note": f"Created TPO cohort '{summary['cohort_name']}' with invite code {summary['invite_code']}.",
        }

    @router.post("/campus/cohorts/{cohort_id}/import-snapshots")
    def api_import_cohort_snapshots(cohort_id: str, payload: CohortSnapshotImportRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        now = _rw_now()
        with connect_database(Path(db_path)) as conn:
            cohort_row = conn.execute(
                "SELECT * FROM campus_cohorts WHERE id = ? OR invite_code = ?",
                (cohort_id, cohort_id.upper()),
            ).fetchone()
            if cohort_row is None:
                raise HTTPException(status_code=404, detail="Campus cohort not found.")
            real_cid = cohort_row["id"]
            imported = 0
            for snap in payload.snapshots:
                conn.execute(
                    """
                    INSERT INTO campus_cohort_members
                        (id, cohort_id, student_ref, display_name, department,
                         lessons_completed, sessions_completed, mocks_completed, peer_mocks_completed,
                         resume_defended, avg_filler_rate, latest_wpm, streak_days, dossier_fingerprint, imported_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(cohort_id, student_ref) DO UPDATE SET
                        display_name = excluded.display_name,
                        department = excluded.department,
                        lessons_completed = excluded.lessons_completed,
                        sessions_completed = excluded.sessions_completed,
                        mocks_completed = excluded.mocks_completed,
                        peer_mocks_completed = excluded.peer_mocks_completed,
                        resume_defended = excluded.resume_defended,
                        avg_filler_rate = excluded.avg_filler_rate,
                        latest_wpm = excluded.latest_wpm,
                        streak_days = excluded.streak_days,
                        dossier_fingerprint = excluded.dossier_fingerprint,
                        imported_at = excluded.imported_at
                    """,
                    (
                        str(uuid4()),
                        real_cid,
                        snap.student_ref.strip()[:80],
                        snap.display_name.strip()[:100],
                        snap.department.strip()[:60] or cohort_row["department"],
                        int(snap.lessons_completed),
                        int(snap.sessions_completed),
                        int(snap.mocks_completed),
                        int(snap.peer_mocks_completed),
                        1 if snap.resume_defended else 0,
                        snap.avg_filler_rate,
                        snap.latest_wpm,
                        int(snap.streak_days),
                        snap.dossier_fingerprint.strip()[:80],
                        now,
                    ),
                )
                imported += 1
            conn.execute("UPDATE campus_cohorts SET updated_at = ? WHERE id = ?", (now, real_cid))
            refreshed = conn.execute("SELECT * FROM campus_cohorts WHERE id = ?", (real_cid,)).fetchone()
            summary = _cohort_summary_from_db(conn, refreshed)
        return {
            "imported_count": imported,
            "cohort": summary,
            "note": f"Synced {imported} student readiness snapshot(s) into {summary['invite_code']}.",
        }

    @router.post("/campus/cohorts/{cohort_id}/enroll-self")
    def api_enroll_self_into_cohort(cohort_id: str) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            cohort_row = conn.execute(
                "SELECT * FROM campus_cohorts WHERE id = ? OR invite_code = ?",
                (cohort_id, cohort_id.upper()),
            ).fetchone()
            if cohort_row is None:
                raise HTTPException(status_code=404, detail="Campus cohort not found.")
            dossier = build_local_readiness_dossier(conn, college_name=cohort_row["college_name"])
        m = dossier["metrics"]
        learner = dossier["learner"]
        ref_id = re.sub(r"[^a-z0-9-]+", "-", str(learner["display_name"]).lower()).strip("-") or "local-student"
        snap = CohortMemberSnapshot(
            student_ref=f"local-{ref_id[:30]}",
            display_name=str(learner["display_name"]),
            department=str(learner["branch"] or cohort_row["department"]),
            lessons_completed=int(m["lessons_completed"]),
            sessions_completed=int(m["spoken_sessions_completed"]),
            mocks_completed=int(m["mock_interviews_completed"]),
            peer_mocks_completed=int(m["peer_mocks_completed"]),
            resume_defended=bool(m["resume_or_project_defended"]),
            avg_filler_rate=m["avg_filler_per_100_words"],
            latest_wpm=m["latest_wpm"],
            streak_days=int(m["active_practice_days"]),
            dossier_fingerprint=str(dossier["sha256_fingerprint"])[:16],
        )
        return api_import_cohort_snapshots(cohort_row["id"], CohortSnapshotImportRequest(snapshots=[snap]))

    @router.get("/campus/cohorts/{cohort_id}/report.csv")
    def api_export_cohort_naac_csv(cohort_id: str) -> Response:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            row = conn.execute(
                "SELECT * FROM campus_cohorts WHERE id = ? OR invite_code = ?",
                (cohort_id, cohort_id.upper()),
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Campus cohort not found.")
            summary = _cohort_summary_from_db(conn, row)
        csv_text = generate_cohort_naac_csv(summary)
        slug = re.sub(r"[^a-z0-9-]+", "-", str(summary["invite_code"]).lower()).strip("-") or "cohort"
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="prepped-naac-cohort-{slug}.csv"',
                "Cache-Control": "no-store",
            },
        )

    @router.delete("/campus/cohorts/{cohort_id}", status_code=204)
    def api_delete_campus_cohort(cohort_id: str) -> None:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM campus_cohorts WHERE id = ? OR invite_code = ?", (cohort_id, cohort_id.upper()))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Campus cohort not found.")
        return None

    @router.post("/webrtc/rooms", status_code=201)
    def api_create_webrtc_room(payload: WebRtcRoomCreateRequest) -> dict[str, Any]:
        _prune_webrtc_rooms()
        code = _new_room_code()
        now_ts = time.time()
        room = {
            "room_code": code,
            "host_name": payload.host_name.strip()[:80] or "Interviewer",
            "deck_title": payload.deck_title.strip()[:140] or "Core Placement Round",
            "offer_sdp": payload.offer_sdp.strip(),
            "answer_sdp": "",
            "host_ice": [],
            "guest_ice": [],
            "created_at": _rw_now(),
            "updated_ts": now_ts,
        }
        _WEBRTC_ROOMS[code] = room
        return {
            "room": {k: v for k, v in room.items() if k != "updated_ts"},
            "note": f"Created P2P signaling room {code}. Share this 4-character code with your mock partner (audio/video flows peer-to-peer, never through the server).",
        }

    @router.get("/webrtc/rooms/{room_code}")
    def api_get_webrtc_room(room_code: str) -> dict[str, Any]:
        _prune_webrtc_rooms()
        code = room_code.strip().upper()
        room = _WEBRTC_ROOMS.get(code)
        if room is None:
            raise HTTPException(status_code=404, detail=f"WebRTC room '{code}' not found or expired.")
        return {"room": {k: v for k, v in room.items() if k != "updated_ts"}}

    @router.post("/webrtc/rooms/{room_code}/signal")
    def api_post_webrtc_signal(room_code: str, payload: WebRtcSignalRequest) -> dict[str, Any]:
        _prune_webrtc_rooms()
        code = room_code.strip().upper()
        room = _WEBRTC_ROOMS.get(code)
        if room is None:
            raise HTTPException(status_code=404, detail=f"WebRTC room '{code}' not found or expired.")
        if payload.kind == "offer":
            room["offer_sdp"] = payload.payload.strip()
        elif payload.kind == "answer":
            room["answer_sdp"] = payload.payload.strip()
        elif payload.kind == "ice":
            bucket = "host_ice" if payload.role == "host" else "guest_ice"
            if len(room[bucket]) < 40:
                room[bucket].append(payload.payload.strip())
        room["updated_ts"] = time.time()
        return {"ok": True, "room": {k: v for k, v in room.items() if k != "updated_ts"}}

    @router.delete("/webrtc/rooms/{room_code}", status_code=204)
    def api_delete_webrtc_room(room_code: str) -> None:
        _WEBRTC_ROOMS.pop(room_code.strip().upper(), None)
        return None

    @router.get("/squads")
    def api_list_squads() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM placement_squads ORDER BY created_at DESC LIMIT 15").fetchall()
            squads = [_squad_summary_from_db(conn, r) for r in rows]
        return {"squads": squads}

    @router.post("/squads", status_code=201)
    def api_create_squad(payload: SquadCreateRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        cleaned_members: list[str] = []
        for m in payload.members:
            nm = str(m or "").strip()[:80]
            if nm and nm not in cleaned_members:
                cleaned_members.append(nm)
        if not cleaned_members:
            raise HTTPException(status_code=400, detail="Add at least 1 squad member name (up to 4).")
        sid = str(uuid4())
        code = f"SQUAD-{secrets.token_hex(2).upper()}"
        now = _rw_now()
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                "INSERT INTO placement_squads (id, squad_code, name, target_goal, created_at) VALUES (?, ?, ?, ?, ?)",
                (sid, code, payload.name.strip()[:100], payload.target_goal.strip()[:120], now),
            )
            for nm in cleaned_members[:4]:
                conn.execute(
                    "INSERT INTO placement_squad_members (id, squad_id, member_name, streak_days, last_checkin_date, created_at) VALUES (?, ?, ?, 0, '', ?)",
                    (str(uuid4()), sid, nm, now),
                )
            row = conn.execute("SELECT * FROM placement_squads WHERE id = ?", (sid,)).fetchone()
            squad = _squad_summary_from_db(conn, row)
        return {"squad": squad, "note": f"Created 7-Day Placement Squad '{squad['name']}' ({squad['squad_code']})."}

    @router.post("/squads/{squad_id}/checkin")
    def api_squad_checkin(squad_id: str, payload: SquadCheckinRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        today_s = date.today().isoformat()
        with connect_database(Path(db_path)) as conn:
            sq_row = conn.execute(
                "SELECT * FROM placement_squads WHERE id = ? OR squad_code = ?",
                (squad_id, squad_id.upper()),
            ).fetchone()
            if sq_row is None:
                raise HTTPException(status_code=404, detail="Placement squad not found.")
            mem = conn.execute(
                "SELECT * FROM placement_squad_members WHERE squad_id = ? AND lower(member_name) = lower(?)",
                (sq_row["id"], payload.member_name.strip()),
            ).fetchone()
            if mem is None:
                raise HTTPException(status_code=404, detail="Squad member not found.")
            if mem["last_checkin_date"] != today_s:
                conn.execute(
                    "UPDATE placement_squad_members SET streak_days = streak_days + 1, last_checkin_date = ? WHERE id = ?",
                    (today_s, mem["id"]),
                )
            squad = _squad_summary_from_db(conn, sq_row)
        return {"squad": squad, "note": f"Logged today's 5-min rep for {payload.member_name.strip()}!"}

    @router.get("/squads/{squad_id}/snapshot")
    def api_export_squad_snapshot(squad_id: str) -> Response:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            sq_row = conn.execute(
                "SELECT * FROM placement_squads WHERE id = ? OR squad_code = ?",
                (squad_id, squad_id.upper()),
            ).fetchone()
            if sq_row is None:
                raise HTTPException(status_code=404, detail="Placement squad not found.")
            squad = _squad_summary_from_db(conn, sq_row)
        return Response(
            content=json.dumps({"format": "prepped-placement-squad", "version": 1, "squad": squad}, indent=2, ensure_ascii=False) + "\n",
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{squad["squad_code"].lower()}.json"'},
        )

    @router.delete("/squads/{squad_id}", status_code=204)
    def api_delete_squad(squad_id: str) -> None:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM placement_squads WHERE id = ? OR squad_code = ?", (squad_id, squad_id.upper()))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Placement squad not found.")
        return None

    @router.get("/models/inventory")
    def api_get_model_inventory() -> dict[str, Any]:
        return inspect_local_model_inventory()

    @router.post("/sync/encrypt")
    def api_encrypt_sync_bundle(payload: SyncEncryptRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            dossier = build_local_readiness_dossier(conn) if payload.include_dossier else {}
            sprints = [dict(r) for r in conn.execute("SELECT * FROM interview_sprints ORDER BY created_at DESC LIMIT 10").fetchall()]
            mem_rows = [dict(r) for r in conn.execute("SELECT id, item_type, front, back, due_at, repetitions FROM learning_memory WHERE status = 'active' LIMIT 200").fetchall()]
        bundle = {
            "exported_at": _rw_now(),
            "dossier": dossier,
            "sprints": sprints,
            "active_memory_cards": mem_rows,
        }
        try:
            envelope = encrypt_sync_payload(bundle, payload.passphrase)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "envelope": envelope,
            "note": "Encrypted locally with PBKDF2-HMAC-SHA256 + Encrypt-then-MAC. Safe to store in Drive/Telegram Saved Messages for cross-device sync.",
        }

    @router.post("/sync/decrypt")
    def api_decrypt_sync_bundle(payload: SyncDecryptRequest) -> dict[str, Any]:
        try:
            decrypted = decrypt_sync_payload(payload.envelope, payload.passphrase)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "verified": True,
            "summary": {
                "exported_at": decrypted.get("exported_at"),
                "memory_card_count": len(decrypted.get("active_memory_cards") or []),
                "sprint_count": len(decrypted.get("sprints") or []),
                "learner_name": (decrypted.get("dossier") or {}).get("learner", {}).get("display_name", "Learner"),
            },
            "payload": decrypted,
        }

    @router.get("/credits/status")
    def api_credits_status() -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM credit_ledger ORDER BY recorded_at DESC LIMIT 30").fetchall()
        history = [dict(r) for r in rows]
        balance = sum(int(r["credits_delta"]) for r in history)
        return {
            "offline_core_price_inr": 0,
            "credit_balance": max(0, balance),
            "available_packs": [
                {"code": code, **meta} for code, meta in MANAGED_CREDIT_PACKS.items()
            ],
            "history": history,
            "note": "Offline core & BYOK remain ₹0 forever. Optional UPI Sprint Credit Vouchers (₹99–₹299) unlock managed AI coaching without API key setup.",
        }

    @router.post("/credits/redeem", status_code=201)
    def api_credits_redeem(payload: CreditRedeemRequest) -> dict[str, Any]:
        initialize_realworld_database(Path(db_path))
        code = payload.voucher_code.strip().upper()
        pack = MANAGED_CREDIT_PACKS.get(code)
        if pack is None:
            raise HTTPException(status_code=400, detail="Unrecognized voucher code. Try PREP-PILOT-50 for local campus pilot testing.")
        with connect_database(Path(db_path)) as conn:
            dup = conn.execute("SELECT id FROM credit_ledger WHERE voucher_code = ?", (code,)).fetchone()
            if dup:
                raise HTTPException(status_code=409, detail=f"Voucher '{code}' has already been redeemed on this device.")
            conn.execute(
                """
                INSERT INTO credit_ledger (id, voucher_code, pack_name, credits_delta, amount_inr, provider_mode, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid4()), code, pack["pack_name"], int(pack["credits"]), int(pack["amount_inr"]), pack["mode"], _rw_now()),
            )
            rows = conn.execute("SELECT * FROM credit_ledger ORDER BY recorded_at DESC LIMIT 30").fetchall()
        balance = sum(int(r["credits_delta"]) for r in rows)
        return {
            "redeemed": True,
            "voucher_code": code,
            "credits_added": int(pack["credits"]),
            "credit_balance": balance,
            "note": f"Redeemed {pack['pack_name']} (+{pack['credits']} managed AI credits).",
        }

    return router
