"""Local speech-to-text engines.

Vosk is the first adapter because its Python wheel works on CPU, the small
English model is about 40 MB compressed, and it needs no cloud account. The
model is never downloaded at application startup; see docs/VOICE.md.
"""
from __future__ import annotations

import importlib.util
import json
import threading
from pathlib import Path

from prepped.voice.base import EngineStatus, SpeechToTextEngine
from prepped.voice.errors import NoSpeechDetected, SpeechEngineError, VoiceUnavailable


class VoskSTT(SpeechToTextEngine):
    """Vosk/Kaldi offline recogniser using a model directory on disk."""

    name = "vosk"

    def __init__(self, model_dir: Path) -> None:
        self.model_dir = Path(model_dir)
        self._model = None
        self._load_lock = threading.Lock()
        self._recognise_lock = threading.Lock()

    def _model_present(self) -> bool:
        required = ("am", "conf", "graph")
        return self.model_dir.is_dir() and all((self.model_dir / part).is_dir() for part in required)

    def status(self) -> EngineStatus:
        if not self._model_present():
            return EngineStatus(
                kind="stt",
                engine=self.name,
                available=False,
                model=self.model_dir.name,
                detail=(
                    "Local speech-to-text model not found. Run ./scripts/setup_voice.sh "
                    "once, then restart Prepped. Text input still works."
                ),
            )
        if importlib.util.find_spec("vosk") is None:
            return EngineStatus(
                kind="stt",
                engine=self.name,
                available=False,
                model=self.model_dir.name,
                detail=(
                    "The Vosk Python package is not installed. Run "
                    "python -m pip install -e '.[voice]' or use the setup script. "
                    "Text input still works."
                ),
            )
        return EngineStatus(
            kind="stt",
            engine=self.name,
            available=True,
            model=self.model_dir.name,
            detail="Local Vosk speech-to-text model is installed.",
        )

    def _load_model(self):
        with self._load_lock:
            if self._model is None:
                try:
                    from vosk import Model
                except ImportError as exc:  # pragma: no cover - status covers this
                    raise VoiceUnavailable(
                        "The Vosk Python package is not installed. Use text input or run the voice setup script."
                    ) from exc
                try:
                    self._model = Model(str(self.model_dir))
                except Exception as exc:  # Vosk raises generic exceptions for bad models
                    raise SpeechEngineError(
                        "The local speech model could not be loaded. Check the setup instructions or type your answer."
                    ) from exc
            return self._model

    def transcribe(self, pcm: bytes) -> str:
        if not pcm:
            raise NoSpeechDetected("No audio was received. Try recording again or type your answer.")

        model = self._load_model()
        try:
            from vosk import KaldiRecognizer
        except ImportError as exc:  # pragma: no cover
            raise VoiceUnavailable(
                "The Vosk Python package is not installed. Use text input or run the voice setup script."
            ) from exc

        try:
            # Serialise recognisers for predictable CPU and memory use on a
            # single-user local app. The shared model is read-only.
            with self._recognise_lock:
                recognizer = KaldiRecognizer(model, 16_000)
                for start in range(0, len(pcm), 4_000):
                    recognizer.AcceptWaveform(pcm[start : start + 4_000])
                result = json.loads(recognizer.FinalResult())
        except Exception as exc:
            raise SpeechEngineError(
                "Local speech-to-text failed while reading the recording. Try again or type your answer."
            ) from exc

        text = " ".join(str(result.get("text", "")).split())
        if not text:
            raise NoSpeechDetected(
                "No clear speech was recognised. Try again closer to the microphone or type your answer."
            )
        return text


