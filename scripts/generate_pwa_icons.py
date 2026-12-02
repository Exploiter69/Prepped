#!/usr/bin/env python3
"""Generate opaque square and maskable PNG PWA icons matching static/assets/prepped-icon.svg.

Uses only the Python standard library (struct + zlib) so zero Pillow/Cairo
dependencies are needed on student laptops.
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "static" / "assets"

BG_RGB = (0x0E, 0x2F, 0x2B)       # #0E2F2B Deep Forest
RING_RGB = (0x5E, 0xE0, 0xC0)     # #5EE0C0 Mint Teal
CORE_RGB = (0xF5, 0xB9, 0x42)     # #F5B942 Warm Amber


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def render_prepped_icon_png(size: int, *, maskable: bool = False) -> bytes:
    """Render an opaque RGB PNG icon (maskable variant keeps safe-zone padding)."""
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0
    scale = 0.78 if maskable else 1.0
    ring_r = size * (56.0 / 192.0) * scale
    ring_half_w = size * (5.0 / 192.0) * scale
    core_r = size * (22.0 / 192.0) * scale

    rows = bytearray()
    for y in range(size):
        rows.append(0)
        dy = y - cy
        for x in range(size):
            dx = x - cx
            dist = math.hypot(dx, dy)
            if dist <= core_r:
                r, g, b = CORE_RGB
            elif abs(dist - ring_r) <= ring_half_w:
                r, g, b = RING_RGB
            else:
                r, g, b = BG_RGB
            rows.extend((r, g, b))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    compressed = zlib.compress(bytes(rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


def generate_all(output_dir: Path = ASSETS_DIR) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    targets = [
        ("prepped-icon-192.png", 192, False),
        ("prepped-icon-512.png", 512, False),
        ("prepped-icon-maskable-512.png", 512, True),
    ]
    created: list[Path] = []
    for filename, size, maskable in targets:
        out_path = output_dir / filename
        out_path.write_bytes(render_prepped_icon_png(size, maskable=maskable))
        created.append(out_path)
    return created


if __name__ == "__main__":
    for p in generate_all():
        print(f"Generated {p.relative_to(ROOT)} ({p.stat().st_size} bytes)")
