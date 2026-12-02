"""In-memory Voice Activity Detection (Silero VAD ONNX with adaptive PCM fallback).

Operates strictly on in-memory 16 kHz 16-bit mono PCM buffers (zero disk writes).
Measures SLA-grounded acoustic fluency (Bosker et al. 2013; de Jong & Bosker 2013):
- Silent pauses >= 250 ms (and long stalls >= 900 ms)
- Speech Rate (syllables / total duration) vs Articulation Rate (syllables / pure speaking time)
- Mean Length of Run (syllables per continuous speech run between >= 250 ms pauses)
"""
from __future__ import annotations

import array
import math
import os
import sys
from pathlib import Path
from typing import Any

from prepped.speaking_analytics import _count_syllables, _word_tokens

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 512  # 32 ms at 16 kHz (matches Silero VAD v5/v6 chunk size)
FRAME_MS = (FRAME_SAMPLES / SAMPLE_RATE) * 1000.0
MIN_SILENT_PAUSE_MS = 250.0
LONG_PAUSE_MS = 900.0


def _pcm_to_floats(pcm: bytes) -> list[float]:
    if not pcm:
        return []
    usable = len(pcm) - (len(pcm) % 2)
    if usable <= 0:
        return []
    samples = array.array("h")
    samples.frombytes(pcm[:usable])
    if sys.byteorder != "little":
        samples.byteswap()
    return [s / 32768.0 for s in samples]


def _silero_speech_probs(samples: list[float], model_path: Path) -> list[float] | None:
    """Run optional Silero VAD ONNX model in memory when onnxruntime + model exist."""
    if not model_path.is_file():
        return None
    try:
        import numpy as np  # type: ignore
        import onnxruntime as ort  # type: ignore
    except ImportError:
        return None
    try:
        sess = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        input_names = {inp.name for inp in sess.get_inputs()}
        state = np.zeros((2, 1, 128), dtype=np.float32)
        sr = np.array(SAMPLE_RATE, dtype=np.int64)
        probs: list[float] = []
        for idx in range(0, len(samples) - FRAME_SAMPLES + 1, FRAME_SAMPLES):
            chunk = np.array([samples[idx : idx + FRAME_SAMPLES]], dtype=np.float32)
            feeds: dict[str, Any] = {"input": chunk, "sr": sr}
            if "state" in input_names:
                feeds["state"] = state
                out = sess.run(None, feeds)
                probs.append(float(out[0].squeeze()))
                state = out[1]
            else:
                return None
        return probs
    except Exception:
        return None


def _adaptive_pcm_speech_flags(samples: list[float]) -> list[bool]:
    """Adaptive noise-floor energy VAD resistant to steady hostel fan noise."""
    frame_rms: list[float] = []
    for idx in range(0, len(samples) - FRAME_SAMPLES + 1, FRAME_SAMPLES):
        chunk = samples[idx : idx + FRAME_SAMPLES]
        mean_sq = sum(x * x for x in chunk) / FRAME_SAMPLES
        frame_rms.append(math.sqrt(mean_sq))
    if not frame_rms:
        return []
    sorted_rms = sorted(frame_rms)
    low_count = max(1, int(len(sorted_rms) * 0.15))
    noise_floor = sum(sorted_rms[:low_count]) / low_count
    peak_rms = sorted_rms[-1]
    if peak_rms < 0.005:
        return [False] * len(frame_rms)
    threshold = max(0.012, min(peak_rms * 0.35, noise_floor * 2.4 + 0.006))
    raw = [r >= threshold for r in frame_rms]
    smoothed = list(raw)
    for i in range(1, len(raw) - 1):
        if not raw[i] and raw[i - 1] and raw[i + 1]:
            smoothed[i] = True
    return smoothed


