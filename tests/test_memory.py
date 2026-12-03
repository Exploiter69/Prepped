from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from prepped.main import create_app
from prepped.memory import MAX_INTERVAL_DAYS, _next_interval


def client_for(tmp_path: Path) -> TestClient:
    return TestClient(create_app(db_path=tmp_path / "prepped.sqlite3"))


def create_card(client: TestClient, **overrides):
    payload = {
        "item_type": "phrase",
        "front": "in the long run",
        "back": "Over a long period of time.",
        "source_type": "lesson",
        "source_id": "vocabulary-in-context",
        "source_title": "Vocabulary in context",
        "source_excerpt": "Use the phrase in a sentence.",
    }
    payload.update(overrides)
    return client.post("/api/memory/items", json=payload)


def test_memory_create_list_source_and_due_now(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        created = create_card(client)
        assert created.status_code == 201
        item = created.json()["item"]
        assert item["front"] == "in the long run"
        assert item["source_id"] == "vocabulary-in-context"
        assert item["status"] == "active"
        assert item["interval_days"] == 0
        assert client.get("/api/memory/items").json()["count"] == 1
        queue = client.get("/api/memory/review/queue").json()
        assert queue["count"] == 1
        assert queue["items"][0]["id"] == item["id"]


def test_memory_duplicate_detection_is_normalised_and_type_scoped(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        assert create_card(client).status_code == 201
        duplicate = create_card(client, front="  IN   THE LONG RUN ")
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["existing_id"]
        different_type = create_card(client, item_type="word", front="in the long run")
        assert different_type.status_code == 201


def test_memory_validation_and_update_preserve_source_and_schedule(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        created = create_card(client).json()["item"]
        assert create_card(client, front="  ").status_code == 422
        updated = client.put(f"/api/memory/items/{created['id']}", json={
            "front": "over time", "back": "As time passes."
        })
        assert updated.status_code == 200
        item = updated.json()["item"]
        assert item["front"] == "over time"
        assert item["source_id"] == "vocabulary-in-context"
        assert item["interval_days"] == 0
        other = create_card(client, front="another phrase").json()["item"]
        duplicate_update = client.put(f"/api/memory/items/{other['id']}", json={"front": "over time"})
        assert duplicate_update.status_code == 409
        assert duplicate_update.json()["detail"]["existing_id"] == created["id"]
        assert client.put(f"/api/memory/items/{created['id']}", json={}).status_code == 422
        assert client.put(f"/api/memory/items/{created['id']}", json={"front": None}).status_code == 422


def test_memory_review_scheduler_ratings_are_transparent_and_persist(tmp_path: Path) -> None:
    db = tmp_path / "prepped.sqlite3"
    with TestClient(create_app(db_path=db)) as client:
        item = create_card(client).json()["item"]
        first = client.post(f"/api/memory/items/{item['id']}/review", json={"rating": "good"})
        assert first.status_code == 200
        first_interval = first.json()["item"]["interval_days"]
        assert first_interval >= 1
        assert first.json()["item"]["fsrs_stability"] > 0
        assert first.json()["review"]["rating"] == "good"
        assert client.get("/api/memory/review/queue").json()["count"] == 0

        second = client.post(f"/api/memory/items/{item['id']}/review", json={"rating": "easy"})
        assert second.status_code == 200
        assert second.json()["item"]["interval_days"] > first_interval
        assert second.json()["item"]["repetitions"] == 2

        third = client.post(f"/api/memory/items/{item['id']}/review", json={"rating": "again"})
        assert third.status_code == 200
        assert third.json()["item"]["interval_days"] == 1
        assert third.json()["item"]["repetitions"] == 0
        assert third.json()["item"]["lapses"] == 1
        assert third.json()["history"][0]["rating"] == "again"
        history = client.get(f"/api/memory/items/{item['id']}/reviews")
        assert history.status_code == 200
        assert history.json()["count"] == 3
        assert history.json()["reviews"][0]["rating"] == "again"

        stats = client.get("/api/memory/stats").json()
        assert stats["total"] == 1
        assert stats["reviews_completed"] == 3

    with TestClient(create_app(db_path=db)) as restarted:
        saved = restarted.get(f"/api/memory/items/{item['id']}").json()["item"]
        assert saved["last_rating"] == "again"
        assert saved["lapses"] == 1


def test_memory_suspend_resume_and_delete_review_history_cascade(tmp_path: Path) -> None:
    db = tmp_path / "prepped.sqlite3"
    with TestClient(create_app(db_path=db)) as client:
        item = create_card(client).json()["item"]
        assert client.post(f"/api/memory/items/{item['id']}/review", json={"rating": "good"}).status_code == 200
        suspended = client.patch(f"/api/memory/items/{item['id']}/status?status=suspended")
        assert suspended.status_code == 200
        assert suspended.json()["item"]["status"] == "suspended"
        assert client.get("/api/memory/review/queue").json()["count"] == 0
        blocked = client.post(f"/api/memory/items/{item['id']}/review", json={"rating": "good"})
        assert blocked.status_code == 409
        assert client.patch(f"/api/memory/items/{item['id']}/status?status=active").json()["item"]["status"] == "active"
        dismissed = client.post(f"/api/memory/items/{item['id']}/dismiss")
        assert dismissed.status_code == 200
        assert dismissed.json()["item"]["dismissed_at"]
        dismissed_stats = client.get("/api/memory/stats").json()
        assert dismissed_stats["dismissed"] == 1
        assert dismissed_stats["active"] == 0
        assert client.get("/api/memory/review/queue").json()["count"] == 0
        blocked_dismissed = client.post(f"/api/memory/items/{item['id']}/review", json={"rating": "good"})
        assert blocked_dismissed.status_code == 409
        restored = client.post(f"/api/memory/items/{item['id']}/restore")
        assert restored.status_code == 200
        assert restored.json()["item"]["dismissed_at"] is None
        assert client.get("/api/memory/review/queue").json()["count"] == 0
        due_item = create_card(client, front="another useful phrase").json()["item"]
        assert client.get("/api/memory/review/queue").json()["count"] == 1
        assert client.post(f"/api/memory/items/{due_item['id']}/dismiss").status_code == 200
        assert client.get("/api/memory/review/queue").json()["count"] == 0
        assert client.post(f"/api/memory/items/{due_item['id']}/restore").status_code == 200
        assert client.get("/api/memory/review/queue").json()["count"] == 1
        assert client.delete(f"/api/memory/items/{due_item['id']}").status_code == 204
        assert client.delete(f"/api/memory/items/{item['id']}").status_code == 204
        assert client.get(f"/api/memory/items/{item['id']}").status_code == 404

    connection = sqlite3.connect(db)
    assert connection.execute("SELECT COUNT(*) FROM learning_memory_reviews").fetchone()[0] == 0
    connection.close()


def test_memory_rejects_invalid_rating_and_unknown_item(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        assert client.post("/api/memory/items/missing/review", json={"rating": "perfect"}).status_code == 422
        assert client.post("/api/memory/items/missing/review", json={"rating": "good"}).status_code == 404
        assert client.patch("/api/memory/items/missing/status?status=active").status_code == 404


def test_memory_migration_preserves_existing_practice_and_learning_data(tmp_path: Path) -> None:
    db = tmp_path / "legacy.sqlite3"
    with TestClient(create_app(db_path=db)) as client:
        started = client.post("/api/learning/attempts", json={"lesson_id": "sentence-building"}).json()
        client.put("/api/profile", json={
            "primary_goal": "english_fluency", "confidence_level": "beginner"
        })
        item = create_card(client).json()["item"]
    with TestClient(create_app(db_path=db)) as client:
        assert client.get(f"/api/learning/attempts/{started['id']}").status_code == 200
        assert client.get("/api/profile").json()["profile"]["primary_goal"] == "english_fluency"
        assert client.get(f"/api/memory/items/{item['id']}").status_code == 200


def test_review_scheduler_caps_long_intervals() -> None:
    assert _next_interval(12, 3000, "good") == (13, MAX_INTERVAL_DAYS)
    assert _next_interval(12, 3000, "easy") == (13, MAX_INTERVAL_DAYS)


def test_memory_additive_migration_preserves_pre_dismissal_cards(tmp_path: Path) -> None:
    db = tmp_path / "pre-dismissal.sqlite3"
    connection = sqlite3.connect(db)
    connection.execute("""CREATE TABLE learning_memory (
        id TEXT PRIMARY KEY,
        item_type TEXT NOT NULL,
        front TEXT NOT NULL,
        back TEXT NOT NULL,
        normalised_front TEXT NOT NULL,
        source_type TEXT NOT NULL,
        source_id TEXT,
        source_title TEXT,
        source_excerpt TEXT,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        due_at TEXT NOT NULL,
        interval_days INTEGER NOT NULL,
        repetitions INTEGER NOT NULL,
        lapses INTEGER NOT NULL,
        last_reviewed_at TEXT,
        last_rating TEXT
    )""")
    connection.execute("""INSERT INTO learning_memory
        (id, item_type, front, back, normalised_front, source_type, status,
         created_at, updated_at, due_at, interval_days, repetitions, lapses)
        VALUES ('legacy-card', 'word', 'clarify', 'Make something easier to understand.',
                'clarify', 'manual', 'active', '2026-01-01T00:00:00+00:00',
                '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', 0, 0, 0)""")
    connection.commit()
    connection.close()

    with TestClient(create_app(db_path=db)) as client:
        migrated = client.get("/api/memory/items/legacy-card")
        assert migrated.status_code == 200
        assert migrated.json()["item"]["dismissed_at"] is None
        assert migrated.json()["item"]["front"] == "clarify"
def test_wave1_starter_decks_catalog_depth_uniqueness_and_install(tmp_path: Path) -> None:
    from prepped.memory import STARTER_DECKS, _normalise

    assert len(STARTER_DECKS) == 14
    total_cards = sum(len(deck["cards"]) for deck in STARTER_DECKS)
    assert total_cards >= 270
    seen_keys: set[tuple[str, str]] = set()
    for deck in STARTER_DECKS:
        assert deck["category"]
        for item_type, front, back in deck["cards"]:
            assert item_type in {"word", "phrase", "correction", "concept", "example"}
            assert 1 <= len(front.strip()) <= 240
            assert 1 <= len(back.strip()) <= 2000
            key = (item_type, _normalise(front))
            assert key not in seen_keys, f"Duplicate card front across decks: {key}"
            seen_keys.add(key)

    with client_for(tmp_path) as client:
        listing = client.get("/api/memory/starter-decks")
        assert listing.status_code == 200
        body = listing.json()
        assert body["total_decks"] == 14
        assert body["total_cards"] == total_cards
        assert "Core CS Viva" in body["categories"]
        assert "DSA & System Design" in body["categories"]
        assert "Placement & HR" in body["categories"]
        assert "Exam & Screening" in body["categories"]

        os_install = client.post("/api/memory/starter-decks/os-concurrency-viva/install")
        assert os_install.status_code == 201
        assert os_install.json()["added"] == 25
        assert os_install.json()["skipped_duplicates"] == 0

        hr_install = client.post("/api/memory/starter-decks/top-30-hr-stress/install")
        assert hr_install.status_code == 201
        assert hr_install.json()["added"] == 30

        # Idempotent re-install and installed_count reporting
        reinstall = client.post("/api/memory/starter-decks/os-concurrency-viva/install")
        assert reinstall.json()["added"] == 0
        assert reinstall.json()["skipped_duplicates"] == 25

        refreshed = client.get("/api/memory/starter-decks").json()["decks"]
        os_deck = next(d for d in refreshed if d["id"] == "os-concurrency-viva")
        assert os_deck["installed_count"] == 25
