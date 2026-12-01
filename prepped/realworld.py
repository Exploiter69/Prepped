"""Deterministic real-world spoken practice, claim probing, sharper retakes,
auto-captured habit proposals, and voice-verified FSRS recall (Phase 9A).

Design principles:
- 100% local and deterministic: works offline with zero cloud API keys.
- Evidence-anchored: every follow-up quotes an exact span from the learner's text.
- Honest boundaries: never invents CEFR levels, accent scores, or placement odds.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from prepped.database import connect_database

from fastapi import APIRouter, HTTPException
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
        has_number = bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:%|ms|s|sec|seconds|x|mb|gb|kb|users|requests|qps|tests)\b", cleaned, re.I))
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


def ingest_repo_bundle(
    *,
    project_name: str = "",
    files: list[dict[str, str]],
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
            "adversarial_questions": [],
            "note": "No readable text manifests or README files were found. Select a project folder or paste your README.",
        }

    readme_title = ""
    readme_summary = ""
    sql_tables: list[str] = []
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
        "adversarial_questions": adversarial_questions[:6],
        "note": f"Scanned {len(safe_files)} safe project file(s) locally (skipped {len(skipped_secrets)} sensitive file(s)). Review and edit every field so it reflects your true personal work.",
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
    return ingest_repo_bundle(project_name=root.name, files=collected)


VAGUE_VERB_RE = re.compile(
    r"^(?:worked\s+on|helped(?:\s+with)?|assisted(?:\s+in|\s+with)?|handled|responsible\s+for|involved\s+in|participated\s+in|did)\b",
    re.I,
)
METRIC_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%|(?:ms|s|sec|seconds|min|minutes|x|kb|mb|gb|users?|requests?|qps|rps|(?:automated\s+)?tests?|endpoints?|tables?|files?|rows?|days?|weeks?|months?)\b)",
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
            r"\bI\s+(?:built|designed|implemented|wrote|tested|created|engineered|debugged|fixed|migrated|refactored|configured|owned|led|verified|reduced|optimized|optimised)\b",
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
"""


def _rw_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rw_norm_front(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).casefold().split())


def initialize_realworld_database(db_path: Path) -> None:
    """Create Phase 9C real-world sprint and autopsy tables idempotently."""
    with connect_database(Path(db_path)) as conn:
        conn.executescript(REALWORLD_TABLES_SQL)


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

    return router
