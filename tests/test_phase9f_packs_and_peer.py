"""Unit and FastAPI integration tests for Phase 9F Community Packs & Peer-Mock Facilitator."""
from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase9f.sqlite3")
    return TestClient(app)


def test_community_pack_strict_validation_rejects_scripts_and_exports_cleanly(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        # 1. Reject executable script payload
        bad = client.post(
            "/api/realworld/packs/import",
            json={
                "pack": {
                    "format": "prepped-community-pack",
                    "format_version": 1,
                    "id": "xss-pack",
                    "title": "<script>alert(1)</script>",
                    "studio": {"questions": [{"id": "q1", "topic": "T", "prompt": "Hello?"}]},
                }
            },
        )
        assert bad.status_code == 400
        assert "disallowed" in bad.json()["detail"].lower()

        # 2. Reject unknown root field
        bad_field = client.post(
            "/api/realworld/packs/import",
            json={
                "pack": {
                    "format": "prepped-community-pack",
                    "format_version": 1,
                    "id": "bad-field",
                    "title": "Valid Title",
                    "exec_hook": "rm -rf /",
                    "studio": {"questions": [{"id": "q1", "topic": "T", "prompt": "Hello?"}]},
                }
            },
        )
        assert bad_field.status_code == 400

        # 3. Install built-in pack, verify Memory cards queued, and export .prepped-pack.json
        inst = client.post("/api/realworld/packs/install-builtin/cybersecurity-intern-pack")
        assert inst.status_code == 201
        assert inst.json()["memory_cards_queued"] >= 2

        exp = client.get("/api/realworld/packs/cybersecurity-intern-pack/export")
        assert exp.status_code == 200
        assert "cybersecurity-intern-pack.prepped-pack.json" in exp.headers.get("content-disposition", "")
        assert exp.json()["format"] == "prepped-community-pack"


def test_peer_mock_facilitator_saves_to_history_and_queues_memory_cards(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        resp = client.post(
            "/api/realworld/peer-mocks",
            json={
                "title": "Hostel Placement Mock",
                "candidate_name": "Alok",
                "interviewer_name": "Aditya",
                "pack_title": "Core Placement Round",
                "turns": [
                    {
                        "prompt": "Explain your project architecture.",
                        "topic": "Project",
                        "tags": ["owned_it", "vague_claim"],
                        "notes": "Strong start, tighten metrics.",
                        "duration_seconds": 75,
                    },
                    {
                        "prompt": "Explain a trade-off you made.",
                        "topic": "Trade-Off",
                        "tags": ["good_tradeoff", "rambling"],
                        "notes": "Went over 90s.",
                        "duration_seconds": 105,
                    },
                ],
                "auto_queue_memory": True,
            },
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["memory_cards_queued"] == 2
        assert body["peer_mock"]["summary"]["turn_count"] == 2

        # Verify debrief appears in global History (/api/progress/overview -> recent_activity)
        overview = client.get("/api/progress/overview").json()
        assert any(
            item.get("subtype") == "peer_mock" and "Hostel Placement Mock" in item.get("title", "")
            for item in overview.get("recent_activity", [])
        )
