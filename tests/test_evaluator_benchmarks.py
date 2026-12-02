"""100-Case Golden Deterministic Evaluator Benchmark Suite (Phase 10A).

Verifies precision, recall, and zero-regression guardrails across all 7 real-world
evaluators before every release—runs 100% locally in < 1 second.
"""
from __future__ import annotations

import pytest

from prepped.realworld import (
    analyze_resume_bullets,
    build_sharper_retake,
    defend_resume_bullet,
    evaluate_honesty_response,
    extract_spoken_habit_proposals,
    generate_claim_followups,
    sign_community_pack,
    validate_community_pack,
    verify_community_pack_signature,
    verify_memory_recall,
)

CLAIM_CASES = [
    ("We stored all practice sessions inside SQLite on disk.", "sqlite_concurrency"),
    ("I added Redis caching in front of our product catalog.", "caching_redis"),
    ("We migrated the analytics schema to PostgreSQL with B-tree indexes.", "database_indexing"),
    ("Background jobs run through Celery workers on a message queue.", "async_queues"),
    ("Our FastAPI endpoints handled concurrent requests with rate limiting.", "api_scale_latency"),
    ("We used Whisper and Gemini embeddings for voice transcription.", "ml_llm_pipeline"),
    ("We packaged the backend in Docker containers deployed via GitHub Actions.", "docker_deploy"),
    ("Users authenticate with JWT sessions and strict CSRF protection.", "auth_security"),
    ("I wrote Playwright and pytest regression tests for every route.", "testing_reliability"),
    ("We built the student portal and deployed it for college events.", "passive_team_claim"),
    ("The memcached cache reduced repeated reads during peak hours.", "caching_redis"),
    ("Our MySQL query latency dropped after adding a composite index.", "database_indexing"),
    ("Webhooks push tasks into an asyncio background worker.", "async_queues"),
    ("Express API throughput stayed steady under load.", "api_scale_latency"),
    ("Local Vosk and Piper models run offline without cloud inference.", "ml_llm_pipeline"),
    ("Podman and systemd restart the service automatically on Linux.", "docker_deploy"),
    ("We encrypted local data and bound the server to loopback 0600.", "auth_security"),
    ("Automated unit test benchmarks confirmed zero regressions.", "testing_reliability"),
    ("I organized the student club schedule cleanly for our semester.", "unquantified_impact"),
    ("I reduced manual scheduling work by 40% across 200 students.", "rejected_alternative"),
]


@pytest.mark.parametrize("transcript,expected_id", CLAIM_CASES)
def test_benchmark_claim_followups(transcript: str, expected_id: str) -> None:
    res = generate_claim_followups(transcript, max_items=3)
    ids = [item["id"] for item in res["followups"]]
    assert expected_id in ids, f"Expected {expected_id} in {ids} for: {transcript}"


SHARPER_CASES = [
    ("Basically, I am having two years of Python experience.", "I have two years of Python experience", True),
    ("Myself Alok and I built a local app.", "I am Alok", True),
    ("We will revert back after testing.", "revert", True),
    ("Let us discuss about the caching architecture.", "discuss the caching", True),
    ("I passed out from Jaipur university last year.", "graduated from", True),
    ("The team comprises of four backend developers.", "comprises four", True),
    ("We didn't built a custom parser for that.", "didn't build", True),
    ("I didn't wrote unit tests initially.", "didn't write", True),
    ("It is more better than polling every second.", "better than polling", True),
    ("Please return back the response immediately.", "return the response", True),
    ("Um, actually, I designed the SQLite schema.", "I designed the SQLite schema", False),
    ("You know, I literally tested every API route.", "I tested every API route", False),
    ("I am student working on Linux security tools.", "I am a student", False),
    ("We need to cope up with sudden traffic spikes.", "cope with", False),
    ("Pay attention on the database write lock.", "pay attention to", False),
]


@pytest.mark.parametrize("raw,expected_sub,check_retake", SHARPER_CASES)
def test_benchmark_sharper_retake(raw: str, expected_sub: str, check_retake: bool) -> None:
    res = build_sharper_retake(raw)
    assert expected_sub.lower() in res["target_phrasing"].lower(), res
    if check_retake:
        ver = build_sharper_retake(raw, retake_text="Specifically, I built and verified: " + res["target_phrasing"])
        assert ver["retake_verification"]["passed"] is True, ver


HABIT_CASES = [
    ("I am having three backend projects in Python.", "correction"),
    ("I am understanding how mutex locks work now.", "correction"),
    ("Myself Rohan from third year CSE.", "correction"),
    ("We will discuss about the trade-off tomorrow.", "correction"),
    ("I didn't tested the failure path yet.", "correction"),
    ("We tested the endpoint, isn't it?", "correction"),
    ("You are deploying the container tonight?", "correction"),
    ("I am software engineer focusing on backend.", "correction"),
    ("Yesterday I build a small CLI tool.", "correction"),
    ("I passed out from college in May.", "correction"),
    ("We built the dashboard and worked on the database.", "correction"),
    ("Basically the server runs locally and basically handles requests.", "phrase"),
    ("Um the cache warms up and um cuts latency.", "phrase"),
    ("Actually we added indexes and actually it helped.", "phrase"),
    ("This module manages incoming student requests across multiple views in the local application and formats each summary row into clean cards for the final review screen with consistent spacing and clear labels across desktop screens.", "phrase"),
]