class GroqWhisperSTT(SpeechToTextEngine):
    """Groq-hosted fast Whisper transcription adapter (opt-in via GROQ_API_KEY).

    PCM is wrapped as an in-memory WAV and sent directly to Groq. No audio
    file is written to disk. The API key is read only by the server process.
    """

    name = "groq-whisper"
    remote = True
    endpoint = "https://api.groq.com/openai/v1/audio/transcriptions"
    model_name = "whisper-large-v3-turbo"

    def __init__(self, api_key: str, *, timeout_seconds: float = 45.0) -> None:
        self.api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds

    def status(self) -> EngineStatus:
        if not self.api_key:
            return EngineStatus(
                kind="stt", engine=self.name, available=False,
                model=self.model_name,
                detail="Groq API key is not configured. Set GROQ_API_KEY or use local Vosk.",
            )
        try:
            import httpx  # noqa: F401
        except ImportError:
            return EngineStatus(
                kind="stt", engine=self.name, available=False,
                model=self.model_name,
                detail='Groq transcription dependency missing. Install with: python -m pip install -e ".[voice-cloud]".',
            )
        return EngineStatus(
            kind="stt", engine=self.name, available=True,
            model=self.model_name,
            detail="Groq Whisper is ready. Recorded audio is sent to Groq for transcription.",
        )

    @staticmethod
    def _wav_bytes(pcm: bytes) -> bytes:
        import io
        import wave

        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16_000)
            wav.writeframes(pcm)
        return output.getvalue()

    def transcribe(self, pcm: bytes) -> str:
        import httpx

        if not self.api_key:
            raise VoiceUnavailable("Groq API key is not configured. Set GROQ_API_KEY or use local Vosk.")
        wav_bytes = self._wav_bytes(pcm)
        prompt = (
            "Transcribe this Indian English placement-interview answer accurately. "
            "Preserve the speaker's actual words, technical terms, names, and grammar. "
            "Do not summarize, translate, rewrite, or add words."
        )
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    self.endpoint,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    data={"model": self.model_name, "response_format": "json", "language": "en", "prompt": prompt},
                    files={"file": ("answer.wav", wav_bytes, "audio/wav")},
                )
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise SpeechEngineError("Groq transcription timed out. Try a shorter recording or type your answer.") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401:
                message = "Groq rejected the API key. Check GROQ_API_KEY and restart Prepped."
            elif status == 429:
                message = "Groq's free API limit was reached. Wait for the limit to reset or type your answer."
            elif status in (400, 413):
                message = "Groq could not process this recording. Try recording again or type your answer."
            else:
                message = f"Groq transcription service returned HTTP {status}. You can type your answer instead."
            raise SpeechEngineError(message) from exc
        except httpx.HTTPError as exc:
            raise SpeechEngineError("Could not reach Groq transcription. Check your internet connection or type your answer.") from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise SpeechEngineError("Groq returned an unreadable transcription response. You can type your answer instead.") from exc

        if not isinstance(payload, dict):
            raise SpeechEngineError("Groq returned an unreadable transcription response. You can type your answer instead.")
        text = payload.get("text", "")
        if not isinstance(text, str) or not text.strip():
            raise NoSpeechDetected("Groq did not detect speech. Try recording again or type your answer.")
        return text.strip()



