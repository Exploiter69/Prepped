"""Application-level voice service combining local STT, TTS, and audio rules."""
from __future__ import annotations

import hashlib
import inspect
import os
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prepped.voice.audio import decode_audio_to_pcm
from prepped.voice.base import SpeechToTextEngine, TextToSpeechEngine
from prepped.voice.errors import (
    AudioTooLarge,
    InvalidAudio,
    InvalidSpeechText,
    VoiceUnavailable,
)
from prepped.voice.stt import GroqWhisperSTT, MoonshineSTT, VoskSTT, WhisperCppSTT
from prepped.voice.vad import analyze_pcm_fluency
from prepped.voice.tts import EspeakTTS, GroqOrpheusTTS, KokoroTTS, PiperTTS


ROOT = Path(__file__).resolve().parent.parent.parent


@dataclass(frozen=True)
class VoiceSettings:
    """Bounds for local voice work; all are intentionally modest."""

    max_audio_bytes: int = 12 * 1024 * 1024
    max_recording_seconds: int = 60
    max_tts_characters: int = 1_200


AudioDecoder = Callable[..., bytes]


class VoiceService:
    """Coordinates local engines while keeping the HTTP layer thin."""

    def __init__(
        self,
        stt: SpeechToTextEngine,
        tts: TextToSpeechEngine,
        *,
        decoder: AudioDecoder = decode_audio_to_pcm,
        settings: VoiceSettings | None = None,
    ) -> None:
        self.stt = stt
        self.tts = tts
        self.decoder = decoder
        self.settings = settings or VoiceSettings()
        self.local_tts_fallback: TextToSpeechEngine | None = None
        self._tts_cache: OrderedDict[str, bytes] = OrderedDict()
        self._tts_cache_bytes = 0
        self._tts_cache_lock = threading.Lock()
        self._tts_cache_max_entries = 6
        self._tts_cache_max_bytes = 8 * 1024 * 1024

    def status(self) -> dict[str, Any]:
        stt_status = self.stt.status()
        tts_status = self.tts.status()
        return {
            "stt": stt_status.as_dict(),
            "tts": tts_status.as_dict(),
            "limits": {
                "max_recording_seconds": self.settings.max_recording_seconds,
                "max_audio_bytes": self.settings.max_audio_bytes,
                "max_tts_characters": self.settings.max_tts_characters,
            },
            "privacy": (
                ("Microphone recordings are sent to Groq for transcription; " if getattr(self.stt, "remote", False) else "")
                + ("Prompt text is sent to Groq for TTS. " if getattr(self.tts, "remote", False) else "")
                + "Prepped does not save raw audio. Use only recordings and prompt text you are comfortable sending."
                if getattr(self.stt, "remote", False) or getattr(self.tts, "remote", False)
                else "Recordings are decoded and transcribed in memory on this computer. Prepped does not save raw audio or send voice content to a remote provider."
            ),
            "fallback": "Text input remains available if recording or transcription fails.",
        }

    def transcribe(self, audio_bytes: bytes, content_type: str = "") -> dict[str, Any]:
        if not audio_bytes:
            raise InvalidAudio("No audio was received. Record an answer or type it instead.")
        if len(audio_bytes) > self.settings.max_audio_bytes:
            raise AudioTooLarge(
                "The recording is too long to transcribe. Keep it under "
                f"{self.settings.max_recording_seconds} seconds or type your answer."
            )

        stt_status = self.stt.status()
        if not stt_status.available:
            raise VoiceUnavailable(stt_status.detail)

        # Content type is accepted for diagnostics/adapters; ffmpeg detects the
        # container itself. Nothing is written to disk.
        del content_type
        pcm = self.decoder(
            audio_bytes,
            max_seconds=self.settings.max_recording_seconds,
        )
        text = self.stt.transcribe(pcm)
        engine = self.stt.status()
        fluency = analyze_pcm_fluency(pcm, text) if pcm else None
        return {
            "text": text,
            "engine": engine.engine,
            "model": engine.model,
            "audio_bytes": len(audio_bytes),
            "stored_audio": False,
            "acoustic_fluency": fluency,
        }

    @staticmethod
    def _invoke_tts(engine: TextToSpeechEngine, text: str, speed: float) -> bytes:
        try:
            sig = inspect.signature(engine.synthesize)
            if "speed" in sig.parameters:
                return engine.synthesize(text, speed=speed)
        except (ValueError, TypeError):
            pass
        return engine.synthesize(text)

    def synthesize(self, text: str, *, speed: float = 1.0) -> bytes:
        clean = " ".join(text.split())
        if not clean:
            raise InvalidSpeechText("No question text was provided to speak.")
        if len(clean) > self.settings.max_tts_characters:
            raise InvalidSpeechText("The question is too long to speak locally.")
        clamped_speed = round(max(0.7, min(1.5, float(speed or 1.0))), 2)
        cache_key = hashlib.sha256(f"{clamped_speed:.2f}|{clean}".encode("utf-8")).hexdigest()
        with self._tts_cache_lock:
            cached = self._tts_cache.get(cache_key)
            if cached is not None:
                self._tts_cache.move_to_end(cache_key)
                return cached

        tts_status = self.tts.status()
        if not tts_status.available:
            raise VoiceUnavailable(tts_status.detail)
        try:
            audio = self._invoke_tts(self.tts, clean, clamped_speed)
        except Exception:
            if not getattr(self.tts, "remote", False):
                raise
            fallback = self.local_tts_fallback
            if fallback is None or not fallback.status().available:
                raise
            audio = self._invoke_tts(fallback, clean, clamped_speed)
        if audio and len(audio) <= self._tts_cache_max_bytes:
            with self._tts_cache_lock:
                prior = self._tts_cache.pop(cache_key, None)
                if prior:
                    self._tts_cache_bytes -= len(prior)
                self._tts_cache[cache_key] = audio
                self._tts_cache_bytes += len(audio)
                while (len(self._tts_cache) > self._tts_cache_max_entries
                       or self._tts_cache_bytes > self._tts_cache_max_bytes):
                    _, evicted = self._tts_cache.popitem(last=False)
                    self._tts_cache_bytes -= len(evicted)
        return audio


