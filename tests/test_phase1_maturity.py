"""Phase 1 maturity & TDP sprint backend verification tests."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from prepped.ai_provider import (
    COACHING_JSON_SCHEMA,
    call_cloud_provider,
    create_ai_router,
    initialize_ai_database,
    parse_structured_ai_output,
    redact_pii,
)
from prepped.database import initialize_database
from prepped.main import create_app
from prepped.speaking_analytics import (
    analyze_transcript,
    compare_attempts,
    compute_mattr,
    compute_mtld,
    compute_word_diff,
)


def test_phase1_mattr_mtld_indian_english_l1_and_star_beats() -> None:
    sample = (
        "Myself Alok, I am believing that local latency is a major bottleneck. "
        "I am B.Tech student and I am having two projects. First, I built a FastAPI endpoint "
        "and chose SQLite instead of PostgreSQL because local speed mattered. "
        "Wait no I verified zero errors with automated tests, isn't it? You are waiting? "
        "Yesterday I go to lab and we must pay attention on validation."
    )
    a = analyze_transcript(sample, duration_seconds=25.0, pause_count=1, silence_seconds=1.1)
    assert a["mattr"] is not None and 0.0 < a["mattr"] <= 1.0
    assert a["mtld"] is not None and a["mtld"] > 1.0
    assert a["self_repair_total"] >= 1
    assert "first" in a["signposting_markers"]
    assert "instead of" in a["signposting_markers"]

    rule_ids = {g["rule_id"] for g in a["grammar_observations"]}
    assert {
        "myself_intro",
        "stative_progressive",
        "missing_article",
        "progressive_have",
        "invariant_question_tag",
        "uninverted_question",
        "subject_verb_tense",
        "preposition_transfer",
    }.issubset(rule_ids)

    beats = {b["beat_id"]: b for b in a["star_beats"]}
    assert beats["constraint_problem"]["found"] is True
    assert beats["personal_ownership"]["found"] is True
    assert beats["tradeoff_alternative"]["found"] is True
    assert beats["verified_outcome"]["found"] is True

    # Short text should safely return None for MATTR/MTLD rather than crashing.
    assert compute_mattr(["one", "two"]) is None
    assert compute_mtld(["one", "two"]) is None


def test_phase1_word_level_attempt_diff_and_compare_attempts() -> None:
    segments = compute_word_diff(
        "Um basically we did the API and I am having SQLite.",
        "I built the SQLite API cleanly and verified it with automated tests.",
    )
    assert any(seg["op"] == "delete" and "basically" in seg["text"].lower() for seg in segments)
    assert any(seg["op"] == "insert" and "verified" in seg["text"].lower() for seg in segments)

    prev_fb = {
        "attempt_number": 1,
        "total_words": 10,
        "delivery_summary": {"total_fillers": 2, "grammar_hint_count": 2, "average_mattr": 0.72},
        "rubric_feedback": [{"criterion_id": "role", "label": "Personal role", "status": "try_next"}],
        "question_feedback": [{"question_id": "q1", "prompt": "Role?", "answer_text": "Um we did the backend."}],
    }
    curr_fb = {
        "attempt_number": 2,
        "total_words": 12,
        "delivery_summary": {"total_fillers": 0, "grammar_hint_count": 0, "average_mattr": 0.89},
        "rubric_feedback": [{"criterion_id": "role", "label": "Personal role", "status": "evidence_found"}],
        "question_feedback": [{"question_id": "q1", "prompt": "Role?", "answer_text": "I built and tested the FastAPI backend."}],
    }
    cmp_out = compare_attempts(prev_fb, curr_fb)
    assert cmp_out["metrics"]["grammar_hint_delta"] == -2
    assert cmp_out["metrics"]["mattr_delta"] == 0.17
    assert len(cmp_out["word_diffs"]) == 1
    assert any(seg["op"] == "insert" for seg in cmp_out["word_diffs"][0]["segments"])


def test_phase1_pii_redactor_structured_ai_and_response_cache(tmp_path: Path) -> None:
    scrub = redact_pii(
        "I am Alok Kumar (Roll No: 25TEC2CS141, ERP 46900). Email alok.dev@example.edu, phone +91 98765 43210, https://alokthakur.me",
        learner_name="Alok Kumar",
    )
    assert scrub["total_redacted"] >= 5
    assert "[EMAIL]" in scrub["redacted_text"]
    assert "[PHONE]" in scrub["redacted_text"]
    assert "[URL]" in scrub["redacted_text"]
    assert "[ROLL_NO]" in scrub["redacted_text"]
    assert "[NAME]" in scrub["redacted_text"]
    assert "alok.dev@example.edu" not in scrub["redacted_text"]
    assert "98765" not in scrub["redacted_text"]

    # Verify Gemini & Groq structured schema payloads
    captured: list[dict] = []

    def _mock_gemini(url, headers, payload, timeout):
        captured.append(payload)
        structured = {
            "strengths": ["Named your specific backend ownership."],
            "clarifications": ["Mention one edge case you tested."],
            "rewrites": [
                {
                    "original": "I am having two projects.",
                    "clearer": "I have built two projects.",
                    "why": "Use simple present 'have' for completed projects.",
                }
            ],
            "followup_question": "How did you verify database migration safety?",
        }
        return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(structured)}]}}]}

    def _mock_groq(url, headers, payload, timeout):
        captured.append(payload)
        structured = {"questions": [{"topic": "SQLite", "prompt": "Why SQLite over Postgres?", "tip": "State constraints."}]}
        return 200, {"choices": [{"message": {"content": json.dumps(structured)}}]}

    raw_g = call_cloud_provider("gemini", "gemini-2.5-flash", "k", "sys", "usr", response_schema=COACHING_JSON_SCHEMA, http_post=_mock_gemini)
    assert captured[0]["generationConfig"]["responseMimeType"] == "application/json"
    assert "responseSchema" in captured[0]["generationConfig"]
    formatted, parsed = parse_structured_ai_output(raw_g, "transcript_feedback")
    assert parsed is not None
    assert parsed["rewrites"][0]["clearer"] == "I have built two projects."
    assert "I have built two projects." in formatted

    call_cloud_provider("groq", "llama-3.3-70b-versatile", "k", "sys", "usr", response_schema=COACHING_JSON_SCHEMA, http_post=_mock_groq)
    assert captured[1]["response_format"]["type"] == "json_schema"
    assert captured[1]["response_format"]["json_schema"]["strict"] is True

    # Verify /api/ai/redact and local caching (second identical assist call hits cache, does not consume quota)
    db_file = tmp_path / "ai_phase1.sqlite3"
    initialize_database(db_file)
    initialize_ai_database(db_file)
    call_count = {"n": 0}

    def _counting_gemini(url, headers, payload, timeout):
        call_count["n"] += 1
        return _mock_gemini(url, headers, payload, timeout)

    mini_app = FastAPI()
    mini_app.include_router(create_ai_router(db_file, http_post=_counting_gemini))
    with TestClient(mini_app) as client:
        red = client.post("/api/ai/redact", json={"text": "Contact me at test@example.com or 9876543210."})
        assert red.status_code == 200
        assert "[EMAIL]" in red.json()["redacted_text"]
        assert "[PHONE]" in red.json()["redacted_text"]

        client.post("/api/ai/key", json={"provider": "gemini", "api_key": "fake-key-123"})
        client.put("/api/ai/config", json={"enabled": True, "provider": "gemini", "model": "gemini-2.5-flash", "consent_acknowledged": True, "daily_request_limit": 5})

        body = {"task": "transcript_feedback", "content": "I am having two SQLite projects.", "context": "Project", "consent_confirmed": True}
        first = client.post("/api/ai/assist", json=body)
        assert first.status_code == 200
        assert first.json()["cached"] is False
        assert first.json()["structured"]["rewrites"][0]["clearer"] == "I have built two projects."
        assert first.json()["requests_today"] == 1

        second = client.post("/api/ai/assist", json=body)
        assert second.status_code == 200
        assert second.json()["cached"] is True
        assert second.json()["requests_today"] == 1
        assert call_count["n"] == 1


def test_phase1_precision_3x60_drill_and_unified_history(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "phase1_career.sqlite3")
    with TestClient(app) as client:
        started = client.post("/api/career/mocks", json={"mode": "precision_3x60", "time_limit_seconds": 240})
        assert started.status_code == 201
        mock = started.json()["mock"]
        assert mock["question_count"] == 3
        assert mock["questions"][0]["id"] == "precision_3x60_r1"
        assert all(q["suggested_seconds"] == 60 for q in mock["questions"])

        r1 = client.post(
            f"/api/career/mocks/{mock['id']}/respond",
            json={
                "question_id": "precision_3x60_r1",
                "answer_text": "Myself Alok and I am having a local SQLite app that we built for practice.",
                "elapsed_seconds": 55,
                "speaking_duration_seconds": 50.0,
            },
        )
        assert r1.status_code == 200
        r2 = client.post(
            f"/api/career/mocks/{mock['id']}/respond",
            json={
                "question_id": "precision_3x60_r2",
                "answer_text": "I built a local SQLite practice app for students who needed offline speaking rehearsal.",
                "elapsed_seconds": 115,
                "speaking_duration_seconds": 52.0,
            },
        )
        assert r2.status_code == 200
        r3 = client.post(
            f"/api/career/mocks/{mock['id']}/respond",
            json={
                "question_id": "precision_3x60_r3",
                "answer_text": "I built a local-first SQLite practice app instead of a cloud server because offline privacy mattered, and verified reliability with automated tests.",
                "elapsed_seconds": 175,
                "speaking_duration_seconds": 54.0,
            },
        )
        assert r3.status_code == 200
        debrief = r3.json()["debrief"]
        assert any("3×60 Precision Polish" in s for s in debrief["strengths"])
        assert any("3×60 Lexical variety" in s for s in debrief["strengths"])

        overview = client.get("/api/progress/overview").json()
        assert any(
            item.get("subtype") == "mock" and "3×60 Precision Polish" in item.get("title", "")
            for item in overview["recent_activity"]
        )
