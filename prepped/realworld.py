"""Deterministic real-world spoken practice, claim probing, sharper retakes,
auto-captured habit proposals, and voice-verified FSRS recall (Phase 9A).

Design principles:
- 100% local and deterministic: works offline with zero cloud API keys.
- Evidence-anchored: every follow-up quotes an exact span from the learner's text.
- Honest boundaries: never invents CEFR levels, accent scores, or placement odds.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

from fastapi import APIRouter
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

    return router