def detect_speech_segments(pcm: bytes, *, silero_model_path: Path | None = None) -> tuple[list[tuple[float, float]], str, float]:
    """Return (speech_segments_sec, vad_engine_name, total_duration_sec) from 16 kHz mono PCM."""
    samples = _pcm_to_floats(pcm)
    total_sec = round(len(samples) / SAMPLE_RATE, 2) if samples else 0.0
    if len(samples) < FRAME_SAMPLES:
        return [], "adaptive-pcm-vad", total_sec

    model_p = silero_model_path or Path(
        os.environ.get("PREPPED_SILERO_VAD_MODEL", Path(__file__).resolve().parents[2] / "models" / "silero_vad.onnx")
    )
    probs = _silero_speech_probs(samples, model_p)
    if probs is not None:
        flags = [p >= 0.5 for p in probs]
        engine = "silero-onnx"
    else:
        flags = _adaptive_pcm_speech_flags(samples)
        engine = "adaptive-pcm-vad"

    segments: list[tuple[float, float]] = []
    in_speech = False
    start_idx = 0
    for idx, is_speech in enumerate(flags):
        if is_speech and not in_speech:
            in_speech = True
            start_idx = idx
        elif not is_speech and in_speech:
            in_speech = False
            segments.append(((start_idx * FRAME_SAMPLES) / SAMPLE_RATE, (idx * FRAME_SAMPLES) / SAMPLE_RATE))
    if in_speech:
        segments.append(((start_idx * FRAME_SAMPLES) / SAMPLE_RATE, (len(flags) * FRAME_SAMPLES) / SAMPLE_RATE))

    merged: list[tuple[float, float]] = []
    min_gap = MIN_SILENT_PAUSE_MS / 1000.0
    for start_s, end_s in segments:
        if merged and (start_s - merged[-1][1]) < min_gap:
            merged[-1] = (merged[-1][0], end_s)
        else:
            merged.append((start_s, end_s))
    return merged, engine, total_sec


def trim_silence_pcm(pcm: bytes, *, pad_ms: float = 160.0, silero_model_path: Path | None = None) -> bytes:
    """Trim leading/trailing silence in memory to prevent Whisper hallucinations on silent edges."""
    segments, _, _ = detect_speech_segments(pcm, silero_model_path=silero_model_path)
    if not segments:
        return pcm
    pad_samples = int((pad_ms / 1000.0) * SAMPLE_RATE)
    total_samples = len(pcm) // 2
    start_sample = max(0, int(segments[0][0] * SAMPLE_RATE) - pad_samples)
    end_sample = min(total_samples, int(segments[-1][1] * SAMPLE_RATE) + pad_samples)
    if end_sample <= start_sample:
        return pcm
    return pcm[start_sample * 2 : end_sample * 2]




