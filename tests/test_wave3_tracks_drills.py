"""Wave 3.2 tests: 5 new placement tracks (150 total lessons) and 4 active spoken drill mechanics."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

from prepped.learning import load_curriculum
from prepped.main import create_app

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import build_content as bc


def test_wave3_five_new_tracks_150_lessons_and_active_spoken_mix() -> None:
    curriculum = load_curriculum()
    track_ids = {t["id"] for t in curriculum["tracks"]}
    for expected in (
        "core-cs-oral-viva",
        "dsa-think-aloud",
        "gd-jam-mastery",
        "written-workplace-english",
        "campus-hiring-playbooks",
    ):
        assert expected in track_ids

    stats = bc.collect_stats()
    assert stats["tracks"] == 9
    assert stats["units"] == 29
    assert stats["lessons"] == 150
    assert stats["exercises"] >= 600
    assert stats["spoken_pct"] >= 40.0
    for drill_type in ("spot_the_slip", "shadowing", "rapid_rephrase", "listening_comprehension"):
        assert stats["exercise_types"].get(drill_type, 0) >= 100


def test_wave3_four_spoken_drill_types_run_end_to_end(tmp_path: Path) -> None:
    with TestClient(create_app(db_path=tmp_path / "wave3_drills.sqlite3")) as client:
        started = client.post("/api/learning/attempts", json={"lesson_id": "cs-os-deadlock-coffman"})
        assert started.status_code == 201
        attempt = started.json()
        aid = attempt["id"]
        assert attempt["lesson"]["track_id"] == "core-cs-oral-viva"

        # 1. Spot-the-Slip audio drill
        ex1 = attempt["current_exercise"]
        assert ex1["type"] == "spot_the_slip"
        assert ex1["slip_focus"]
        r1 = client.post(
            f"/api/learning/attempts/{aid}/responses",
            json={
                "exercise_id": ex1["id"],
                "answer": "Deadlock requires mutual exclusion, hold and wait, no preemption, and circular wait; global lock ordering breaks circular wait cleanly.",
            },
        )
        assert r1.status_code == 200
        assert r1.json()["feedback"][0]["drill_check"]

        # 2. Shadowing & pacing drill (allows private empty completion or spoken transcript)
        ex2 = r1.json()["current_exercise"]
        assert ex2["type"] == "shadowing"
        assert "|" in ex2["pause_marked_text"]
        r2 = client.post(f"/api/learning/attempts/{aid}/responses", json={"exercise_id": ex2["id"], "answer": ""})
        assert r2.status_code == 200
        assert r2.json()["feedback"][1]["measurement_note"]

        # 3. 25s Rapid Rephrase drill
        ex3 = r2.json()["current_exercise"]
        assert ex3["type"] == "rapid_rephrase"
        assert ex3["source_text"]
        r3 = client.post(
            f"/api/learning/attempts/{aid}/responses",
            json={
                "exercise_id": ex3["id"],
                "answer": "Deadlock requires all four Coffman conditions simultaneously. Enforcing global lock ordering prevents circular wait in production.",
            },
        )
        assert r3.status_code == 200
        assert "Rapid rephrase" in r3.json()["feedback"][2]["drill_check"]

        # 4. Listening comprehension briefing summary
        ex4 = r3.json()["current_exercise"]
        assert ex4["type"] == "listening_comprehension"
        assert ex4["playback_speed"] >= 1.0
        r4 = client.post(
            f"/api/learning/attempts/{aid}/responses",
            json={
                "exercise_id": ex4["id"],
                "answer": "Enforce strict wallet-then-inventory lock ordering across both checkout handlers before release.",
            },
        )
        assert r4.status_code == 200
        assert r4.json()["status"] == "completed"
        assert "Action-item summary" in r4.json()["feedback"][3]["drill_check"]
