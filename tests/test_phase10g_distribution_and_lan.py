"""Verification tests for Phase 10G Zero-Install Distribution, Runtime Paths,
College Lab LAN Mode Security, and Static Packaging Artifacts."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from fastapi.testclient import TestClient

from prepped.main import create_app
from prepped.runtime import bundle_root, default_data_dir

ROOT = Path(__file__).resolve().parent.parent


def test_runtime_path_resolution_supports_env_and_pyinstaller_meipass(monkeypatch, tmp_path: Path) -> None:
    custom_data = tmp_path / "custom-data"
    monkeypatch.setenv("PREPPED_DATA_DIR", str(custom_data))
    assert default_data_dir() == custom_data.resolve()

    fake_bundle = tmp_path / "frozen-meipass"
    fake_bundle.mkdir()
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_bundle), raising=False)
    assert bundle_root() == fake_bundle.resolve()


def test_campus_lan_mode_allows_rfc1918_private_peers_and_blocks_public_peers(monkeypatch, tmp_path: Path) -> None:
    # 1. Default (PREPPED_ALLOW_LAN unset) MUST reject RFC1918 LAN peers
    monkeypatch.delenv("PREPPED_ALLOW_LAN", raising=False)
    with TestClient(create_app(db_path=tmp_path / "strict.sqlite3"), client=("192.168.1.42", 50001)) as strict_client:
        res_strict = strict_client.get("/api/health", headers={"Host": "192.168.1.10:8000"})
        assert res_strict.status_code == 400

    # 2. Explicit PREPPED_ALLOW_LAN=1 accepts RFC1918 private LAN peers & .local hostnames
    monkeypatch.setenv("PREPPED_ALLOW_LAN", "1")
    with TestClient(create_app(db_path=tmp_path / "lan.sqlite3"), client=("192.168.1.42", 50002)) as lan_client:
        ok_ip = lan_client.get("/api/health", headers={"Host": "192.168.1.10:8000"})
        assert ok_ip.status_code == 200
        ok_local = lan_client.get("/api/health", headers={"Host": "prepped.college.local:8000"})
        assert ok_local.status_code == 200

    # 3. Even with PREPPED_ALLOW_LAN=1, public internet peers remain blocked
    with TestClient(create_app(db_path=tmp_path / "lan_pub.sqlite3"), client=("8.8.8.8", 50003)) as pub_client:
        blocked_pub = pub_client.get("/api/health", headers={"Host": "192.168.1.10:8000"})
        assert blocked_pub.status_code == 400


def test_zero_install_distribution_artifacts_are_valid_and_xss_safe() -> None:
    tauri_cfg = json.loads((ROOT / "desktop" / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    assert tauri_cfg["productName"] == "Prepped"
    assert "binaries/prepped-sidecar" in tauri_cfg["bundle"]["externalBin"]

    cap_cfg = json.loads((ROOT / "mobile" / "capacitor.config.json").read_text(encoding="utf-8"))
    assert cap_cfg["appId"] == "in.prepped.app"

    assert (ROOT / "packaging" / "pyinstaller" / "prepped-sidecar.spec").is_file()
    assert (ROOT / "packaging" / "scripts" / "build_sidecar.sh").is_file()
    assert (ROOT / "Dockerfile").is_file()
    assert (ROOT / "docker-compose.campus-lan.yml").is_file()
    assert (ROOT / ".github" / "workflows" / "release.yml").is_file()
    assert (ROOT / "docs" / "DISTRIBUTION.md").is_file()

    # Audit web-demo/demo.js for zero unsafe HTML string sinks
    demo_js = (ROOT / "web-demo" / "demo.js").read_text(encoding="utf-8")
    forbidden = re.compile(r"\.(?:innerHTML|outerHTML)\s*(?:=|\+=)|\binsertAdjacentHTML\s*\(|\bdocument\.write\s*\(")
    assert not forbidden.search(demo_js), "Unsafe HTML sink found in web-demo/demo.js"
    assert (ROOT / "web-demo" / "index.html").is_file()
