"""Unit and FastAPI integration tests for Phase 9C Countdown Sprint & Autopsy Journal."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase9c.sqlite3")
    return TestClient(app)


def test_countdown_sprint_creation_fsrs_sync_and_day_toggle(tmp_path: Path) -> None:
    target_date = (date.today() + timedelta(days=7)).isoformat()
    with _client(tmp_path) as client:
        create = client.post(
            "/api/realworld/sprints",
            json={
                "company": "Atlassian",
                "role": "Backend Intern",
                "interview_date": target_date,
                "jd_text": "FastAPI, SQLite, PostgreSQL, DSA, System Design",
                "resume_summary": "Built Prepped local-first interview platform",
            },
        )
        assert create.status_code == 201
        body = create.json()
        sprint = body["sprint"]
        assert sprint["company"] == "Atlassian"
        assert sprint["total_days"] == 7
        assert sprint["days"][-1]["action_key"] == "memory"
        assert "FastAPI" in sprint["focus_skills"]

        # Verify Memory FSRS-6 target date cap synced automatically
        prefs = client.get("/api/preferences").json()["preferences"]
        assert prefs["placement_target_date"] == target_date

        # Toggle Day 1 completed
        toggle = client.post(f"/api/realworld/sprints/{sprint['id']}/days/1/toggle")
        assert toggle.status_code == 200
        assert toggle.json()["sprint"]["completed_days"] == 1

        listed = client.get("/api/realworld/sprints").json()
        assert listed["active_sprint"]["id"] == sprint["id"]


def test_post_interview_autopsy_generates_recovery_studio_and_queues_memory(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        resp = client.post(
            "/api/realworld/autopsies",
            json={
                "company": "Razorpay",
                "role": "SDE Intern",
                "round_name": "Technical Round 1",
                "stumped_questions": [
                    {
                        "question": "How does SQLite WAL mode handle concurrent readers and writers?",
                        "what_i_said": "I wasn't sure about reader blocking.",
                        "ideal_angle": "WAL allows concurrent readers with one writer; keep write transactions short.",
                    }
                ],
                "auto_queue_memory": True,
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["memory_cards_queued"] == 1
        assert len(data["autopsy"]["recovery_questions"]) == 1

        # Confirm card landed in FSRS-6 Memory queue
        mem = client.get("/api/memory/items").json()
        assert any("Razorpay" in item["front"] for item in mem["items"])
