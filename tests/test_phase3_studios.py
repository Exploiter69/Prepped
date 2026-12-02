"""Phase 3 Indian Placement Studios & Mentor Workflow tests:
- Campus Placement GD Turn-Taking Studio (simulated peers + entry-phrase variety debrief)
- DSA Coding Think-Aloud Studio (5 checkpoints)
- System Design 6-Phase Curveball Studio
- Academic B.Tech TDP Viva & External Examiner Defense Studio
- Branch & Role-Specific Placement Packs (backend_systems, frontend_ui, data_ml, core_engineering)
- Two-Student Local Peer Rubric ("Hostel Pramp") + PII-stripped Anonymized Mentor Packet
"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from prepped.main import create_app


def test_phase3_gd_studio_and_entry_phrase_variety_debrief(tmp_path: Path) -> None:
    with TestClient(create_app(db_path=tmp_path / "p3_gd.sqlite3")) as client:
        started = client.post("/api/career/mocks", json={"mode": "gd_studio", "gd_topic_id": "ai-fresher-roles"})
        assert started.status_code == 201
        mock = started.json()["mock"]
        assert mock["question_count"] == 4
        assert mock["questions"][0]["id"] == "gd_initiate"
        assert len(mock["questions"][1]["peer_turns"]) == 1

        answers = [
            ("gd_initiate", "To start us off, AI assistants accelerate boilerplate code, so strong testing and debugging fundamentals matter even more."),
            ("gd_build_on", "Building on that point, a fresher who can isolate bugs and explain trade-offs becomes productive quickly."),
            ("gd_counter", "While I see that concern about routine tasks, another angle is that teams still need engineers who own system reliability."),
            ("gd_summarize", "Bringing both points together, combining AI productivity with solid CS fundamentals is the balanced path forward."),
        ]
        last = None
        for qid, text in answers:
            last = client.post(
                f"/api/career/mocks/{mock['id']}/respond",
                json={"question_id": qid, "answer_text": text, "elapsed_seconds": 35},
            )
            assert last.status_code == 200
        debrief = last.json()["debrief"]
        assert any("Campus GD Studio: used varied turn-entry phrases" in s for s in debrief["strengths"])


def test_phase3_dsa_system_design_viva_and_branch_packs(tmp_path: Path) -> None:
    with TestClient(create_app(db_path=tmp_path / "p3_studios.sqlite3")) as client:
        dsa = client.post("/api/career/mocks", json={"mode": "dsa_think_aloud"})
        assert dsa.status_code == 201
        assert dsa.json()["mock"]["question_count"] == 5
        assert dsa.json()["mock"]["questions"][0]["id"] == "dsa_clarify"

        sd = client.post("/api/career/mocks", json={"mode": "system_design"})
        assert sd.status_code == 201
        assert sd.json()["mock"]["question_count"] == 6
        assert sd.json()["mock"]["questions"][-1]["id"] == "sd_curveball"

        viva = client.post("/api/career/mocks", json={"mode": "btech_viva"})
        assert viva.status_code == 201
        assert viva.json()["mock"]["question_count"] == 6
        assert viva.json()["mock"]["questions"][0]["id"] == "viva_problem"

        for focus in ("backend_systems", "frontend_ui", "data_ml", "core_engineering"):
            r = client.post("/api/career/mocks", json={"mode": "timed_mock", "focus": focus, "question_count": 4})
            assert r.status_code == 201
            assert r.json()["mock"]["question_count"] == 4


def test_phase3_peer_rubric_and_anonymized_mentor_packet(tmp_path: Path) -> None:
    with TestClient(create_app(db_path=tmp_path / "p3_peer.sqlite3")) as client:
        client.put("/api/profile", json={"display_name": "Alok Kumar", "primary_goal": "placement_interviews"})
        started = client.post("/api/career/mocks", json={"mode": "btech_viva"}).json()["mock"]
        q1 = started["questions"][0]["id"]
        resp = client.post(
            f"/api/career/mocks/{started['id']}/respond",
            json={
                "question_id": q1,
                "answer_text": (
                    "I am Alok Kumar (Roll No: 25TEC2CS141), reach me at alok@example.edu or 9876543210. "
                    "I built a local SQLite practice studio and verified it with automated tests."
                ),
                "elapsed_seconds": 40,
                "peer_rubric": {"ownership": 5, "clarity": 4, "tradeoffs": 4, "verification": 5, "conciseness": 4},
            },
        )
        assert resp.status_code == 200
        finished = client.post(f"/api/career/mocks/{started['id']}/finish", json={"elapsed_seconds": 50})
        assert finished.status_code == 200
        debrief = finished.json()["debrief"]
        assert debrief["peer_rubric_summary"]["ownership"] == 5.0
        assert debrief["peer_rubric_summary"]["clarity"] == 4.0

        packet_res = client.get(f"/api/career/mocks/{started['id']}/mentor-packet")
        assert packet_res.status_code == 200
        packet = packet_res.json()
        assert packet["anonymized"] is True
        md = packet["markdown"]
        assert "[NAME]" in md and "[EMAIL]" in md and "[PHONE]" in md and "[ROLL_NO]" in md
        assert "alok@example.edu" not in md
        assert "9876543210" not in md
        assert "25TEC2CS141" not in md
        assert "Peer Rubric Averages" in md
