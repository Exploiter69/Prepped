"""Wave 2.3 tests: Turnkey 30-Day Placement Accelerator, 8-Week Intensive, and 16-Week AICTE Lab Syllabus."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from prepped.career import STUDIO_IDS
from prepped.learning import load_curriculum
from prepped.main import create_app
from prepped.programs import PROGRAM_INDEX, PROGRAMS
from prepped.starter_decks import STARTER_DECKS
from prepped.study_library import CHEAT_SHEET_INDEX, STAR_SLOT_INDEX
from prepped.voice_screening import FORM_INDEX


def test_programs_cross_references_are_100_percent_valid() -> None:
    assert {p["id"] for p in PROGRAMS} == {"accelerator-30d", "sprint-8w", "semester-16w-aicte"}
    assert len(PROGRAM_INDEX["accelerator-30d"]["steps"]) == 30
    assert len(PROGRAM_INDEX["sprint-8w"]["steps"]) == 8
    assert len(PROGRAM_INDEX["semester-16w-aicte"]["steps"]) == 16

    lesson_ids = {l["id"] for l in load_curriculum()["lessons"]}
    deck_ids = {d["id"] for d in STARTER_DECKS}

    for prog in PROGRAMS:
        for d in prog["recommended_decks"]:
            assert d in deck_ids, f"Unknown recommended deck {d} in {prog['id']}"
        seen_step_ids: set[str] = set()
        for step in prog["steps"]:
            assert step["id"] not in seen_step_ids
            seen_step_ids.add(step["id"])
            for lid in step["lessons"]:
                assert lid in lesson_ids, f"Unknown lesson {lid} in {prog['id']}/{step['id']}"
            for did in step["decks"]:
                assert did in deck_ids, f"Unknown deck {did} in {prog['id']}/{step['id']}"
            for cid in step["cheatsheets"]:
                assert cid in CHEAT_SHEET_INDEX, f"Unknown cheat sheet {cid}"
            for sid in step["star_slots"]:
                assert sid in STAR_SLOT_INDEX, f"Unknown STAR slot {sid}"
            if step["studio_ref"]:
                st_id, tier = step["studio_ref"].split(":")
                assert st_id in STUDIO_IDS
                assert tier in {"easy", "medium", "bar_raiser"}
            if step["screening_form"]:
                assert step["screening_form"] in FORM_INDEX
            if step["gd_jam_mode"]:
                assert step["gd_jam_mode"] in {"jam", "gd_drill"}

    aicte_codes = [s["aicte_code"] for s in PROGRAM_INDEX["semester-16w-aicte"]["steps"]]
    assert aicte_codes == [f"EMP-{i:02d}" for i in range(1, 17)]


def test_programs_enrollment_progress_auto_signals_and_tpo_exports(tmp_path: Path) -> None:
    db = tmp_path / "programs_e2e.sqlite3"
    with TestClient(create_app(db_path=db)) as client:
        listing = client.get("/api/programs")
        assert listing.status_code == 200
        assert listing.json()["count"] == 3

        assert client.post("/api/memory/starter-decks/indian-english-contrasts/install").status_code == 201

        enr = client.post(
            "/api/programs/accelerator-30d/enroll",
            json={"start_date": "2026-12-04", "target_date": "2027-01-03"},
        )
        assert enr.status_code == 201
        prog = enr.json()["program"]
        assert prog["enrolled"] is True
        assert prog["enrollment"]["target_date"] == "2027-01-03"
        day1 = prog["steps"][0]
        assert any("indian-english-contrasts" in sig for sig in day1["auto_signals"])

        checked = client.post(
            "/api/programs/accelerator-30d/steps/d01",
            json={"completed": True, "notes": "Done in 14 mins"},
        )
        assert checked.status_code == 200
        assert checked.json()["program"]["completed_steps"] == 1
        assert checked.json()["program"]["steps"][0]["completed"] is True
        assert checked.json()["program"]["next_step_id"] == "d02"

        md_resp = client.get("/api/programs/semester-16w-aicte/syllabus")
        assert md_resp.status_code == 200
        assert "EMP-01" in md_resp.json()["markdown"]
        assert "EMP-16" in md_resp.json()["markdown"]
        assert "AICTE" in md_resp.json()["credit_mapping"]

        csv_resp = client.get("/api/programs/semester-16w-aicte/syllabus.csv")
        assert csv_resp.status_code == 200
        assert "text/csv" in csv_resp.headers["content-type"]
        assert "EMP-01" in csv_resp.text and "EMP-16" in csv_resp.text

        assert client.get("/api/programs/nonexistent").status_code == 404
        assert client.post("/api/programs/accelerator-30d/steps/missing", json={"completed": True}).status_code == 404

    with TestClient(create_app(db_path=db)) as restarted:
        fetched = restarted.get("/api/programs/accelerator-30d").json()["program"]
        assert fetched["enrolled"] is True
        assert fetched["completed_steps"] == 1
