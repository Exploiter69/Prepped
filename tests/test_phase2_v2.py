"""Phase 2 v2 core backend verification tests:
- FSRS-6 DSR scheduler, interval previews, Placement Target-Date Cap, 4 Starter Decks, Schema v6 portability
- In-memory adaptive VAD acoustic fluency (>= 250 ms pauses, Articulation Rate, MLR) & local STT adapters
- 6 Practice scenarios & multi-scenario session API
- Local in-memory PDF resume text extraction & Resume-vs-JD gap analysis
- Open Learner Model 4-Band skills & Delivery Trend Sparklines
- Decoupled curriculum unit levels + cloze_completion & shadowing exercise evaluation
"""
from __future__ import annotations

import json
import math
import struct
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from prepped.career_prep import extract_resume_topics_and_questions, extract_text_from_pdf_bytes
from prepped.learning import load_curriculum
from prepped.main import create_app
from prepped.memory import fsrs6_retrievability, fsrs6_schedule
from prepped.voice.base import EngineStatus, SpeechToTextEngine, TextToSpeechEngine
from prepped.voice.service import VoiceService
from prepped.voice.stt import MoonshineSTT, WhisperCppSTT
from prepped.voice.vad import analyze_pcm_fluency, trim_silence_pcm


def _build_minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    compressed = zlib.compress(stream)
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Length " + str(len(compressed)).encode("ascii") + b" /Filter /FlateDecode >>\n"
        b"stream\n" + compressed + b"\nendstream\nendobj\n%%EOF\n"
    )


def test_phase2_fsrs6_target_date_cap_starter_decks_and_schema_v6_upgrade(tmp_path: Path) -> None:
    s1 = fsrs6_schedule(stability=0.0, difficulty=5.0, state="new", repetitions=0, elapsed_days=0.0, rating="good")
    s2 = fsrs6_schedule(stability=s1["stability"], difficulty=s1["difficulty"], state=s1["state"], repetitions=1, elapsed_days=s1["interval_days"], rating="good")
    assert s2["stability"] > s1["stability"]
    assert 0.0 < fsrs6_retrievability(1.0, s2["stability"]) <= 1.0

    with TestClient(create_app(db_path=tmp_path / "fsrs.sqlite3")) as client:
        decks = client.get("/api/memory/starter-decks").json()["decks"]
        assert len(decks) == 14
        installed = client.post("/api/memory/starter-decks/indian-english-contrasts/install")
        assert installed.status_code == 201
        assert installed.json()["added"] == 4
        # Re-installing must skip duplicates cleanly
        again = client.post("/api/memory/starter-decks/indian-english-contrasts/install")
        assert again.json()["added"] == 0 and again.json()["skipped_duplicates"] == 4

        # Set a placement target date 6 days from now -> intervals should cap at <= 3 days
        target = (datetime.now(timezone.utc).date() + timedelta(days=6)).isoformat()
        pref_resp = client.put("/api/preferences", json={"placement_target_date": target, "daily_review_cap": 15})
        assert pref_resp.status_code == 200
        assert pref_resp.json()["preferences"]["placement_target_date"] == target

        queue = client.get("/api/memory/review/queue").json()
        assert queue["scheduler"].startswith("FSRS-6")
        assert queue["placement_target_cap_days"] == 6
        card = queue["items"][0]
        assert set(card["interval_previews"]) == {"again", "hard", "good", "easy"}
        assert card["interval_previews"]["easy"] <= 3

        # Verify v5 backup upgrades cleanly to Schema v7 on restore
        v7_backup = client.get("/api/data/export").json()
        assert v7_backup["database_schema_version"] == 7
        v5_backup = json.loads(json.dumps(v7_backup))
        v5_backup["database_schema_version"] = 5
        for tbl in ("interview_sprints", "interview_autopsies", "community_packs", "peer_mock_sessions", "dpdp_consent_ledger", "local_funnel_events"):
            v5_backup["tables"].pop(tbl, None)
        for c in v5_backup["tables"]["learning_memory"]:
            for col in ("fsrs_stability", "fsrs_difficulty", "fsrs_state", "fsrs_desired_retention"):
                c.pop(col, None)
        for p in v5_backup["tables"]["learner_preferences"]:
            for col in ("placement_target_date", "daily_review_cap"):
                p.pop(col, None)
        restored = client.post("/api/data/restore", json={**v5_backup, "confirm_replace": True})
        assert restored.status_code == 200, restored.text
        assert client.get("/api/data/status").json()["database_schema_version"] == 7


