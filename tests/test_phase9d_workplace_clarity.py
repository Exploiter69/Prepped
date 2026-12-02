"""Unit and FastAPI integration tests for Phase 9D Workplace Scenarios, Micro-Prescriptions & Clarity Coach."""
from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase9d.sqlite3")
    return TestClient(app)


def test_five_workplace_engineering_scenarios_load_and_validate(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        resp = client.get("/api/scenarios")
        assert resp.status_code == 200
        ids = {item["id"] for item in resp.json()["scenarios"]}
        for expected in (
            "daily-standup-45s",
            "pr-code-review-pushback",
            "production-incident-update",
            "cold-recruiter-screen",
            "ctc-offer-negotiation",
        ):
            assert expected in ids, expected
            detail = client.get(f"/api/scenarios/{expected}")
            assert detail.status_code == 200
            assert len(detail.json()["questions"]) >= 3


def test_feedback_includes_just_in_time_micro_prescriptions(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        session = client.post("/api/sessions", json={"scenario_id": "daily-standup-45s"}).json()
        sid = session["id"]
        while session.get("current_question"):
            q = session["current_question"]
            r = client.post(
                f"/api/sessions/{sid}/answers",
                json={"question_id": q["id"], "answer_text": "Basically um we worked on stuff yesterday."},
            )
            assert r.status_code == 200
            session = r.json()

        fb = client.get(f"/api/sessions/{sid}/feedback").json()
        rxs = fb.get("micro_prescriptions", [])
        assert len(rxs) >= 1
        assert all(rx.get("lesson_id") and rx.get("title") for rx in rxs)


def test_tech_clarity_deck_returns_curated_engineering_terms(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        resp = client.get("/api/realworld/tech-clarity-deck")
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] >= 16
        terms = {item["id"] for item in body["terms"]}
        for key in ("cache", "daemon", "tuple", "queue", "kubernetes", "nginx", "sqlite"):
            assert key in terms
