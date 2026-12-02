"""Unit and FastAPI integration tests for Phase 10D:
- 6 Regional Indian L1-Transfer Hint Packs (Hindi, Tamil, Telugu, Bengali, Marathi, Kannada)
- Post-Offer "First 90 Days" Workplace Scenarios (Manager 1:1, Perf Review, Promotion Demo)
- Non-CS Pan-Campus Built-In Packs (Core ECE/EEE/Mech, MBA/CAT GD-PI, Tech Support)
"""
from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase10d.sqlite3")
    return TestClient(app)


def test_six_regional_l1_packs_and_preference_persistence(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        for code in ("hi", "ta", "te", "bn", "mr", "kn"):
            resp = client.get(f"/api/realworld/l1-transfer-pack?lang={code}")
            assert resp.status_code == 200
            body = resp.json()
            assert body["selected"] == code
            assert len(body["languages"]) == 6
            assert len(body["pack"]["hints"]) >= 5

        saved = client.put("/api/preferences", json={"l1_language": "ta"})
        assert saved.status_code == 200
        assert saved.json()["preferences"]["l1_language"] == "ta"


def test_post_offer_first_90_days_scenarios_and_non_cs_campus_packs(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        sc = client.get("/api/scenarios").json()
        ids = {item["id"] for item in sc["scenarios"]}
        for expected in ("manager-1on1-status", "perf-review-self-advocacy", "promotion-demo-scope"):
            assert expected in ids, expected

        packs = client.get("/api/realworld/packs").json()
        builtin_ids = {bp["id"] for bp in packs["builtins"]}
        for expected_pack in ("core-engineering-ece-mech-pack", "mba-cat-gdpi-pack", "tech-support-solutions-pack"):
            assert expected_pack in builtin_ids, expected_pack

        inst = client.post("/api/realworld/packs/install-builtin/mba-cat-gdpi-pack")
        assert inst.status_code == 201
        assert inst.json()["pack"]["is_verified"] is True