class WhisperCppSTT(SpeechToTextEngine):
    """Optional quantized local Whisper adapter (whisper.cpp CLI or faster-whisper).

    Improves Indian-English offline accuracy over Vosk while fitting within an
    8 GB RAM laptop envelope (tiny.en / base.en / small.en GGML q4_0 or int8).
    Processes WAV strictly via in-memory pipes or ephemeral /dev/shm where available.
    """

    name = "whisper-local"

    def __init__(self, model_path: Path, *, binary: str | None = None, timeout_seconds: float = 45.0) -> None:
        self.model_path = Path(model_path)
        self.binary = binary
        self.timeout_seconds = timeout_seconds
        self._recognise_lock = threading.Lock()

    def _find_cli(self) -> str | None:
        import shutil

        for candidate in ([self.binary] if self.binary else []) + ["whisper-cli", "whisper-cpp", "main"]:
            if candidate:
                found = shutil.which(candidate)
                if found:
                    return found
        return None

    def status(self) -> EngineStatus:
        cli = self._find_cli()
        has_faster = importlib.util.find_spec("faster_whisper") is not None
        if not self.model_path.exists() and not has_faster:
            return EngineStatus(
                kind="stt",
                engine=self.name,
                available=False,
                model=self.model_path.name,
                detail="Quantized Whisper model not found. Place a GGML model (e.g. ggml-base.en-q4_0.bin) in models/ or install faster-whisper.",
            )
        if cli is None and not has_faster:
            return EngineStatus(
                kind="stt",
                engine=self.name,
                available=False,
                model=self.model_path.name,
                detail="Neither whisper-cli (whisper.cpp) nor faster-whisper is installed. Falling back to Vosk or text input.",
            )
        backend = "whisper.cpp" if (cli and self.model_path.is_file()) else "faster-whisper"
        return EngineStatus(
            kind="stt",
            engine=self.name,
            available=True,
            model=self.model_path.name,
            detail=f"Local quantized Whisper ({backend}) is ready on-device.",
        )

    def transcribe(self, pcm: bytes) -> str:
        import io
        import subprocess
        import tempfile
        import wave

        if not pcm:
            raise NoSpeechDetected("No audio was received. Try recording again or type your answer.")

        from prepped.voice.vad import trim_silence_pcm

        trimmed = trim_silence_pcm(pcm)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16_000)
            wav.writeframes(trimmed)
        wav_bytes = buf.getvalue()

        cli = self._find_cli()
        if cli and self.model_path.is_file():
            shm_root = "/dev/shm" if Path("/dev/shm").is_dir() else None
            with self._recognise_lock:
                with tempfile.NamedTemporaryFile(suffix=".wav", dir=shm_root, delete=True) as tmp:
                    tmp.write(wav_bytes)
                    tmp.flush()
                    try:
                        proc = subprocess.run(
                            [cli, "-m", str(self.model_path), "-f", tmp.name, "-l", "en", "--no-timestamps"],
                            capture_output=True,
                            text=True,
                            timeout=self.timeout_seconds,
                            check=False,
                        )
                    except subprocess.TimeoutExpired as exc:
                        raise SpeechEngineError("Local Whisper transcription timed out. Try a shorter clip or type your answer.") from exc
                    if proc.returncode != 0:
                        raise SpeechEngineError("Local whisper.cpp failed to transcribe the recording.")
                    text = " ".join(proc.stdout.split())
                    if not text:
                        raise NoSpeechDetected("No clear speech was recognised. Try again or type your answer.")
                    return text

        if importlib.util.find_spec("faster_whisper") is not None:
            from faster_whisper import WhisperModel  # type: ignore

            model_ref = str(self.model_path) if self.model_path.exists() else "base.en"
            with self._recognise_lock:
                model = WhisperModel(model_ref, device="cpu", compute_type="int8")
                segments, _ = model.transcribe(io.BytesIO(wav_bytes), language="en", vad_filter=False)
                text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
            if not text:
                raise NoSpeechDetected("No clear speech was recognised. Try again or type your answer.")
            return text

        raise VoiceUnavailable("No local Whisper runtime is installed.")


class MoonshineSTT(SpeechToTextEngine):
    """Optional variable-length local Moonshine ONNX adapter (zero 30s padding overhead)."""

    name = "moonshine-onnx"

    def __init__(self, model_name: str = "moonshine/base") -> None:
        self.model_name = model_name
        self._recognise_lock = threading.Lock()

    def status(self) -> EngineStatus:
        if importlib.util.find_spec("moonshine_onnx") is None:
            return EngineStatus(
                kind="stt",
                engine=self.name,
                available=False,
                model=self.model_name,
                detail="moonshine-onnx is not installed. Install moonshine-onnx or use Whisper/Vosk.",
            )
        return EngineStatus(
            kind="stt",
            engine=self.name,
            available=True,
            model=self.model_name,
            detail="Local Moonshine ONNX variable-length STT is ready.",
        )

    def transcribe(self, pcm: bytes) -> str:
        if not pcm:
            raise NoSpeechDetected("No audio was received. Try recording again or type your answer.")
        if importlib.util.find_spec("moonshine_onnx") is None:
            raise VoiceUnavailable("moonshine-onnx is not installed.")
        import numpy as np  # type: ignore
        import moonshine_onnx  # type: ignore

        samples = np.frombuffer(pcm[: len(pcm) - (len(pcm) % 2)], dtype=np.int16).astype(np.float32) / 32768.0
        with self._recognise_lock:
            result = moonshine_onnx.transcribe(samples, self.model_name)
        text = " ".join(result).strip() if isinstance(result, list) else str(result).strip()
        if not text:
            raise NoSpeechDetected("No clear speech was recognised. Try again or type your answer.")
        return text
