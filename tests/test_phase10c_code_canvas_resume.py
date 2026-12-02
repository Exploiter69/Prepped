"""Unit and FastAPI integration tests for Phase 10C:
- Deep AST & Git-Log Repo Ingestion
- DSA Live Code Complexity & Edge-Case Probe
- Interactive System Design Canvas Probe
- Resume Bullet Diff Exporter (Markdown & LaTeX)
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app


def _client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "phase10c.sqlite3")
    return TestClient(app)


def test_repo_ingestion_extracts_python_ast_symbols_and_git_commits(tmp_path: Path) -> None:
    repo = tmp_path / "ast-git-demo"
    repo.mkdir()
    (repo / "README.md").write_text("# Booking API\n\nA local FastAPI booking service.\n", encoding="utf-8")
    (repo / "app.py").write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n\n"
        "@app.post('/bookings')\n"
        "def create_booking(room_id: str):\n"
        "    return {'room': room_id}\n",
        encoding="utf-8",
    )
    # Initialize a tiny real git repo with 1 commit to verify git log extraction
    subprocess.run(["git", "init", str(repo)], check=False, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "alok@example.com"], check=False, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Alok"], check=False, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=False, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "feat: add booking endpoint"], check=False, capture_output=True)

    with _client(tmp_path) as client:
        resp = client.post("/api/realworld/ingest-repo-path", json={"path": str(repo)})
        assert resp.status_code == 200
        body = resp.json()
        assert any(s["name"] == "create_booking" and s["kind"] == "route" for s in body["ast_symbols"])
        assert any("create_booking" in q["prompt"] for q in body["adversarial_questions"])
        if body["git_summary"]["available"]:
            assert body["git_summary"]["commit_count"] >= 1
            assert any(q["id"] == "repo_git_ownership" for q in body["adversarial_questions"])


def test_dsa_code_probe_and_system_design_canvas_probe(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        dsa = client.post(
            "/api/realworld/dsa-code-probe",
            json={
                "language": "python",
                "code": (
                    "def two_sum(nums, target):\n"
                    "    for i in range(len(nums)):\n"
                    "        for j in range(i + 1, len(nums)):\n"
                    "            if nums[i] + nums[j] == target:\n"
                    "                return [i, j]\n"
                ),
            },
        )
        assert dsa.status_code == 200
        ddata = dsa.json()
        assert any(p["id"] == "dsa_nested_loop" for p in ddata["probes"])
        assert any(p["id"] == "dsa_edge_cases" for p in ddata["probes"])

        sd = client.post(
            "/api/realworld/sd-canvas-probe",
            json={"nodes": ["client", "app_server", "redis_cache", "primary_db"]},
        )
        assert sd.status_code == 200
        sdata = sd.json()
        assert sdata["node_count"] == 4
        assert any(p["id"] == "sd_db_spof" for p in sdata["probes"])
        assert any(p["id"] == "sd_cache_invalidation" for p in sdata["probes"])


def test_resume_bullet_diff_exporter_markdown_and_latex_escaping(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        resp = client.post(
            "/api/realworld/resume-bullets/export",
            json={
                "title": "Alok Resume Upgrades",
                "items": [
                    {
                        "original": "Worked on backend APIs.",
                        "improved": "Designed 6 FastAPI_endpoints cutting latency by 40% & verified 50 tests.",
                    }
                ],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 1
        assert "**Before:** Worked on backend APIs." in data["markdown"]
        assert r"40\%" in data["latex"]
        assert r"\&" in data["latex"]
        assert r"FastAPI\_endpoints" in data["latex"]
