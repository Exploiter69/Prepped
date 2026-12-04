"""Wave 2.2 tests: 2-Min Cheat Sheets, 8-Story STAR Bank Workbook, and GD & JAM Studio."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from prepped.main import create_app
from prepped.study_library import (
    CHEAT_SHEETS,
    GD_ROOM_DRILLS,
    JAM_TOPICS,
    STAR_ARCHETYPES,
    STAR_QUESTION_MAP,
    diagnose_star_story,
    evaluate_gd_jam,
)


def test_cheatsheets_catalog_markdown_and_viva_traps(tmp_path: Path) -> None:
    assert len(CHEAT_SHEETS) == 6
    expected_ids = {
        "dbms-acid-indexing",
        "os-threads-deadlocks",
        "http-tcp-tls-lifecycle",
        "system-design-numbers",
        "big-o-tradeoffs",
        "oops-solid-design",
    }
    assert {s["id"] for s in CHEAT_SHEETS} == expected_ids

    with TestClient(create_app(db_path=tmp_path / "study_cs.sqlite3")) as client:
        resp = client.get("/api/study/cheatsheets")
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] == 6
        for sheet in body["cheatsheets"]:
            assert sheet["read_time_min"] == 2
            assert sheet["spoken_opener"].strip()
            assert len(sheet["sections"]) >= 3
            assert len(sheet["viva_traps"]) >= 3
            assert "## Top Viva & Interview Traps" in sheet["markdown"]

        single = client.get("/api/study/cheatsheets/dbms-acid-indexing")
        assert single.status_code == 200
        assert "Leftmost Prefix" in single.json()["cheatsheet"]["markdown"]
        assert client.get("/api/study/cheatsheets/missing").status_code == 404


def test_star_bank_8_stories_48_questions_diagnostics_persistence_and_export(tmp_path: Path) -> None:
    assert len(STAR_ARCHETYPES) == 8
    assert len(STAR_QUESTION_MAP) == 48
    slot_ids = {s["slot_id"] for s in STAR_ARCHETYPES}
    for q in STAR_QUESTION_MAP:
        assert q["primary"] in slot_ids
        assert q["backup"] in slot_ids

    db = tmp_path / "study_star.sqlite3"
    with TestClient(create_app(db_path=db)) as client:
        initial = client.get("/api/study/star-bank").json()
        assert initial["summary"]["total_slots"] == 8
        assert initial["summary"]["ready_count"] == 0
        assert initial["summary"]["total_mapped_questions"] == 48
        assert initial["summary"]["covered_questions"] == 0

        saved = client.put(
            "/api/study/star-bank/hard-bug",
            json={
                "title": "Timezone ISO sort bug in FSRS queue",
                "situation": "After upgrading legacy flashcards, reviewed cards kept reappearing in the due queue immediately on local restart.",
                "task": "I needed to isolate why due_at comparisons failed without losing existing learner review logs.",
                "action": "I initially suspected the FSRS math, then inspected raw SQLite rows and saw legacy timestamps lacked UTC offsets. I normalized timestamp parsing to timezone-aware UTC and updated the migration helper.",
                "result": "Verified with 12 automated pytest cases including a pre-migration legacy schema fixture; queue ordering stayed 100% deterministic.",
                "reflection": "Now I always write a failing reproduction test against raw stored data before touching scheduler formulas.",
            },
        )
        assert saved.status_code == 200
        diag = saved.json()["diagnostics"]
        assert diag["status"] == "ready"
        assert all(c["passed"] for c in diag["checks"])

        updated = client.get("/api/study/star-bank").json()
        assert updated["summary"]["ready_count"] == 1
        assert updated["summary"]["covered_questions"] >= 6

        exported = client.get("/api/study/star-bank/export")
        assert exported.status_code == 200
        md = exported.json()["markdown"]
        assert "Timezone ISO sort bug in FSRS queue" in md
        assert "48 Behavioral Questions" in md

    with TestClient(create_app(db_path=db)) as restarted:
        after = restarted.get("/api/study/star-bank").json()
        assert after["summary"]["ready_count"] == 1
        assert restarted.delete("/api/study/star-bank/hard-bug").status_code == 204
        assert restarted.get("/api/study/star-bank").json()["summary"]["ready_count"] == 0
        assert restarted.put("/api/study/star-bank/unknown", json={"title": "x"}).status_code == 404


def test_gd_and_jam_studio_evaluators_and_persistence(tmp_path: Path) -> None:
    assert len(JAM_TOPICS) == 12
    assert len(GD_ROOM_DRILLS) == 6

    jam_strong = evaluate_gd_jam(
        "jam",
        "jam-ai-copilot-campus",
        (
            "AI coding tools make junior developers much faster at boilerplate, but only strong CS fundamentals keep them reliable. "
            "First, for example, generating an API skeleton takes minutes instead of hours, letting freshers spend more time on architecture and testing. "
            "However, students who copy generated snippets without debugging skills freeze as soon as a real production failure hits logs or schema migrations. "
            "Because employers hire engineers who can verify code, not just prompt it, the real edge comes from pairing rapid prototyping with systematic unit testing and clear trade-off thinking. "
            "Overall, AI amplifies disciplined engineers while exposing weak fundamentals."
        ),
        elapsed_seconds=50.0,
    )
    assert jam_strong["band"] == "consistent"
    assert jam_strong["metrics"]["hesitation_ok"] is True
    assert jam_strong["metrics"]["repetition_ok"] is True
    assert jam_strong["metrics"]["deviation_ok"] is True

    gd_rude = evaluate_gd_jam(
        "gd_drill",
        "gd-drill-aggressive-interrupter",
        "Shut up Rohan, you are wrong and talking nonsense about AI.",
        elapsed_seconds=12.0,
    )
    assert gd_rude["band"] == "needs_drill"
    assert gd_rude["metrics"]["aggressive_phrases"]

    with TestClient(create_app(db_path=tmp_path / "study_gdjam.sqlite3")) as client:
        cat = client.get("/api/study/gd-jam/catalog")
        assert cat.status_code == 200
        assert len(cat.json()["jam_topics"]) == 12
        assert len(cat.json()["gd_drills"]) == 6
        assert len(cat.json()["polite_phrases"]) >= 6

        res = client.post(
            "/api/study/gd-jam/evaluate",
            json={
                "mode": "gd_drill",
                "topic_id": "gd-drill-aggressive-interrupter",
                "answer_text": (
                    "I hear your urgency, Rohan, and routine boilerplate coding is definitely shrinking. "
                    "If I may complete my point, because automated tools still miss edge cases and schema failures, "
                    "engineering teams actually rely even more on freshers who can test, debug, and defend system trade-offs clearly."
                ),
                "elapsed_seconds": 30.0,
            },
        )
        assert res.status_code == 201
        sess = res.json()["session"]
        assert sess["band"] == "consistent"

        listing = client.get("/api/study/gd-jam/sessions").json()
        assert listing["count"] == 1
        assert client.delete(f"/api/study/gd-jam/sessions/{sess['id']}").status_code == 204
        assert client.get("/api/study/gd-jam/sessions").json()["count"] == 0
