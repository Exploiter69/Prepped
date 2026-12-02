#!/usr/bin/env bash
# Explicit, one-time local voice setup. Nothing here runs at application start.
#
# Usage:
#   ./scripts/setup_voice.sh            # Vosk STT + optional Piper TTS + Groq voice HTTP adapter + Piper voice
#   ./scripts/setup_voice.sh --stt-only    # Vosk STT + Groq HTTP adapter; espeak-ng is the TTS fallback
#   ./scripts/setup_voice.sh --silero-vad  # Also download Silero VAD v6 ONNX (~2.3 MB) for acoustic fluency
#   ./scripts/setup_voice.sh --whisper-cpp # Also download quantized whisper.cpp base.en q4_0 (~60-142 MB)
#   ./scripts/setup_voice.sh --kokoro      # Also download optional Kokoro-82M int8 ONNX TTS (~88 MB)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -z "${PYTHON:-}" ]; then
  if [ -x "$ROOT/.venv/bin/python" ]; then
    PYTHON="$ROOT/.venv/bin/python"
  else
    PYTHON="python3"
  fi
fi
MODELS_DIR="$ROOT/models"
VOSK_MODEL="vosk-model-small-en-us-0.15"
VOSK_DIR="$MODELS_DIR/$VOSK_MODEL"
PIPER_DIR="$MODELS_DIR/piper"
PIPER_VOICE="en_US-lessac-medium"
INSTALL_PIPER=1
INSTALL_SILERO=0
INSTALL_WHISPER=0
INSTALL_KOKORO=0

for arg in "$@"; do
  case "$arg" in
    --stt-only) INSTALL_PIPER=0 ;;
    --silero-vad) INSTALL_SILERO=1 ;;
    --whisper-cpp) INSTALL_WHISPER=1 ;;
    --kokoro) INSTALL_KOKORO=1 ;;
    -h|--help)
      sed -n '2,8p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 2
      ;;
  esac
done

echo "Prepped local voice setup"
echo "Repository: $ROOT"
echo "Python:     $($PYTHON --version 2>&1)"

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "WARNING: ffmpeg was not found. Browser recordings need it to decode audio." >&2
  echo "         On Arch/Omarchy: sudo pacman -S ffmpeg" >&2
fi

if [ "$INSTALL_PIPER" -eq 1 ]; then
  echo "Installing Python voice extras (Vosk and optional Piper)..."
  "$PYTHON" -m pip install -e "$ROOT[voice,voice-piper,voice-cloud]"
else
  echo "Installing Python speech-to-text extra (Vosk)..."
  "$PYTHON" -m pip install -e "$ROOT[voice,voice-cloud]"
fi

mkdir -p "$MODELS_DIR"

if [ -d "$VOSK_DIR/am" ] && [ -d "$VOSK_DIR/conf" ] && [ -d "$VOSK_DIR/graph" ]; then
  echo "Vosk English model already present: $VOSK_DIR"
else
  echo "Downloading Vosk small English model (~40 MB compressed, ~68 MB on disk)..."
  tmp_dir="$(mktemp -d)"
  trap 'rm -rf "$tmp_dir"' EXIT
  curl -fL --retry 3 -o "$tmp_dir/model.zip" \
    "https://alphacephei.com/vosk/models/$VOSK_MODEL.zip"
  PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON" -m prepped.voice.model_archive "$tmp_dir/model.zip" "$MODELS_DIR"
  rm -rf "$tmp_dir"
  trap - EXIT
fi

if [ "$INSTALL_PIPER" -eq 1 ]; then
  if [ -f "$PIPER_DIR/$PIPER_VOICE.onnx" ]; then
    echo "Piper voice already present: $PIPER_DIR/$PIPER_VOICE.onnx"
  else
    echo "Downloading Piper voice $PIPER_VOICE (~61 MB)..."
    mkdir -p "$PIPER_DIR"
    if "$PYTHON" -m piper.download_voices --data-dir "$PIPER_DIR" "$PIPER_VOICE"; then
      echo "Piper voice installed."
    else
      echo "WARNING: Piper voice download failed. Spoken prompts will use espeak-ng if installed." >&2
    fi
  fi
else
  echo "Skipping Piper. Spoken prompts use espeak-ng when it is installed."
fi

if ! command -v espeak-ng >/dev/null 2>&1 && [ ! -f "$PIPER_DIR/$PIPER_VOICE.onnx" ]; then
  echo "WARNING: no local TTS is available. Install espeak-ng or rerun without --stt-only." >&2
  echo "         On Arch/Omarchy: sudo pacman -S espeak-ng" >&2
fi


if [ "$INSTALL_SILERO" -eq 1 ]; then
  if [ -f "$MODELS_DIR/silero_vad.onnx" ]; then
    echo "Silero VAD ONNX already present: $MODELS_DIR/silero_vad.onnx"
  else
    echo "Downloading Silero VAD ONNX (~2.3 MB)..."
    curl -fL --retry 3 -o "$MODELS_DIR/silero_vad.onnx"       "https://raw.githubusercontent.com/snakers4/silero-vad/master/src/silero_vad/data/silero_vad.onnx" ||       echo "WARNING: Silero VAD download failed; Prepped will use adaptive PCM VAD." >&2
  fi
fi

if [ "$INSTALL_WHISPER" -eq 1 ]; then
  WHISPER_FILE="$MODELS_DIR/ggml-base.en-q4_0.bin"
  if [ -f "$WHISPER_FILE" ]; then
    echo "Quantized Whisper model already present: $WHISPER_FILE"
  else
    echo "Downloading whisper.cpp quantized base.en (q4_0)..."
    curl -fL --retry 3 -o "$WHISPER_FILE"       "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en-q4_0.bin" ||       echo "WARNING: Whisper model download failed; Vosk remains active." >&2
  fi
fi

if [ "$INSTALL_KOKORO" -eq 1 ]; then
  mkdir -p "$MODELS_DIR/kokoro"
  echo "Downloading optional Kokoro-82M int8 ONNX TTS..."
  curl -fL --retry 3 -o "$MODELS_DIR/kokoro/kokoro-v1.0.int8.onnx"     "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx" ||     echo "WARNING: Kokoro ONNX download failed; Piper remains default." >&2
  curl -fL --retry 3 -o "$MODELS_DIR/kokoro/voices-v1.0.bin"     "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin" || true
fi

echo
echo "Voice setup finished. Start Prepped with:"
echo "  $PYTHON -m uvicorn prepped.main:app --reload"
echo "Then open http://127.0.0.1:8000 and use /api/voice/status to check local engines."
