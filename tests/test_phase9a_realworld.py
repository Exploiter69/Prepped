"""Unit and FastAPI integration tests for Phase 9A real-world spoken practice."""
from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase9a.sqlite3")
    return TestClient(app)


def test_claim_followups_quote_exact_technical_claims(tmp_path: Path) -> None:
    client = _client(tmp_path)
    resp = client.post(
        "/api/realworld/claim-followups",
        json={
            "transcript": "We built a FastAPI backend on SQLite and added Redis caching to cut latency.",
            "question_prompt": "Explain your project architecture.",
            "max_items": 3,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["followups"]) >= 2
    assert any(item["id"] == "sqlite_concurrency" and "SQLite" in item["matched_claim"] for item in body["followups"])


def test_sharper_retake_strips_fillers_and_verifies_retake(tmp_path: Path) -> None:
    client = _client(tmp_path)
    resp = client.post(
        "/api/realworld/sharper-retake",
        json={
            "transcript": "Basically, I am having two years of experience and we built the API.",
            "retake_text": "I have two years of experience, and specifically I built and tested the API endpoints.",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "I have two years of experience" in data["target_phrasing"]
    assert data["needs_ownership_addon"] is True
    assert data["retake_verification"]["passed"] is True


def test_habit_proposals_and_feedback_integration(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        session = client.post("/api/sessions", json={"scenario_id": "self-introduction-60s"}).json()
        sid = session["id"]
        idx = 0
        while session.get("current_question"):
            q = session["current_question"]
            text = (
                "Myself Alok and basically I am having experience in Python and basically we didn't tested it."
                if idx == 0
                else "I built and verified the local service with automated tests."
            )
            r = client.post(f"/api/sessions/{sid}/answers", json={"question_id": q["id"], "answer_text": text})
            assert r.status_code == 200
            session = r.json()
            idx += 1

        fb = client.get(f"/api/sessions/{sid}/feedback").json()
        assert len(fb["habit_proposals"]) >= 2
        assert any("I am [Name]" in h["front"] or "I have" in h["front"] for h in fb["habit_proposals"])
        assert fb["sharper_retake"]["target_phrasing"]


def test_verify_memory_recall_rates_honestly(tmp_path: Path) -> None:
    client = _client(tmp_path)
    good = client.post(
        "/api/realworld/verify-recall",
        json={
            "front": "Instead of: I am having experience",
            "back": "I have two years of experience building backend APIs.",
            "spoken_response": "I have two years of experience building backend APIs",
            "item_type": "correction",
        },
    ).json()
    assert good["suggested_rating"] in {"good", "easy"}

    again = client.post(
        "/api/realworld/verify-recall",
        json={
            "front": "Instead of: I am having experience",
            "back": "I have two years of experience building backend APIs.",
            "spoken_response": "I am having two years of experience",
            "item_type": "correction",
        },
    ).json()
    assert again["suggested_rating"] == "again"