def test_phase2_in_memory_vad_acoustic_fluency_and_local_stt_adapters(tmp_path: Path) -> None:
    pcm_vals = (
        [int(8000 * math.sin(2 * math.pi * 240 * i / 16000)) for i in range(16000)]
        + [int(100 * math.sin(2 * math.pi * 60 * i / 16000)) for i in range(7200)]
        + [int(8000 * math.sin(2 * math.pi * 260 * i / 16000)) for i in range(16000)]
    )
    pcm = struct.pack(f"<{len(pcm_vals)}h", *pcm_vals)
    fluency = analyze_pcm_fluency(pcm, "I built a local SQLite backend and verified automated tests.")
    assert fluency["pause_count"] == 1
    assert fluency["articulation_rate_sps"] > fluency["speech_rate_sps"]
    assert fluency["mean_length_of_run"] > 0
    assert len(trim_silence_pcm(pcm)) <= len(pcm)

    # Verify WhisperCppSTT and MoonshineSTT fail gracefully when models/binaries absent
    w_status = WhisperCppSTT(tmp_path / "missing.bin").status()
    assert w_status.kind == "stt" and w_status.engine == "whisper-local"
    m_status = MoonshineSTT().status()
    assert m_status.kind == "stt" and m_status.engine == "moonshine-onnx"

    class _OkSTT(SpeechToTextEngine):
        name = "stub-stt"
        def status(self) -> EngineStatus:
            return EngineStatus(kind="stt", engine=self.name, available=True, detail="ok")
        def transcribe(self, pcm_bytes: bytes) -> str:
            return "I built a local SQLite API and tested validation endpoints."

    class _NoTTS(TextToSpeechEngine):
        name = "stub-tts"
        def status(self) -> EngineStatus:
            return EngineStatus(kind="tts", engine=self.name, available=False, detail="off")
        def synthesize(self, text: str) -> bytes:
            return b""

    svc = VoiceService(_OkSTT(), _NoTTS(), decoder=lambda b, max_seconds=60: pcm)
    out = svc.transcribe(b"dummy-audio", "audio/webm")
    assert out["stored_audio"] is False
    assert out["acoustic_fluency"]["pause_count"] == 1


