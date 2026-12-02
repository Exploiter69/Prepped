"""Unit and FastAPI integration tests for Phase 10E:
- B2B Campus / TPO Cohort Manager, Student Snapshot Sync & NAAC CSV Export (formula-safe)
- Faculty External Viva Rubric CSV Export
- Verifiable Readiness Dossier (JSON + SHA-256 fingerprint + XSS-safe self-contained HTML)
"""
from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase10e.sqlite3")
    return TestClient(app)


def test_tpo_cohort_funnel_self_enroll_and_formula_safe_naac_csv(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        # 1. Create a campus cohort
        c_resp = client.post(
            "/api/realworld/campus/cohorts",
            json={
                "college_name": "Vivekananda Global University",
                "cohort_name": "B.Tech CSE 2027",
                "invite_code": "VGU-CSE-2027",
                "department": "CSE",
                "assigned_pack_slug": "campus-placement-sp-pack",
            },
        )
        assert c_resp.status_code == 201
        cohort = c_resp.json()["cohort"]
        assert cohort["invite_code"] == "VGU-CSE-2027"

        # 2. Import 3 student snapshots (including one CSV formula injection payload)
        imp = client.post(
            f"/api/realworld/campus/cohorts/{cohort['id']}/import-snapshots",
            json={
                "snapshots": [
                    {
                        "student_ref": "25TEC2CS141",
                        "display_name": "Alok Kumar",
                        "department": "CSE",
                        "lessons_completed": 10,
                        "sessions_completed": 4,
                        "mocks_completed": 2,
                        "resume_defended": True,
                        "avg_filler_rate": 2.4,
                        "latest_wpm": 134,
                        "streak_days": 7,
                    },
                    {
                        "student_ref": "25ECE019",
                        "display_name": "=CMD|' /C calc'!A0",
                        "department": "ECE",
                        "lessons_completed": 2,
                        "sessions_completed": 1,
                        "mocks_completed": 0,
                        "resume_defended": False,
                    },
                    {
                        "student_ref": "25IT099",
                        "display_name": "Idle Student",
                        "department": "IT",
                    },
                ]
            },
        )
        assert imp.status_code == 200
        summary = imp.json()["cohort"]
        assert summary["member_count"] == 3
        assert summary["funnel"]["interview_ready"] == 1
        assert summary["funnel"]["in_progress"] == 1
        assert summary["funnel"]["needs_activation"] == 1

        # 3. Export NAAC CSV and verify formula injection was neutralized with leading apostrophe
        csv_resp = client.get(f"/api/realworld/campus/cohorts/{cohort['id']}/report.csv")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
        assert "'=CMD|" in csv_resp.text
        assert "Alok Kumar" in csv_resp.text

        # 4. Self-enroll local device snapshot
        self_enr = client.post(f"/api/realworld/campus/cohorts/{cohort['id']}/enroll-self")
        assert self_enr.status_code == 200
        assert self_enr.json()["cohort"]["member_count"] == 4


def test_verifiable_readiness_dossier_html_escaping_and_viva_rubric_csv(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        client.put("/api/profile", json={"display_name": "Alok <script>alert(1)</script>", "branch": "CSE"})
        # Log a peer mock viva debrief
        client.post(
            "/api/realworld/peer-mocks",
            json={
                "title": "Semester 3 External Viva",
                "candidate_name": "Alok",
                "interviewer_name": "Prof. Sharma",
                "turns": [
                    {
                        "prompt": "Defend SQLite WAL mode.",
                        "topic": "Database",
                        "tags": ["owned_it", "verified_proof"],
                        "notes": "Clear architecture defense.",
                        "duration_seconds": 65,
                    }
                ],
            },
        )

        # Dossier JSON + SHA-256 fingerprint
        d_resp = client.get("/api/realworld/dossier")
        assert d_resp.status_code == 200
        dossier = d_resp.json()["dossier"]
        assert len(dossier["sha256_fingerprint"]) == 64
        assert dossier["metrics"]["peer_mocks_completed"] == 1
        assert dossier["privacy_attestation"]["raw_audio_retained_on_server"] is False

        # Dossier HTML export escapes <script>
        h_resp = client.get("/api/realworld/dossier/export?format=html")
        assert h_resp.status_code == 200
        assert "<script>alert(1)</script>" not in h_resp.text
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in h_resp.text

        # Faculty External Viva CSV export
        viva_csv = client.get("/api/realworld/viva-rubric/csv")
        assert viva_csv.status_code == 200
        assert "Semester 3 External Viva" in viva_csv.text
        assert "Prof. Sharma" in viva_csv.text
