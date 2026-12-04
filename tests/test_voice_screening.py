"""Wave 2.1 Automated Voice Screening Simulator (Versant / SHL / HirePro) tests."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from prepped.main import create_app
from prepped.voice_screening import PART_META, SCREENING_FORMS, evaluate_screening_item


def test_screening_forms_cover_all_five_parts_without_overlap(tmp_path: Path) -> None:
    assert len(SCREENING_FORMS) == 3
    seen_item_ids: set[str] = set()
    for form in SCREENING_FORMS:
        parts_present = {item["part"] for item in form["items"]}
        assert parts_present == set(PART_META)
        for item in form["items"]:
            assert item["id"] not in seen_item_ids
            seen_item_ids.add(item["id"])
            assert item["time_limit_sec"] >= 10
            assert item["prompt"].strip()

    with TestClient(create_app(db_path=tmp_path / "screen_forms.sqlite3")) as client:
        resp = client.get("/api/screening/forms")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["forms"]) == 3
        versant = next(f for f in body["forms"] if f["id"] == "versant-classic")
        assert versant["item_count"] == 17
        assert versant["estimated_minutes"] == 15
        assert versant["section_counts"] == {
            "read_aloud": 4,
            "repeat_sentence": 4,
            "short_answer": 5,
            "story_retell": 2,
            "open_opinion": 2,
        }


def test_screening_evaluators_measure_fidelity_conciseness_beats_and_structure() -> None:
    hp_items = {it["id"]: it for it in next(f for f in SCREENING_FORMS if f["id"] == "hirepro-quick")["items"]}

    ra_good = evaluate_screening_item(hp_items["hp-ra-1"], hp_items["hp-ra-1"]["expected_text"], elapsed_seconds=9.0)
    assert ra_good["band"] == "consistent"
    assert ra_good["metrics"]["word_fidelity"] == 1.0

    sa_good = evaluate_screening_item(hp_items["hp-sa-1"], "Private.", elapsed_seconds=2.0)
    assert sa_good["band"] == "consistent"
    assert sa_good["metrics"]["matched_expected"] is True
    assert sa_good["metrics"]["concise_response"] is True

    sa_wordy = evaluate_screening_item(
        hp_items["hp-sa-1"],
        "Um basically the opposite of public would definitely be private in English.",
        elapsed_seconds=5.0,
    )
    assert sa_wordy["metrics"]["concise_response"] is False
    assert sa_wordy["metrics"]["filler_count"] >= 2

    sr_good = evaluate_screening_item(
        hp_items["hp-sr-1"],
        (
            "Karan noticed his microphone sounded muffled during a mock rehearsal. "
            "He moved his headset off-axis, turned off his noisy ceiling fan, and recorded a quick test clip. "
            "Immediately his transcript became clear and accurate."
        ),
        elapsed_seconds=18.0,
    )
    assert sr_good["band"] == "consistent"
    assert sr_good["metrics"]["beat_coverage"] == 1.0

    op_good = evaluate_screening_item(
        hp_items["hp-op-1"],
        (
            "I believe students should build two deep end-to-end projects rather than ten small clones. "
            "First, because real engineering depth comes from handling database migrations, failure paths, and automated tests—for example, debugging an offline audio flow teaches far more than copying another todo app. "
            "However, small prototypes still help when learning syntax early on. "
            "Overall, two thoroughly tested projects give far stronger proof in campus interviews."
        ),
        elapsed_seconds=34.0,
    )
    assert op_good["band"] == "consistent"
    assert len(op_good["metrics"]["opinion_beats_hit"]) == 4


def test_screening_full_end_to_end_session_persistence_early_finish_and_delete(tmp_path: Path) -> None:
    db = tmp_path / "screening_e2e.sqlite3"
    with TestClient(create_app(db_path=db)) as client:
        started = client.post("/api/screening/sessions", json={"form_id": "hirepro-quick"})
        assert started.status_code == 201
        sess = started.json()["session"]
        sid = sess["id"]
        assert sess["status"] == "in_progress"
        assert sess["total_items"] == 7
        assert sess["current_item"]["part"] == "read_aloud"

        # Reject blank response and mismatched item_id
        assert client.post(
            f"/api/screening/sessions/{sid}/respond",
            json={"item_id": sess["current_item"]["id"], "answer_text": "   "},
        ).status_code == 422
        assert client.post(
            f"/api/screening/sessions/{sid}/respond",
            json={"item_id": "wrong-id", "answer_text": "Hello"},
        ).status_code == 409

        sample_answers = {
            "hp-ra-1": "Every automated voice screen rewards steady pacing, clear consonant endings, and calm recovery if you stumble on a word.",
            "hp-ra-2": "Our project passed forty automated checks locally before we tagged the first public release.",
            "hp-rs-1": "The technical interview link will open ten minutes before your slot.",
            "hp-rs-2": "Please verify your microphone level before clicking the start button.",
            "hp-sa-1": "Private",
            "hp-sr-1": "Karan noticed his microphone sounded muffled during a mock rehearsal. He moved his headset off-axis, closed his noisy ceiling fan, and recorded a five-second test clip so the transcript became clear and accurate.",
            "hp-op-1": "I think students should focus on two deep projects instead of ten clones. First, because building real persistence, edge-case handling, and tests teaches true engineering—for instance, fixing a migration bug. On the other hand, small demos are fine for week-one syntax practice. Overall, two deep projects stand out clearly in interviews.",
        }

        last = None
        while sess["status"] == "in_progress":
            cur = sess["current_item"]
            last = client.post(
                f"/api/screening/sessions/{sid}/respond",
                json={"item_id": cur["id"], "answer_text": sample_answers[cur["id"]], "elapsed_seconds": 12.0},
            )
            assert last.status_code == 200
            sess = last.json()["session"]

        assert sess["status"] == "completed"
        assert sess["answered_count"] == 7
        assert sess["current_item"] is None
        report = sess["report"]
        assert report["readiness_band"] == "consistent"
        assert len(report["part_summaries"]) == 5
        assert "not an official test score" in report["disclaimer"]
        assert "overall_score" not in report

        # Early finish flow on 15-min SHL form
        shl = client.post("/api/screening/sessions", json={"form_id": "shl-amcat-sprint"}).json()["session"]
        first_item = shl["current_item"]
        assert client.post(
            f"/api/screening/sessions/{shl['id']}/respond",
            json={"item_id": first_item["id"], "answer_text": first_item["prompt"], "elapsed_seconds": 10.0},
        ).status_code == 200
        early = client.post(f"/api/screening/sessions/{shl['id']}/finish")
        assert early.status_code == 200
        assert early.json()["session"]["status"] == "completed"
        assert early.json()["report"]["answered_count"] == 1
        assert early.json()["report"]["total_items"] == 17

    # Verify persistence across restart + delete
    with TestClient(create_app(db_path=db)) as restarted:
        listing = restarted.get("/api/screening/sessions").json()
        assert listing["count"] == 2
        fetched = restarted.get(f"/api/screening/sessions/{sid}")
        assert fetched.status_code == 200
        assert fetched.json()["session"]["report"]["readiness_band"] == "consistent"
        assert restarted.delete(f"/api/screening/sessions/{sid}").status_code == 204
        assert restarted.get(f"/api/screening/sessions/{sid}").status_code == 404