def _estimate_frame_f0_hz(frame: list[float], sample_rate: int = SAMPLE_RATE) -> float | None:
    """Pure-Python normalized autocorrelation pitch estimator for voiced human speech (80-350 Hz)."""
    n = len(frame)
    if n < 320:
        return None
    mean = sum(frame) / n
    centered = [x - mean for x in frame]
    energy = sum(x * x for x in centered)
    if energy < 1e-4:
        return None
    min_lag = max(1, int(sample_rate / 350.0))  # ~45 samples
    max_lag = min(n // 2, int(sample_rate / 80.0))  # ~200 samples
    best_lag = 0
    best_corr = 0.0
    # Step by 2 samples for fast O(N*L/2) execution (<20 ms on 30s audio on any CPU)
    for lag in range(min_lag, max_lag + 1):
        dot = 0.0
        e1 = 0.0
        e2 = 0.0
        limit = n - lag
        for i in range(0, limit, 2):
            a = centered[i]
            b = centered[i + lag]
            dot += a * b
            e1 += a * a
            e2 += b * b
        denom = math.sqrt(e1 * e2)
        if denom > 1e-8:
            corr = dot / denom
            if corr > best_corr:
                best_corr = corr
                best_lag = lag
    if best_corr < 0.52 or best_lag <= 0:
        return None
    return sample_rate / float(best_lag)


def analyze_pcm_prosody(pcm: bytes) -> dict[str, Any]:
    """Measure vocal pitch range (semitones) and energy dynamics strictly in memory.

    Never grades accent; solely checks whether pitch and energy stay flat/monotone
    vs. natural vocal emphasis so speakers keep interviewers engaged.
    """
    samples = _pcm_to_floats(pcm)
    window = 640  # 40 ms at 16 kHz (enough for 3+ periods of 80 Hz)
    hop = 480  # 30 ms hop
    if len(samples) < window:
        return {
            "status": "insufficient_voiced_speech",
            "voiced_frames": 0,
            "median_f0_hz": None,
            "pitch_range_semitones": None,
            "energy_variation_cv": None,
            "note": "Speak for at least 3 seconds to measure vocal pitch dynamics.",
        }

    f0_values: list[float] = []
    voiced_rms: list[float] = []
    # Cap analysis to first 45s (at most ~1500 frames) for predictable <30ms latency
    max_samples = min(len(samples), SAMPLE_RATE * 45)
    for start in range(0, max_samples - window + 1, hop):
        frame = samples[start : start + window]
        rms = math.sqrt(sum(x * x for x in frame) / window)
        if rms < 0.015:
            continue
        f0 = _estimate_frame_f0_hz(frame)
        if f0 is not None:
            f0_values.append(f0)
            voiced_rms.append(rms)

    voiced_count = len(f0_values)
    if voiced_count < 6:
        return {
            "status": "insufficient_voiced_speech",
            "voiced_frames": voiced_count,
            "median_f0_hz": None,
            "pitch_range_semitones": None,
            "energy_variation_cv": None,
            "note": "Not enough voiced speech frames to estimate vocal pitch variation.",
        }

    sorted_f0 = sorted(f0_values)
    median_f0 = sorted_f0[voiced_count // 2]
    p10 = sorted_f0[max(0, int(voiced_count * 0.10))]
    p90 = sorted_f0[min(voiced_count - 1, int(voiced_count * 0.90))]
    pitch_range_st = round(12.0 * math.log2(p90 / p10), 2) if p10 > 0 and p90 >= p10 else 0.0

    mean_rms = sum(voiced_rms) / voiced_count
    rms_var = sum((r - mean_rms) ** 2 for r in voiced_rms) / voiced_count
    energy_cv = round(math.sqrt(rms_var) / mean_rms, 2) if mean_rms > 1e-6 else 0.0

    if pitch_range_st < 2.2 and energy_cv < 0.25:
        status = "flat_monotone"
        note = (
            f"Pitch stayed fairly flat ({pitch_range_st:.1f} semitones span) — emphasize key decision verbs "
            "and lift energy slightly on your takeaway line."
        )
    elif pitch_range_st >= 4.5 or energy_cv >= 0.35:
        status = "expressive"
        note = f"Natural vocal variation ({pitch_range_st:.1f} semitones pitch span) — lively, engaging delivery."
    else:
        status = "steady"
        note = f"Steady vocal delivery ({pitch_range_st:.1f} semitones span) — highlight one key metric or trade-off with a brief pause."

    return {
        "status": status,
        "voiced_frames": voiced_count,
        "median_f0_hz": round(median_f0, 1),
        "pitch_range_semitones": pitch_range_st,
        "energy_variation_cv": energy_cv,
        "note": note,
    }


def analyze_pcm_fluency(
    pcm: bytes,
    transcript: str = "",
    *,
    silero_model_path: Path | None = None,
) -> dict[str, Any]:
    """Compute SLA-grounded acoustic fluency metrics directly from in-memory 16 kHz PCM."""
    segments, engine, total_sec = detect_speech_segments(pcm, silero_model_path=silero_model_path)
    speech_sec = round(sum(max(0.0, e - s) for s, e in segments), 2)
    silence_sec = round(max(0.0, total_sec - speech_sec), 2)

    pauses: list[float] = []
    for prev, nxt in zip(segments, segments[1:]):
        gap = nxt[0] - prev[1]
        if gap >= (MIN_SILENT_PAUSE_MS / 1000.0):
            pauses.append(round(gap, 3))

    pause_count = len(pauses)
    long_pause_count = sum(1 for g in pauses if g >= (LONG_PAUSE_MS / 1000.0))
    pauses_per_min = round((pause_count / total_sec) * 60.0, 1) if total_sec >= 2.0 else None

    tokens = _word_tokens(transcript or "")
    syllables = sum(_count_syllables(m.group(0)) for m in tokens)
    speech_rate_sps = round(syllables / total_sec, 2) if (total_sec >= 2.0 and syllables > 0) else None
    articulation_rate_sps = round(syllables / speech_sec, 2) if (speech_sec >= 1.5 and syllables > 0) else None
    run_count = max(1, len(segments)) if segments else 0
    mean_length_of_run = round(syllables / run_count, 1) if (run_count > 0 and syllables > 0) else None

    note = (
        f"Measured in memory via {engine}: {pause_count} pause(s) >= 250 ms"
        + (f", articulation rate {articulation_rate_sps} syl/s" if articulation_rate_sps is not None else "")
        + (f", mean length of run {mean_length_of_run} syl." if mean_length_of_run is not None else ".")
    )
    return {
        "vad_engine": engine,
        "total_duration_seconds": total_sec,
        "speech_duration_seconds": speech_sec,
        "silence_seconds": silence_sec,
        "pause_count": pause_count,
        "long_pause_count": long_pause_count,
        "pauses_per_minute": pauses_per_min,
        "speech_rate_sps": speech_rate_sps,
        "articulation_rate_sps": articulation_rate_sps,
        "mean_length_of_run": mean_length_of_run,
        "prosody": analyze_pcm_prosody(pcm),
        "note": note,
    }
