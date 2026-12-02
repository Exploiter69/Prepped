"""Integration tests for Phase 10A: Portability v7, DPDP Ledger & Receipts,
Signed Community Packs, and Opt-In Local Funnel Metrics."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase10a.sqlite3")
    return TestClient(app)


def test_portability_v7_round_trips_phase9_and_10a_tables_and_upgrades_v6(tmp_path: Path) -> None:
    target_date = (date.today() + timedelta(days=5)).isoformat()
    with _client(tmp_path) as source:
        source.post(
            "/api/realworld/sprints",
            json={"company": "Atlassian", "role": "SDE Intern", "interview_date": target_date},
        )
        source.post("/api/realworld/packs/install-builtin/cybersecurity-intern-pack")
        source.post("/api/realworld/dpdp/consent", json={"scope": "local_funnel_telemetry", "granted": True})
        source.post("/api/realworld/telemetry/event", json={"event_name": "session_completed", "surface": "speak"})

        exported = source.get("/api/data/export").json()
        assert exported["database_schema_version"] == 7
        assert len(exported["tables"]["interview_sprints"]) == 1
        assert len(exported["tables"]["community_packs"]) == 1
        assert len(exported["tables"]["dpdp_consent_ledger"]) == 1
        assert len(exported["tables"]["local_funnel_events"]) == 1

    with TestClient(create_app(db_path=tmp_path / "target_v7.sqlite3")) as target:
        res = target.post("/api/data/restore", json={**exported, "confirm_replace": True})
        assert res.status_code == 200, res.text
        st = target.get("/api/data/status").json()
        assert st["database_schema_version"] == 7
        assert st["counts"]["interview_sprints"] == 1
        assert st["counts"]["community_packs"] == 1
        assert st["counts"]["dpdp_consent_ledger"] == 1
        assert st["counts"]["local_funnel_events"] == 1

        v6_payload = {
            **exported,
            "database_schema_version": 6,
            "tables": {
                k: v
                for k, v in exported["tables"].items()
                if k not in {
                    "interview_sprints", "interview_autopsies", "community_packs",
                    "peer_mock_sessions", "dpdp_consent_ledger", "local_funnel_events",
                }
            },
            "confirm_replace": True,
        }
        res_v6 = target.post("/api/data/restore", json=v6_payload)
        assert res_v6.status_code == 200, res_v6.text
        assert target.get("/api/data/status").json()["database_schema_version"] == 7


def test_dpdp_ledger_receipt_and_opt_in_telemetry_guard(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        blocked = client.post("/api/realworld/telemetry/event", json={"event_name": "session_started"})
        assert blocked.status_code == 200
        assert blocked.json()["recorded"] is False

        consent = client.post(
            "/api/realworld/dpdp/consent",
            json={"scope": "local_funnel_telemetry", "granted": True, "note": "Campus pilot opt-in"},
        )
        assert consent.status_code == 201

        rec = client.post("/api/realworld/telemetry/event", json={"event_name": "session_started", "surface": "speak"})
        assert rec.status_code == 200 and rec.json()["recorded"] is True

        summary = client.get("/api/realworld/telemetry/summary").json()
        assert summary["enabled"] is True and summary["total_events"] == 1

        receipt_resp = client.get("/api/realworld/dpdp/receipt")
        assert receipt_resp.status_code == 200
        receipt = receipt_resp.json()
        assert receipt["receipt_type"] == "prepped-dpdp-compliance-receipt"
        assert receipt["biometric_audio_stored"] is False
        assert len(receipt["sha256_fingerprint"]) == 64


def test_signed_community_pack_round_trip_and_tamper_rejection(tmp_path: Path) -> None:
    raw_pack = {
        "format": "prepped-community-pack",
        "format_version": 1,
        "id": "vgu-tpo-2026",
        "title": "VGU Placement Cell Official Pack",
        "author": "VGU TPO",
        "version": "1.0.0",
        "description": "Signed placement pack for final-year students.",
        "tags": ["vgu", "placement"],
        "studio": {
            "role": "Campus Technical Panel",
            "questions": [
                {"id": "q1", "topic": "Projects", "prompt": "Defend your capstone architecture and failure handling."}
            ],
        },
        "memory_cards": [],
    }
    with _client(tmp_path) as client:
        signed_resp = client.post(
            "/api/realworld/packs/sign",
            json={"pack": raw_pack, "publisher_id": "vgu-tpo", "publisher_name": "VGU TPO Cell", "passphrase": "campus-secret-2026"},
        )
        assert signed_resp.status_code == 200
        signed_pack = signed_resp.json()["pack"]

        ver_ok = client.post(
            "/api/realworld/packs/verify-signature",
            json={"pack": signed_pack, "passphrase": "campus-secret-2026"},
        ).json()
        assert ver_ok["valid"] is True

        imp = client.post(
            "/api/realworld/packs/import",
            json={"pack": signed_pack, "verify_passphrase": "campus-secret-2026"},
        )
        assert imp.status_code == 201
        assert imp.json()["verified_publisher"] == "VGU TPO Cell"

        tampered = {**signed_pack, "title": "Tampered Pack Title"}
        ver_bad = client.post(
            "/api/realworld/packs/verify-signature",
            json={"pack": tampered, "passphrase": "campus-secret-2026"},
        ).json()
        assert ver_bad["valid"] is False