def test_phase2_six_practice_scenarios_pdf_resume_jd_gap_and_olm_trends(tmp_path: Path) -> None:
    pdf_bytes = _build_minimal_pdf("Skills Python FastAPI SQLite Linux Built timetable tracker with 40% faster queries")
    extracted_txt = extract_text_from_pdf_bytes(pdf_bytes)
    assert "FastAPI" in extracted_txt and "SQLite" in extracted_txt

    jd_res = extract_resume_topics_and_questions(
        extracted_txt,
        job_description="Looking for Python, FastAPI, Docker, Kubernetes, and PostgreSQL experience.",
    )
    assert "Python" in jd_res["jd_matched_skills"]
    assert "Docker" in jd_res["jd_gap_skills"]
    assert any(q["id"] == "resume_jd_gap" for q in jd_res["questions"])

    with TestClient(create_app(db_path=tmp_path / "p2_full.sqlite3")) as client:
        sc = client.get("/api/scenarios").json()
        assert sc["count"] >= 6
        ids = {item["id"] for item in sc["scenarios"]}
        assert {"project-explanation", "self-introduction-60s", "bug-postmortem", "non-technical-recruiter", "hackathon-internship-deep-dive", "behavioral-conflict"} <= ids

        sess = client.post("/api/sessions", json={"scenario_id": "bug-postmortem"})
        assert sess.status_code == 201
        s_body = sess.json()
        assert s_body["scenario_id"] == "bug-postmortem"
        for q in client.get("/api/scenarios/bug-postmortem").json()["questions"]:
            ans = client.post(
                f"/api/sessions/{s_body['id']}/answers",
                json={
                    "question_id": q["id"],
                    "answer_text": "I isolated the SQLite race condition and added an automated regression test to verify zero errors.",
                    "speaking_duration_seconds": 14.0,
                    "pause_count": 1,
                    "silence_seconds": 0.6,
                },
            )
            assert ans.status_code == 200

        pdf_resp = client.post("/api/career/resume/extract-pdf", content=pdf_bytes, headers={"Content-Type": "application/pdf"})
        assert pdf_resp.status_code == 200
        assert pdf_resp.json()["stored_file"] is False
        assert "FastAPI" in pdf_resp.json()["text"]

        overview = client.get("/api/progress/overview").json()
        assert overview["delivery_trends"]["sample_count"] == 1
        assert overview["delivery_trends"]["points"][0]["wpm"] is not None
        assert all("evidence_band" in s and "band_label" in s for s in overview["skills"])


def test_phase2_learning_cloze_shadowing_and_decoupled_unit_levels(tmp_path: Path) -> None:
    data = load_curriculum()
    # Confirm unit level_id can differ from track level_id cleanly
    custom = json.loads(json.dumps(data))
    custom["units"][0]["level_id"] = "developing"
    lesson = custom["lessons"][0]
    lesson["estimated_minutes"] = 12
    lesson["exercises"].append({
        "id": "cloze-demo",
        "type": "cloze_completion",
        "prompt": "Fill the two blanks with standard international phrasing.",
        "template": "I ___ two projects and chose SQLite ___ PostgreSQL.",
        "answer": ["have", "instead of"],
        "explanation": "Use 'have' for possession and 'instead of' for trade-offs.",
        "learning_outcome": "Complete faded worked-example clauses.",
        "estimated_minutes": 2,
        "skill_ids": lesson["skill_ids"],
        "source_ids": lesson["source_ids"],
    })
    lesson["exercises"].append({
        "id": "shadow-demo",
        "type": "shadowing",
        "prompt": "Shadow this 15-second sentence twice at 1.0x after previewing at 1.3x.",
        "audio_text": "I built a local SQLite backend so students can practise offline without latency.",
        "transcript": "I built a local SQLite backend so students can practise offline without latency.",
        "guidance": "Match clause pausing after 'backend' and 'offline'.",
        "learning_outcome": "Track natural thought-group rhythm.",
        "estimated_minutes": 2,
        "skill_ids": lesson["skill_ids"],
        "source_ids": lesson["source_ids"],
    })
    custom_path = tmp_path / "custom_curr.json"
    custom_path.write_text(json.dumps(custom), encoding="utf-8")

    with TestClient(create_app(db_path=tmp_path / "learn_p2.sqlite3", curriculum_path=custom_path)) as client:
        attempt = client.post("/api/learning/attempts", json={"lesson_id": lesson["id"]}).json()
        for ex in lesson["exercises"]:
            if ex["type"] in {"choice", "vocabulary", "listening"}:
                ans = ex["answer"]
            elif ex["type"] == "ordering":
                ans = ex["answer"]
            elif ex["type"] == "cloze_completion":
                ans = ["have", "instead of"]
            else:
                ans = "I built and verified the local backend."
            r = client.post(f"/api/learning/attempts/{attempt['id']}/responses", json={"exercise_id": ex["id"], "answer": ans})
            assert r.status_code == 200
        fb = r.json()["feedback"]
        cloze_fb = next(item for item in fb if item["exercise_id"] == "cloze-demo")
        assert cloze_fb["status"] == "correct"
