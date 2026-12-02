"""Unit and FastAPI integration tests for Phase 10F:
- Remote WebRTC Peer Room Signaling Lifecycle
- 7-Day Placement Squads & Daily Forgiving Check-Ins
- In-App Voice & AI Model Inventory API
- Zero-Knowledge Passphrase-Encrypted Sync (PBKDF2-SHA256 + EtM tamper rejection)
- Managed UPI Credit Voucher Adapter & Telegram Daily Nudge Bot Dry-Run
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase10f.sqlite3")
    return TestClient(app)


def test_webrtc_room_signaling_and_placement_squad_checkins(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        # 1. Remote WebRTC signaling room create -> guest answer -> host poll -> delete
        created = client.post(
            "/api/realworld/webrtc/rooms",
            json={"host_name": "Aditya", "deck_title": "Core Placement Round", "offer_sdp": '{"type":"offer","sdp":"v=0"}'},
        )
        assert created.status_code == 201
        code = created.json()["room"]["room_code"]
        assert len(code) == 4

        sig = client.post(
            f"/api/realworld/webrtc/rooms/{code}/signal",
            json={"role": "guest", "kind": "answer", "payload": '{"type":"answer","sdp":"v=0"}'},
        )
        assert sig.status_code == 200
        assert "answer" in sig.json()["room"]["answer_sdp"]

        polled = client.get(f"/api/realworld/webrtc/rooms/{code}")
        assert polled.status_code == 200 and "answer" in polled.json()["room"]["answer_sdp"]

        assert client.delete(f"/api/realworld/webrtc/rooms/{code}").status_code == 204

        # 2. 7-Day Placement Squad creation, idempotent daily check-in & snapshot export
        sq = client.post(
            "/api/realworld/squads",
            json={"name": "Block-B Placement Pod", "members": ["Alok", "Aditya", "Rashna"]},
        )
        assert sq.status_code == 201
        sq_id = sq.json()["squad"]["id"]

        chk1 = client.post(f"/api/realworld/squads/{sq_id}/checkin", json={"member_name": "Alok"})
        assert chk1.status_code == 200
        assert chk1.json()["squad"]["checked_in_today"] == 1
        # Repeat check-in same day stays idempotent (no double counting)
        chk2 = client.post(f"/api/realworld/squads/{sq_id}/checkin", json={"member_name": "Alok"})
        assert chk2.json()["squad"]["members"][0]["streak_days"] == 1

        snap = client.get(f"/api/realworld/squads/{sq_id}/snapshot")
        assert snap.status_code == 200
        assert snap.json()["format"] == "prepped-placement-squad"


def test_e2e_encrypted_sync_model_inventory_credits_and_telegram_bot(tmp_path: Path) -> None:
    db_file = tmp_path / "phase10f.sqlite3"
    with TestClient(create_app(db_path=db_file)) as client:
        # 1. Model Inventory API
        inv = client.get("/api/realworld/models/inventory")
        assert inv.status_code == 200
        assert len(inv.json()["entries"]) >= 6

        # 2. Passphrase-Encrypted Sync round-trip + wrong passphrase rejection
        enc = client.post("/api/realworld/sync/encrypt", json={"passphrase": "hostel-sync-secret-26"})
        assert enc.status_code == 200
        env = enc.json()["envelope"]
        assert env["format"] == "prepped-e2e-sync"

        dec_ok = client.post(
            "/api/realworld/sync/decrypt",
            json={"passphrase": "hostel-sync-secret-26", "envelope": env},
        )
        assert dec_ok.status_code == 200 and dec_ok.json()["verified"] is True

        dec_bad = client.post(
            "/api/realworld/sync/decrypt",
            json={"passphrase": "wrong-passphrase-99", "envelope": env},
        )
        assert dec_bad.status_code == 400

        # 3. Managed UPI Credit Adapter (pilot voucher + duplicate guard)
        red = client.post("/api/realworld/credits/redeem", json={"voucher_code": "PREP-PILOT-50"})
        assert red.status_code == 201
        assert red.json()["credit_balance"] == 50
        dup = client.post("/api/realworld/credits/redeem", json={"voucher_code": "PREP-PILOT-50"})
        assert dup.status_code == 409

    # 4. Telegram Daily Micro-Nudge Bot dry-run builder
    bot_path = Path(__file__).resolve().parent.parent / "scripts" / "telegram_nudge_bot.py"
    spec = importlib.util.spec_from_file_location("telegram_nudge_bot", bot_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    msg = mod.build_daily_nudge_message(db_file)
    assert "Prepped" in msg["text"]
