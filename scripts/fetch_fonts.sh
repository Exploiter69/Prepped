#!/usr/bin/env bash
# Download official SIL OFL Latin-subset variable fonts locally for Prepped Atelier.
# Zero runtime CDN requests: once downloaded into static/assets/fonts/, Prepped runs 100% offline.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd)"
FONT_DIR="$ROOT/static/assets/fonts"
mkdir -p "$FONT_DIR"

fetch_font() {
  local dest="$1"
  local url="$2"
  local label="$3"
  if [[ -s "$dest" ]]; then
    echo "Already present: $label ($dest)"
    return 0
  fi
  echo "Downloading $label..."
  curl -fsSL "$url" -o "$dest.tmp"
  mv "$dest.tmp" "$dest"
  echo "Saved: $dest"
}

fetch_font   "$FONT_DIR/InterVariable.woff2"   "https://cdn.jsdelivr.net/npm/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2"   "Inter Variable (SIL OFL)"

fetch_font   "$FONT_DIR/CrimsonPro-Variable.woff2"   "https://cdn.jsdelivr.net/npm/@fontsource-variable/crimson-pro/files/crimson-pro-latin-wght-normal.woff2"   "Crimson Pro Variable (SIL OFL)"

fetch_font   "$FONT_DIR/JetBrainsMono-Variable.woff2"   "https://cdn.jsdelivr.net/npm/@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-wght-normal.woff2"   "JetBrains Mono Variable (SIL OFL)"

echo "Done. Self-hosted fonts ready in $FONT_DIR (total size):"
du -sh "$FONT_DIR"
