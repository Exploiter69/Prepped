#!/usr/bin/env python3
"""Prepped Daily 9 PM Micro-Nudge Telegram Bot (Zero External Dependencies).

Reads due FSRS-6 Memory cards and any active Countdown Sprint directly from your
local Prepped SQLite database and sends a crisp evening reminder via Telegram Bot API.

Usage:
    # Preview the daily nudge locally without sending (zero token required):
    python3 scripts/telegram_nudge_bot.py --dry-run

    # Send live nudge using your own bot token & chat ID:
    TELEGRAM_BOT_TOKEN="123456:ABC..." TELEGRAM_CHAT_ID="987654321" \
        python3 scripts/telegram_nudge_bot.py
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "prepped.sqlite3"


def build_daily_nudge_message(db_path: Path) -> dict[str, Any]:
    """Read due FSRS-6 cards & active countdown sprint from local SQLite and craft a concise nudge."""
    due_cards: list[dict[str, str]] = []
    active_sprint: dict[str, Any] | None = None

    if Path(db_path).is_file():
        conn = sqlite3.connect(Path(db_path))
        conn.row_factory = sqlite3.Row
        try:
            today_iso = date.today().isoformat()
            rows = conn.execute(
                """
                SELECT front, back FROM learning_memory
                WHERE status = 'active' AND dismissed_at IS NULL AND substr(due_at, 1, 10) <= ?
                ORDER BY due_at ASC LIMIT 3
                """,
                (today_iso,),
            ).fetchall()
            due_cards = [{"front": str(r["front"]), "back": str(r["back"])} for r in rows]

            try:
                sp = conn.execute(
                    "SELECT company, role, interview_date FROM interview_sprints WHERE status = 'active' ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
                if sp:
                    days_left = max(0, (date.fromisoformat(sp["interview_date"]) - date.today()).days)
                    active_sprint = {
                        "company": str(sp["company"]),
                        "role": str(sp["role"]),
                        "interview_date": str(sp["interview_date"]),
                        "days_left": days_left,
                    }
            except sqlite3.OperationalError:
                pass
        finally:
            conn.close()

    lines = ["Prepped · 5-Min Evening Speaking Rep"]
    if active_sprint:
        lines.append(
            f"Countdown Sprint: {active_sprint['company']} ({active_sprint['role']}) — "
            f"{active_sprint['days_left']} day(s) left ({active_sprint['interview_date']})."
        )
    if due_cards:
        lines.append(f"Due FSRS-6 Memory Cards ({len(due_cards)} ready):")
        for idx, card in enumerate(due_cards, start=1):
            lines.append(f"  {idx}. Say aloud: {card['front'][:110]}")
    else:
        lines.append("Quick 60s Drill: Explain one trade-off from your flagship project aloud with zero filler words.")
    lines.append("Open Prepped locally -> http://127.0.0.1:8000")

    return {
        "text": "\n".join(lines),
        "due_card_count": len(due_cards),
        "active_sprint": active_sprint,
    }


def send_telegram_message(token: str, chat_id: str, text: str) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send a daily Prepped practice nudge via Telegram.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Path to local Prepped SQLite database.")
    parser.add_argument("--dry-run", action="store_true", help="Print the message locally without calling Telegram API.")
    args = parser.parse_args(argv)

    nudge = build_daily_nudge_message(args.db)
    if args.dry_run:
        print(nudge["text"])
        return 0

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (or pass --dry-run).", file=sys.stderr)
        return 1

    res = send_telegram_message(token, chat_id, nudge["text"])
    print("Sent nudge:", bool(res.get("ok")))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
