#!/usr/bin/env bash
# Build the PyInstaller sidecar binary and place it in desktop/src-tauri/binaries/
# named with the active Rust target triple required by Tauri v2 externalBin.
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
PYTHON="${PYTHON:-$ROOT/.venv/bin/python}"
if [[ ! -x "$PYTHON" ]]; then
  PYTHON="python3"
fi

TARGET_TRIPLE="${TAURI_TARGET_TRIPLE:-}"
if [[ -z "$TARGET_TRIPLE" ]]; then
  if command -v rustc >/dev/null 2>&1; then
    TARGET_TRIPLE="$(rustc -vV | awk '/^host:/ {print $2}')"
  else
    ARCH="$(uname -m)"
    case "$(uname -s)" in
      Linux*)  TARGET_TRIPLE="${ARCH}-unknown-linux-gnu" ;;
      Darwin*) TARGET_TRIPLE="${ARCH}-apple-darwin" ;;
      MINGW*|MSYS*|CYGWIN*) TARGET_TRIPLE="x86_64-pc-windows-msvc" ;;
      *) echo "Unsupported OS for auto target triple; set TAURI_TARGET_TRIPLE." >&2; exit 1 ;;
    esac
  fi
fi

cd "$ROOT"
"$PYTHON" -m PyInstaller --clean --noconfirm packaging/pyinstaller/prepped-sidecar.spec

OUT_DIR="$ROOT/desktop/src-tauri/binaries"
mkdir -p "$OUT_DIR"

EXT=""
if [[ "$TARGET_TRIPLE" == *windows* ]]; then
  EXT=".exe"
fi

cp -f "$ROOT/dist/prepped-sidecar${EXT}" "$OUT_DIR/prepped-sidecar-${TARGET_TRIPLE}${EXT}"
chmod +x "$OUT_DIR/prepped-sidecar-${TARGET_TRIPLE}${EXT}" || true
echo "Built Tauri sidecar: $OUT_DIR/prepped-sidecar-${TARGET_TRIPLE}${EXT}"