@pytest.mark.parametrize("text,expected_type", HABIT_CASES)
def test_benchmark_habit_proposals(text: str, expected_type: str) -> None:
    props = extract_spoken_habit_proposals(text)
    assert len(props) >= 1, f"No proposals for: {text}"
    assert any(p["item_type"] == expected_type for p in props), props


RECALL_CASES = [
    ("Instead of: I am having", "I have two years of backend experience.", "I have two years of backend experience", "correction", {"good", "easy"}),
    ("Instead of: I am having", "I have two years of backend experience.", "I am having two years of backend experience", "correction", {"again"}),
    ("Instead of: Myself Alok", "I am Alok, a final-year CSE student.", "Myself Alok from CSE", "correction", {"again"}),
    ("Instead of: Myself Alok", "I am Alok, a final-year CSE student.", "I am Alok a final-year CSE student", "correction", {"good", "easy"}),
    ("Trade-off opener", "I chose SQLite over Postgres because offline setup mattered.", "I chose SQLite over Postgres because offline setup mattered", "phrase", {"easy"}),
    ("Trade-off opener", "I chose SQLite over Postgres because offline setup mattered.", "SQLite offline setup", "phrase", {"again", "hard"}),
    ("Trade-off opener", "I chose SQLite over Postgres because offline setup mattered.", "", "phrase", {"again"}),
    ("Debugging verb", "I diagnosed the root cause using regression logs.", "I diagnosed the root cause using regression logs", "phrase", {"easy"}),
    ("Debugging verb", "I diagnosed the root cause using regression logs.", "um basically I diagnosed the root cause using regression logs", "phrase", {"hard"}),
    ("Honest boundary", "I haven't used Kafka in production, so let me reason from fundamentals.", "I haven't used Kafka in production so let me reason from fundamentals", "phrase", {"good", "easy"}),
    ("Index trade-off", "Indexes speed up reads but add B-tree write overhead.", "The index trade-off is that indexes speed up reads but add B-tree write overhead", "concept", {"good", "easy"}),
    ("Index trade-off", "Indexes speed up reads but add B-tree write overhead.", "something about databases", "concept", {"again"}),
    ("Discuss fix", "Let us discuss the API contract directly.", "Let us discuss about the API contract", "correction", {"again"}),
    ("Discuss fix", "Let us discuss the API contract directly.", "Let us discuss the API contract directly", "correction", {"easy"}),
    ("Verification close", "I verified the fix with automated regression tests.", "I verified the fix with automated tests", "phrase", {"good", "easy"}),
]


@pytest.mark.parametrize("front,back,spoken,itype,allowed_ratings", RECALL_CASES)
def test_benchmark_memory_recall(front: str, back: str, spoken: str, itype: str, allowed_ratings: set[str]) -> None:
    res = verify_memory_recall(front=front, back=back, spoken_response=spoken, item_type=itype)
    assert res["suggested_rating"] in allowed_ratings, res


BULLET_AUDIT_CASES = [
    ("- Worked on backend APIs for student portal.", "needs_defense", "vague_verb"),
    ("- Helped with frontend React pages.", "needs_defense", "vague_verb"),
    ("- Responsible for database tables.", "needs_defense", "vague_verb"),
    ("- Assisted in testing the web app.", "needs_defense", "vague_verb"),
    ("- Built a FastAPI service for campus tracking.", "needs_defense", "missing_metric"),
    ("- We developed a chat application in Python.", "needs_defense", "passive_ownership"),
    ("- Built a FastAPI cache cutting p95 latency by 35% across 80 automated tests.", "grounded", None),
    ("- Designed 12 SQLite tables verified by 200 pytest cases.", "grounded", None),
    ("- Implemented async worker queue handling 500 requests per minute.", "grounded", None),
    ("- Refactored legacy SQL queries to cut load time from 900ms to 120ms.", "grounded", None),
]


@pytest.mark.parametrize("bullet,expected_status,expected_flag", BULLET_AUDIT_CASES)
def test_benchmark_resume_bullet_audit(bullet: str, expected_status: str, expected_flag: str | None) -> None:
    res = analyze_resume_bullets(bullet)
    assert res["count"] == 1
    b = res["bullets"][0]
    assert b["status"] == expected_status, b
    if expected_flag:
        assert any(f["code"] == expected_flag for f in b["flags"]), b


BULLET_DEFEND_CASES = [
    ("Worked on APIs.", "I built 5 FastAPI routes on SQLite instead of MongoDB and verified them with 25 pytest tests.", True),
    ("Helped with UI.", "I refactored the CSS layout to remove mobile overflow and verified it across 10 Playwright tests.", True),
    ("Worked on DB.", "I added composite indexes because list queries stalled and cut latency from 400ms to 30ms.", True),
    ("Built app.", "It worked fine on my laptop.", False),
    ("Built app.", "Too short.", False),
]


