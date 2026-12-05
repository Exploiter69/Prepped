"""Wave 3.3 tests: 3-Minute Diagnostic Onboarding (Levels 1-3) & Automatic Mistake-Deck Coupling."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from prepped.diagnostic_mistakes import DIAGNOSTIC_PHRASING_CHECKS, DIAGNOSTIC_READ_ALOUD
from prepped.main import create_app


def test_diagnostic_onboarding_adaptive_levels_1_2_3_and_persistence(tmp_path: Path) -> None:
    db = tmp_path / "diag_levels.sqlite3"
    with TestClient(create_app(db_path=db)) as client:
        bp = client.get("/api/diagnostic/blueprint")
        assert bp.status_code == 200
        body = bp.json()
        assert body["estimated_minutes"] == 3
        assert len(body["phrasing_checks"]) == 5
        assert body["latest"] is None

        lvl1 = client.post(
            "/api/diagnostic/submit",
            json={
                "read_aloud_text": "Before deploying patch team ran test.",
                "read_aloud_seconds": 18.0,
                "self_intro_text": "Myself Rohan from Jaipur, I am having Python skills.",
                "self_intro_seconds": 25.0,
                "phrasing_answers": {
                    "diag-q1-have": "a",
                    "diag-q2-intro": "a",
                    "diag-q3-discuss": "b",
                    "diag-q4-didnt": "a",
                    "diag-q5-tradeoff": "a",
                },
            },
        )
        assert lvl1.status_code == 201
        res1 = lvl1.json()
        assert res1["assessment"]["placed_level"] == 1
        assert res1["assessment"]["hide_beginner_clutter"] is False
        assert res1["mistake_cards_queued"] == 4

        all_right = {q["id"]: q["answer"] for q in DIAGNOSTIC_PHRASING_CHECKS}
        lvl3 = client.post(
            "/api/diagnostic/submit",
            json={
                "read_aloud_text": DIAGNOSTIC_READ_ALOUD,
                "read_aloud_seconds": 9.0,
                "self_intro_text": (
                    "I'm Alok, a Computer Science student focused on backend and systems engineering. "
                    "Recently I designed and built a local-first FastAPI and SQLite platform with automated pytest and Playwright tests, "
                    "and I'm targeting an SDE-1 role where I can own reliable production APIs."
                ),
                "self_intro_seconds": 22.0,
                "phrasing_answers": all_right,
            },
        )
        assert lvl3.status_code == 201
        res3 = lvl3.json()
        assert res3["assessment"]["placed_level"] == 3
        assert res3["assessment"]["hide_beginner_clutter"] is True
        assert res3["mistake_cards_queued"] == 0

        patched = client.patch("/api/diagnostic/level", json={"placed_level": 2, "hide_beginner_clutter": True})
        assert patched.status_code == 200
        assert patched.json()["placed_level"] == 2
        assert patched.json()["hide_beginner_clutter"] is True

    with TestClient(create_app(db_path=db)) as restarted:
        latest = restarted.get("/api/diagnostic/blueprint").json()["latest"]
        assert latest["placed_level"] == 2
        assert latest["hide_beginner_clutter"] is True


def test_automatic_mistake_deck_coupling_from_lessons_mocks_screening_and_autopsies(tmp_path: Path) -> None:
    with TestClient(create_app(db_path=tmp_path / "mistake_coupling.sqlite3")) as client:
        attempt = client.post("/api/learning/attempts", json={"lesson_id": "sentence-building"}).json()
        ex = attempt["current_exercise"]
        resp = client.post(
            f"/api/learning/attempts/{attempt['id']}/responses",
            json={"exercise_id": ex["id"], "answer": "a"},
        )
        assert resp.status_code == 200
        assert resp.json()["feedback"][0]["status"] == "review"

        mock = client.post("/api/career/mocks", json={"mode": "timed_mock", "focus": "technical", "question_count": 2}).json()["mock"]
        q1 = mock["questions"][0]["id"]
        assert client.post(
            f"/api/career/mocks/{mock['id']}/respond",
            json={"question_id": q1, "answer_text": "We used SQL because it was fast.", "elapsed_seconds": 10},
        ).status_code == 200
        fin = client.post(f"/api/career/mocks/{mock['id']}/finish", json={"elapsed_seconds": 15})
        assert fin.status_code == 200
        assert fin.json()["mistake_cards_queued"] >= 1

        screen = client.post("/api/screening/sessions", json={"form_id": "hirepro-quick"}).json()["session"]
        cur = screen["current_item"]
        sresp = client.post(
            f"/api/screening/sessions/{screen['id']}/respond",
            json={"item_id": cur["id"], "answer_text": "um sorry skipped", "elapsed_seconds": 12.0},
        )
        assert sresp.status_code == 200
        assert sresp.json()["evaluation"]["band"] == "needs_drill"

        aut = client.post(
            "/api/realworld/autopsies",
            json={
                "company": "Swiggy",
                "role": "Backend SDE-1",
                "round_name": "Technical Round 2",
                "stumped_questions": [
                    {
                        "question": "How do you prevent cache stampedes on a hot Redis key?",
                        "what_i_said": "Just increase TTL.",
                        "ideal_angle": "Use singleflight request coalescing plus jittered TTLs and short L1 local cache.",
                    }
                ],
                "auto_queue_memory": True,
            },
        )
        assert aut.status_code == 201

        deck = client.get("/api/memory/mistake-deck").json()
        assert deck["count"] >= 4
        assert deck["due_count"] >= 4
        assert deck["by_origin"]["lesson"] >= 1
        assert deck["by_origin"]["mock"] >= 1
        assert deck["by_origin"]["screening"] >= 1
        assert deck["by_origin"]["autopsy"] >= 1

        synced = client.post("/api/memory/mistake-deck/sync")
        assert synced.status_code == 200
        assert synced.json()["total_added"] == 0
