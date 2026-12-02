"""Runtime path resolution for source checkouts, PyInstaller sidecars, and Docker containers."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def bundle_root() -> Path:
    """Return the read-only application bundle directory (PyInstaller _MEIPASS or repo root)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent.parent


def default_data_dir() -> Path:
    """Return the writable data directory for SQLite storage.

    Priority:
    1. Explicit PREPPED_DATA_DIR environment variable (used by Tauri & Docker).
    2. Platform user data folder when running as a frozen desktop binary.
    3. `<repo>/data` when running from a source checkout.
    """
    env_dir = os.environ.get("PREPPED_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
            return base / "Prepped" / "data"
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "Prepped" / "data"
        xdg = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        return xdg / "prepped" / "data"
    return Path(__file__).resolve().parent.parent / "data"


def default_db_path() -> Path:
    return default_data_dir() / "prepped.sqlite3"
