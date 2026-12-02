"""Unit and FastAPI integration tests for Phase 9E Presence Mirror & Hands-Free Commute Mode."""
from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase9e.sqlite3")
    return TestClient(app)


def test_permissions_policy_allows_local_camera_and_mic_only(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.headers["permissions-policy"] == "camera=(self), microphone=(self), geolocation=()"


def test_commute_cue_returns_short_spoken_cue_and_claim_followup(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        resp = client.post(
            "/api/realworld/commute-cue",
            json={
                "transcript": "Basically I designed a FastAPI backend on SQLite and basically we tested it locally.",
                "question_prompt": "Explain your project.",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["filler_count"] == 2
        assert "filler" in data["spoken_cue"].lower()
        assert "sqlite" in data["followup_question"].lower()
