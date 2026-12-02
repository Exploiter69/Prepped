"""Unit and FastAPI integration tests for Phase 9B Real-Artifact Career Defense."""
from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase9b.sqlite3")
    return TestClient(app)


def test_repo_bundle_and_local_path_ingestion_skip_secrets(tmp_path: Path) -> None:
    repo_dir = tmp_path / "sample-fastapi-app"
    repo_dir.mkdir()
    (repo_dir / "README.md").write_text("# Campus Queue\n\nA local-first FastAPI and SQLite booking API.\n", encoding="utf-8")
    (repo_dir / "requirements.txt").write_text("fastapi==0.115.0\npytest==8.3.0\n", encoding="utf-8")
    (repo_dir / "schema.sql").write_text("CREATE TABLE bookings (id TEXT PRIMARY KEY);\n", encoding="utf-8")
    (repo_dir / ".env").write_text("SECRET_KEY=do_not_expose\n", encoding="utf-8")

    with _client(tmp_path) as client:
        path_resp = client.post("/api/realworld/ingest-repo-path", json={"path": str(repo_dir)})
        assert path_resp.status_code == 200
        body = path_resp.json()
        assert body["title"] == "sample-fastapi-app"
        assert "FastAPI" in body["tech_stack"]
        assert "SQLite" in body["tech_stack"]
        assert not any(".env" in f for f in body["detected_files"])
        assert any("bookings" in q["prompt"] for q in body["adversarial_questions"])

        bundle_resp = client.post(
            "/api/realworld/ingest-repo-bundle",
            json={
                "project_name": "Demo",
                "files": [
                    {"path": "Dockerfile", "content": "FROM python:3.12-slim\n"},
                    {"path": ".env.local", "content": "API_KEY=xyz"},
                ],
            },
        )
        assert bundle_resp.status_code == 200
        bdata = bundle_resp.json()
        assert "Docker" in bdata["tech_stack"]
        assert ".env.local" in bdata["skipped_secret_files"]


def test_resume_defend_every_bullet_audit_and_honest_synthesis(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        audit = client.post(
            "/api/realworld/resume-bullets/analyze",
            json={
                "resume_text": "- Worked on backend APIs for student app.\n- Built a FastAPI cache that cut latency by 40% across 120 automated tests.",
            },
        )
        assert audit.status_code == 200
        adata = audit.json()
        assert adata["count"] == 2
        assert adata["flagged_count"] == 1
        assert adata["bullets"][0]["status"] == "needs_defense"

        defend = client.post(
            "/api/realworld/resume-bullets/defend",
            json={
                "bullet": "Worked on backend APIs for student app.",
                "defense_text": "I designed and implemented 6 FastAPI endpoints over SQLite instead of MongoDB because offline durability mattered, and verified them with 45 pytest tests.",
            },
        )
        assert defend.status_code == 200
        ddata = defend.json()
        assert ddata["passed"] is True
        assert ddata["improved_bullet"].startswith("Designed")


def test_timed_mock_personas_and_honesty_drill(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        mock_resp = client.post(
            "/api/career/mocks",
            json={"mode": "honesty_drill", "persona": "impatient_panelist", "time_limit_seconds": 300},
        )
        assert mock_resp.status_code == 201
        mock = mock_resp.json()["mock"]
        assert "Impatient Panelist" in mock["title"]
        assert mock["current_question"]["cutoff_seconds"] == 60
        assert mock["current_question"]["persona"] == "impatient_panelist"

        honesty = client.post(
            "/api/realworld/honesty-check",
            json={
                "response_text": "I haven't used eBPF in production yet, so let me reason from fundamentals about kernel overhead and verify via docs and a local benchmark."
            },
        )
        assert honesty.status_code == 200
        hdata = honesty.json()
        assert hdata["honest_boundary"] is True
        assert hdata["first_principles"] is True
        assert hdata["verification_plan"] is True