@pytest.mark.parametrize("bullet,defense,expected_pass", BULLET_DEFEND_CASES)
def test_benchmark_resume_bullet_defense(bullet: str, defense: str, expected_pass: bool) -> None:
    res = defend_resume_bullet(bullet=bullet, defense_text=defense)
    assert res["passed"] is expected_pass, res


HONESTY_CASES = [
    ("I haven't used eBPF in production yet, so let me reason from fundamentals and check the docs to verify.", True, True, True, False),
    ("I don't know Kafka's exact broker internals, conceptually it is like a durable log, and I would benchmark it.", True, True, True, False),
    ("To be honest, that is outside my direct experience, so I would prototype and profile it first.", True, False, True, False),
    ("I am not sure about the exact number, I won't guess, let me explain the bottleneck from fundamentals.", True, True, False, False),
    ("Obviously it definitely handles 100% of traffic easily with zero issues.", False, False, False, True),
    ("Of course I always tune production settings easily without checking anything.", False, False, False, True),
    ("I haven't worked with Kubernetes yet, though from what I know about containers I can reason about rolling updates and verify in docs.", True, True, True, False),
    ("I do not know the p99 at 50k users, I cannot claim unmeasured numbers, so I would run a load test to measure latency.", True, True, True, False),
    ("Yes.", False, False, False, False),
    ("I have not used Raft directly, conceptually quorum trades latency for consistency, and I would inspect documentation.", True, True, True, False),
]


@pytest.mark.parametrize("text,exp_b,exp_fp,exp_v,exp_bluff", HONESTY_CASES)
def test_benchmark_honesty_evaluator(text: str, exp_b: bool, exp_fp: bool, exp_v: bool, exp_bluff: bool) -> None:
    res = evaluate_honesty_response(text)
    assert res["honest_boundary"] is exp_b, res
    assert res["first_principles"] is exp_fp, res
    assert res["verification_plan"] is exp_v, res
    assert res["bluff_warning"] is exp_bluff, res


VALID_BASE_PACK = {
    "format": "prepped-community-pack",
    "format_version": 1,
    "id": "bench-pack",
    "title": "Benchmark Pack",
    "author": "QA",
    "version": "1.0.0",
    "description": "Clean test pack.",
    "tags": ["qa"],
    "studio": {"role": "Panel", "questions": [{"id": "q1", "topic": "T", "prompt": "Explain trade-offs."}]},
    "memory_cards": [{"item_type": "phrase", "front": "Trade-off", "back": "Chose X over Y because Z."}],
}


def test_benchmark_pack_security_1_valid_accepted() -> None:
    assert validate_community_pack(VALID_BASE_PACK)["id"] == "bench-pack"


def test_benchmark_pack_security_2_rejects_script_tag() -> None:
    bad = {**VALID_BASE_PACK, "title": "<script>evil()</script>"}
    with pytest.raises(ValueError):
        validate_community_pack(bad)


def test_benchmark_pack_security_3_rejects_javascript_uri() -> None:
    bad = {**VALID_BASE_PACK, "description": "Click javascript:alert(1)"}
    with pytest.raises(ValueError):
        validate_community_pack(bad)


def test_benchmark_pack_security_4_rejects_onerror_attr() -> None:
    bad = {**VALID_BASE_PACK, "description": "<img onerror=alert(1)>"}
    with pytest.raises(ValueError):
        validate_community_pack(bad)


def test_benchmark_pack_security_5_rejects_eval_call() -> None:
    bad = {**VALID_BASE_PACK, "description": "run eval('1+1')"}
    with pytest.raises(ValueError):
        validate_community_pack(bad)


def test_benchmark_pack_security_6_rejects_unknown_root_key() -> None:
    bad = {**VALID_BASE_PACK, "shell_cmd": "whoami"}
    with pytest.raises(ValueError):
        validate_community_pack(bad)


def test_benchmark_pack_security_7_rejects_wrong_format() -> None:
    bad = {**VALID_BASE_PACK, "format": "evil-pack"}
    with pytest.raises(ValueError):
        validate_community_pack(bad)


def test_benchmark_pack_security_8_rejects_empty_questions() -> None:
    bad = {**VALID_BASE_PACK, "studio": {"role": "Panel", "questions": []}}
    with pytest.raises(ValueError):
        validate_community_pack(bad)


def test_benchmark_pack_security_9_valid_hmac_signature() -> None:
    signed = sign_community_pack(VALID_BASE_PACK, publisher_id="club-1", publisher_name="CSE Club", passphrase="club-key-2026")
    ver = verify_community_pack_signature(signed, passphrase="club-key-2026")
    assert ver["valid"] is True and ver["publisher_name"] == "CSE Club"


def test_benchmark_pack_security_10_rejects_tampered_hmac_signature() -> None:
    signed = sign_community_pack(VALID_BASE_PACK, publisher_id="club-1", publisher_name="CSE Club", passphrase="club-key-2026")
    tampered = {**signed, "description": "Injected different text"}
    ver = verify_community_pack_signature(tampered, passphrase="club-key-2026")
    assert ver["valid"] is False
