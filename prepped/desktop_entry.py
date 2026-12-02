"""PyInstaller sidecar entrypoint managed by the Tauri v2 desktop wrapper.

Starts Prepped strictly on 127.0.0.1, emits a single JSON readiness line on stdout,
and shuts down cleanly when the parent Tauri process closes stdin (no orphan processes).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from urllib.request import urlopen

import uvicorn

from prepped.main import create_app
from prepped.runtime import default_db_path


def _watch_parent_stdin(server: uvicorn.Server) -> None:
    """Trigger graceful Uvicorn shutdown if parent Tauri process closes stdin."""
    try:
        while sys.stdin and not sys.stdin.closed:
            chunk = sys.stdin.readline()
            if not chunk:
                break
            if chunk.strip().lower() == "shutdown":
                break
    except Exception:
        pass
    server.should_exit = True


def _announce_when_ready(host: str, port: int, server: uvicorn.Server) -> None:
    url = f"http://{host}:{port}"
    health_url = f"{url}/api/health"
    deadline = time.time() + 25.0
    while time.time() < deadline and not server.should_exit:
        try:
            with urlopen(health_url, timeout=1.0) as resp:
                if resp.status == 200:
                    print(json.dumps({"prepped_ready": True, "url": url, "port": port}), flush=True)
                    return
        except Exception:
            time.sleep(0.15)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepped Desktop Sidecar Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PREPPED_PORT", "18421")))
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--watch-stdin", action="store_true")
    args = parser.parse_args(argv)

    if args.data_dir:
        os.environ["PREPPED_DATA_DIR"] = args.data_dir

    db_path = default_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    app = create_app(db_path=db_path)

    config = uvicorn.Config(app, host=args.host, port=args.port, log_level="warning")
    server = uvicorn.Server(config)

    if args.watch_stdin:
        threading.Thread(target=_watch_parent_stdin, args=(server,), daemon=True).start()
    threading.Thread(target=_announce_when_ready, args=(args.host, args.port, server), daemon=True).start()

    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
