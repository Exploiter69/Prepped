"""Unit and FastAPI integration tests for Phase 10B:
- Local Ollama & OpenAI-Compatible Provider (structured JSON, zero API key for Ollama)
- Multi-Turn Stateful Interview Memory (contradiction & continuity detection)
- Pure-Python In-Memory Acoustic Prosody Engine (monotone vs. expressive F0 span)
- Acoustic Ramble Interruption Evaluator
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from fastapi.testclient import TestClient

from prepped.ai_provider import COACHING_JSON_SCHEMA, call_cloud_provider
from prepped.main import create_app
from prepped.voice.vad import analyze_pcm_fluency, analyze_pcm_prosody


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase10b.sqlite3")
    return TestClient(app)


def _synth_voiced_pcm(freqs_hz: list[float], seg_sec: float = 0.25, sr: int = 16000) -> bytes:
    samples: list[int] = []
    for idx, f in enumerate(freqs_hz):
        amp = 9000 if idx % 2 == 0 else 13000
        n = int(seg_sec * sr)
        for i in range(n):
            t = i / sr
            val = amp * (0.75 * math.sin(2 * math.pi * f * t) + 0.25 * math.sin(2 * math.pi * 2 * f * t))
            samples.append(max(-32767, min(32767, int(val))))
    return struct.pack(f"<{len(samples)}h", *samples)


def test_ollama_and_openai_compatible_providers_with_mock_http(tmp_path: Path) -> None:
    calls: list[tuple[str, dict, dict]] = []

    def _mock_post(url: str, headers: dict, payload: dict, timeout: float = 25.0):
        calls.append((url, headers, payload))
        sample_json = json.dumps({
            "strengths": ["Clear local architecture"],
            "clarifications": ["Quantify write lock contention"],
            "rewrites": [{"original": "we built it", "clearer": "I built the SQLite layer", "why": "Personal ownership"}],
            "followup_question": "What breaks first at 10x concurrent writes?",
        })
        if "/api/chat" in url:
            return 200, {"message": {"role": "assistant", "content": sample_json}}
        return 200, {"choices": [{"message": {"content": sample_json}}]}

    # 1. Local Ollama requires NO API key and sends native structured JSON `format`
    out_ollama = call_cloud_provider(
        "ollama",
        "qwen2.5:1.5b",
        "",
        "System",
        "User",
        response_schema=COACHING_JSON_SCHEMA,
        base_url="http://127.0.0.1:11434",
        http_post=_mock_post,
    )
    assert "Clear local architecture" in out_ollama
    assert calls[0][0] == "http://127.0.0.1:11434/api/chat"
    assert calls[0][2]["format"] == COACHING_JSON_SCHEMA

    # 2. OpenAI-Compatible cloud/LAN endpoint sends Bearer key + json_schema
    out_compat = call_cloud_provider(
        "openai_compatible",
        "deepseek/deepseek-chat",
        "sk-test-key",
        "System",
        "User",
        response_schema=COACHING_JSON_SCHEMA,
        base_url="https://openrouter.ai/api/v1",
        http_post=_mock_post,
    )
    assert "Clear local architecture" in out_compat
    assert calls[1][0] == "https://openrouter.ai/api/v1/chat/completions"
    assert calls[1][1]["Authorization"] == "Bearer sk-test-key"

    # 3. Config persistence & graceful offline Ollama detection via API
    with _client(tmp_path) as client:
        put_res = client.put(
            "/api/ai/config",
            json={
                "enabled": True,
                "provider": "ollama",
                "model": "qwen2.5:1.5b",
                "base_url": "http://127.0.0.1:11434",
                "consent_acknowledged": True,
                "daily_request_limit": 50,
            },
        )
        assert put_res.status_code == 200
        cfg = put_res.json()["ai"]
        assert cfg["provider"] == "ollama"
        assert cfg["is_local_only"] is True
        assert cfg["has_api_key"] is True


def test_pure_python_acoustic_prosody_distinguishes_monotone_vs_expressive() -> None:
    flat_pcm = _synth_voiced_pcm([140.0] * 12)
    flat = analyze_pcm_prosody(flat_pcm)
    assert flat["voiced_frames"] >= 10
    assert flat["pitch_range_semitones"] is not None and flat["pitch_range_semitones"] < 2.0

    expressive_pcm = _synth_voiced_pcm([120.0, 165.0, 130.0, 210.0, 145.0, 195.0, 125.0, 200.0, 140.0, 185.0])
    expr = analyze_pcm_prosody(expressive_pcm)
    assert expr["status"] == "expressive"
    assert expr["pitch_range_semitones"] >= 4.5

    fluency = analyze_pcm_fluency(expressive_pcm, "I built a FastAPI backend and tested it thoroughly.")
    assert fluency["prosody"]["status"] == "expressive"


def test_stateful_interview_memory_detects_cross_turn_contradiction_and_interruption(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        # Cross-turn contradiction: Turn 1 SQLite local-first -> Turn 2 Kafka + Kubernetes microservices
        contra = client.post(
            "/api/realworld/stateful-probe",
            json={
                "previous_turns": [
                    {
                        "prompt": "Why this database?",
                        "answer_text": "I chose SQLite and a local-first architecture because simplicity mattered.",
                    }
                ],
                "current_transcript": "To handle our next update, I will migrate everything to Kafka and Kubernetes microservices.",
                "current_prompt": "How would you scale it?",
            },
        )
        assert contra.status_code == 200
        cdata = contra.json()
        assert cdata["contradiction_detected"] is True
        assert cdata["referenced_turn"] == 1
        assert "Turn 1" in cdata["question"]

        # Acoustic ramble interruption check
        intr = client.post(
            "/api/realworld/interruption-check",
            json={
                "draft_text": "So basically our project was an interesting college idea that everyone liked in semester two.",
                "elapsed_seconds": 52,
                "persona": "impatient_panelist",
            },
        )
        assert intr.status_code == 200
        idata = intr.json()
        assert idata["should_interrupt"] is True
        assert "Hold on" in idata["interruption_cue"]
