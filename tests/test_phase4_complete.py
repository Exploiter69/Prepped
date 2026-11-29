"""Phase 4 completeness verification tests (remaining non-TDP roadmap items):
- Curriculum Stage 1/2/3 unit levels + 5 live cloze_completion worked-example fading exercises
- FSRS-6 Exam-Week Easy Days avoidance + deterministic interval fuzzing
- Interleaved Placement Drill, 5 GD topics, 3 DSA problems, 3 System Design prompts & Shadowing Micro-Studio passages
- Lightweight PFA priority + 4-Band OLM fields in intelligence overview
- Opt-in Hindi (lang="hi") L1-transfer hints in speaking_analytics
- Optional Kokoro-82M TTS adapter graceful status & sentence chunking
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from prepped.learning import load_curriculum
from prepped.main import create_app
from prepped.memory import fsrs6_schedule
from prepped.speaking_analytics import analyze_transcript
from prepped.voice.tts import KokoroTTS


def test_phase4_curriculum_stages_and_live_cloze_completion(tmp_path: Path) -> None:
    curr = load_curriculum()
    unit_levels = {u["level_id"] for u in curr["units"]}
    assert unit_levels == {"foundation", "developing", "placement-ready"}
    clozes = [ex for l in curr["lessons"] for ex in l["exercises"] if ex["type"] == "cloze_completion"]
    assert len(clozes) == 5

    with TestClient(create_app(db_path=tmp_path / "p4_curr.sqlite3")) as client:
        attempt = client.post("/api/learning/attempts", json={"lesson_id": "tense-control-storytelling"}).json()
        lesson = next(l for l in curr["lessons"] if l["id"] == "tense-control-storytelling")
        last = None
        for ex in lesson["exercises"]:
            if ex["type"] in {"choice", "vocabulary", "listening"}:
                ans = ex["answer"]
            elif ex["type"] == "ordering":
                ans = ex["answer"]
            elif ex["type"] == "cloze_completion":
                ans = ex["answer"]
            else:
                ans = "I built and verified a local Python tracker."
            last = client.post(f"/api/learning/attempts/{attempt['id']}/responses", json={"exercise_id": ex["id"], "answer": ans})
            assert last.status_code == 200
        assert last.json()["status"] == "completed"
        cloze_fb = next(f for f in last.json()["feedback"] if f["exercise_id"] == "tense-faded-cloze")
        assert cloze_fb["status"] == "correct"


def test_phase4_fsrs_easy_days_fuzzing_and_hindi_l1_hints(tmp_path: Path) -> None:
    # Monday 2026-11-30 + 6 days = Sunday (sun). Setting easy_days=["sun"] nudges due day off Sunday.
    ref = date(2026, 11, 30)
    sched = fsrs6_schedule(
        stability=6.0,
        difficulty=5.0,
        state="review",
        repetitions=2,
        elapsed_days=6.0,
        rating="good",
        easy_days=["sat", "sun"],
        ref_date=ref,
        fuzz_seed="card-1:2:good",
    )
    due_weekday = (ref.toordinal() + sched["interval_days"]) % 7
    # Python date.fromordinal().weekday(): 5=Sat, 6=Sun
    assert date.fromordinal(ref.toordinal() + sched["interval_days"]).weekday() not in {5, 6}

    with TestClient(create_app(db_path=tmp_path / "p4_prefs.sqlite3")) as client:
        saved = client.put("/api/preferences", json={"easy_days": ["sat", "sun"], "enable_fuzz": True})
        assert saved.status_code == 200
        assert saved.json()["preferences"]["easy_days"] == ["sat", "sun"]
        assert saved.json()["preferences"]["enable_fuzz"] is True

    analysis = analyze_transcript("Myself Alok, I am having two projects and I didn't built a cloud server.")
    assert all(obs.get("hindi_hint") for obs in analysis["grammar_observations"])


def test_phase4_interleaved_drill_full_catalog_shadowing_pfa_and_kokoro(tmp_path: Path) -> None:
    kokoro = KokoroTTS(tmp_path / "missing.onnx", tmp_path / "missing.bin")
    assert kokoro.status().available is False
    assert kokoro.status().engine == "kokoro-82m"
    assert len(KokoroTTS._split_sentences("First point. Second point! Third?")) == 3

    with TestClient(create_app(db_path=tmp_path / "p4_all.sqlite3")) as client:
        cat = client.get("/api/career/studios-catalog").json()
        assert len(cat["gd_topics"]) == 5
        assert len(cat["dsa_problems"]) == 3
        assert len(cat["system_design_prompts"]) == 3

        sh = client.get("/api/career/shadowing-passages").json()
        assert len(sh["passages"]) == 3
        assert len(sh["hamada_rules"]) == 5

        interleaved = client.post("/api/career/mocks", json={"mode": "interleaved_drill"})
        assert interleaved.status_code == 201
        assert interleaved.json()["mock"]["question_count"] == 5

        dsa_lru = client.post("/api/career/mocks", json={"mode": "dsa_think_aloud", "dsa_problem_id": "lru_cache"})
        assert dsa_lru.status_code == 201
        assert "LRU Cache" in dsa_lru.json()["mock"]["title"]

        sd_gw = client.post("/api/career/mocks", json={"mode": "system_design", "system_design_id": "rate_limited_api_gateway"})
        assert sd_gw.status_code == 201
        assert "Rate-Limited" in sd_gw.json()["mock"]["title"]

        gd_rem = client.post("/api/career/mocks", json={"mode": "gd_studio", "gd_topic_id": "remote-vs-office"})
        assert gd_rem.status_code == 201
        assert "Remote vs. Office" in gd_rem.json()["mock"]["title"]

        intel = client.get("/api/intelligence/overview").json()
        assert all("pfa_priority" in s and "evidence_band" in s for s in intel["skills"])