def build_voice_service(root: Path = ROOT) -> VoiceService:
    """Build the default local stack without downloading or loading models.

    Environment overrides let another local engine/model be selected without
    changing application code.
    """
    stt_model = Path(
        os.environ.get(
            "PREPPED_STT_MODEL_DIR",
            root / "models" / "vosk-model-small-en-us-0.15",
        )
    )
    piper_model = Path(
        os.environ.get(
            "PREPPED_PIPER_MODEL",
            root / "models" / "piper" / "en_US-lessac-medium.onnx",
        )
    )

    piper = PiperTTS(piper_model)
    espeak = EspeakTTS(os.environ.get("PREPPED_ESPEAK_BIN"))
    # Prefer the better local voice, but never require it: espeak-ng keeps
    # spoken prompts working on a machine without the optional Piper model.
    tts: TextToSpeechEngine = piper if piper.status().available else espeak
    groq_api_key = os.environ.get("GROQ_API_KEY", "").strip()
    kokoro_model = Path(os.environ.get("PREPPED_KOKORO_MODEL", root / "models" / "kokoro" / "kokoro-v1.0.int8.onnx"))
    kokoro_voices = Path(os.environ.get("PREPPED_KOKORO_VOICES", root / "models" / "kokoro" / "voices-v1.0.bin"))
    kokoro = KokoroTTS(kokoro_model, kokoro_voices)
    preferred_local_tts = os.environ.get("PREPPED_TTS_ENGINE", "piper").strip().lower()
    if preferred_local_tts == "kokoro" and kokoro.status().available:
        local_tts: TextToSpeechEngine = kokoro
    else:
        local_tts = piper if piper.status().available else espeak
    remote_tts = GroqOrpheusTTS(groq_api_key)
    if groq_api_key and remote_tts.status().available:
        tts: TextToSpeechEngine = remote_tts
    else:
        tts = local_tts
    preferred_local_stt = os.environ.get("PREPPED_STT_ENGINE", "auto").strip().lower()
    whisper_model = Path(os.environ.get("PREPPED_WHISPER_MODEL", root / "models" / "ggml-base.en-q4_0.bin"))
    whisper_stt = WhisperCppSTT(whisper_model)
    moonshine_stt = MoonshineSTT(os.environ.get("PREPPED_MOONSHINE_MODEL", "moonshine/base"))
    vosk_stt = VoskSTT(stt_model)

    if preferred_local_stt == "whisper" and whisper_stt.status().available:
        local_stt: SpeechToTextEngine = whisper_stt
    elif preferred_local_stt == "moonshine" and moonshine_stt.status().available:
        local_stt = moonshine_stt
    elif preferred_local_stt == "auto" and whisper_stt.status().available:
        local_stt = whisper_stt
    else:
        local_stt = vosk_stt

    remote_stt = GroqWhisperSTT(groq_api_key)
    if groq_api_key and remote_stt.status().available:
        stt: SpeechToTextEngine = remote_stt
    else:
        stt = local_stt
    service = VoiceService(stt, tts)
    service.local_tts_fallback = local_tts
    return service
