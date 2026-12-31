"""Desktop launcher spike for FocusDesk using pywebview and an embedded FastAPI server."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import platformdirs
import uvicorn

HOST = "127.0.0.1"
APP_NAME = "FocusDesk"


def _ensure_repo_on_sys_path() -> None:
    """Allow running this script directly without PYTHONPATH when not frozen."""
    if getattr(sys, "frozen", False):
        return
    repo_root = str(Path(__file__).resolve().parent.parent)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def get_default_data_dir() -> Path:
    """Return the OS-appropriate user data directory for FocusDesk."""
    return Path(platformdirs.user_data_dir(APP_NAME, appauthor=False, roaming=True))


def ensure_data_dir() -> Path:
    """Ensure DATA_DIR is configured (via env or platformdirs) and exists on disk."""
    existing = os.environ.get("DATA_DIR", "").strip()
    if existing:
        data_dir = Path(existing).expanduser()
    else:
        data_dir = get_default_data_dir()
        os.environ["DATA_DIR"] = str(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def bind_loopback_socket(host: str = HOST, port: int = 0) -> socket.socket:
    """Bind and listen on a loopback-only TCP socket and return it open."""
    if host != "127.0.0.1":
        raise ValueError(f"Refusing non-loopback bind host: {host!r}")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((host, port))
        sock.listen(128)
    except Exception:
        sock.close()
        raise
    return sock


def start_server(
    app: Any,
    host: str = HOST,
    port: int | None = None,
    timeout: float = 15.0,
) -> tuple[uvicorn.Server, threading.Thread, int]:
    """Start uvicorn.Server on a pre-bound loopback socket and wait until ready."""
    if host != "127.0.0.1":
        raise ValueError(f"Refusing non-loopback bind host: {host!r}")
    sock = bind_loopback_socket(host, 0 if port is None else port)
    bound_host, bound_port = sock.getsockname()[:2]
    if bound_host != "127.0.0.1":
        sock.close()
        raise ValueError(f"Refusing non-loopback bound socket host: {bound_host!r}")

    def _serve() -> None:
        try:
            server.run(sockets=[sock])
        finally:
            sock.close()

    try:
        config = uvicorn.Config(app, host=bound_host, port=bound_port, log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=_serve, daemon=True)
        thread.start()
    except Exception:
        sock.close()
        raise

    deadline = time.monotonic() + timeout
    while not server.started:
        if not thread.is_alive():
            sock.close()
            raise RuntimeError("Uvicorn server thread exited before startup completed.")
        if time.monotonic() > deadline:
            stop_server(server, thread, timeout=5.0)
            sock.close()
            raise TimeoutError(f"Uvicorn server did not start within {timeout}s.")
        time.sleep(0.05)

    return server, thread, int(bound_port)


def stop_server(server: uvicorn.Server, thread: threading.Thread, timeout: float = 5.0) -> None:
    """Signal uvicorn.Server to exit and wait up to timeout seconds."""
    server.should_exit = True
    thread.join(timeout=timeout)


def check_manifest(host: str, port: int, timeout: float = 5.0) -> bool:
    """Fetch /manifest.json and verify it advertises short_name == 'FocusDesk'."""
    url = f"http://{host}:{port}/manifest.json"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=timeout) as response:
        if getattr(response, "status", 200) != 200:
            return False
        payload = json.loads(response.read().decode("utf-8"))
    return payload.get("short_name") == APP_NAME


def _load_fastapi_app() -> Any:
    """Configure DATA_DIR first, then import the FastAPI app."""
    _ensure_repo_on_sys_path()
    ensure_data_dir()
    from backend.app.main import app

    return app


def run_selftest(host: str = HOST) -> int:
    """Start the server without a GUI window, verify /manifest.json, and shut down."""
    if host != "127.0.0.1":
        raise ValueError(f"Refusing non-loopback bind host: {host!r}")
    app = _load_fastapi_app()
    server, thread, port = start_server(app, host=host)
    try:
        ok = check_manifest(host, port)
        if not ok:
            print(f"SELFTEST FAIL: /manifest.json missing short_name={APP_NAME}", file=sys.stderr)
            return 1
        print(f"SELFTEST OK: http://{host}:{port}/manifest.json short_name={APP_NAME}")
        return 0
    finally:
        stop_server(server, thread, timeout=5.0)


def run_desktop(host: str = HOST) -> int:
    """Start the backend server and open FocusDesk inside a pywebview window."""
    if host != "127.0.0.1":
        raise ValueError(f"Refusing non-loopback bind host: {host!r}")
    data_dir = ensure_data_dir()
    app = _load_fastapi_app()
    import webview

    server, thread, port = start_server(app, host=host)
    try:
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window(
            APP_NAME,
            f"http://{host}:{port}",
            width=1200,
            height=800,
            min_size=(390, 600),
        )
        webview.start(private_mode=False, storage_path=str(data_dir / "webview"))
    finally:
        stop_server(server, thread, timeout=5.0)
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for desktop_spike."""
    parser = argparse.ArgumentParser(description="FocusDesk desktop launcher spike")
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="Start server on 127.0.0.1, verify /manifest.json, shut down, and exit.",
    )
    args = parser.parse_args(argv)
    if args.selftest:
        try:
            return run_selftest()
        except (RuntimeError, TimeoutError, OSError, ValueError) as exc:
            print(f"SELFTEST ERROR: {exc}", file=sys.stderr)
            return 1
    return run_desktop()


if __name__ == "__main__":
    raise SystemExit(main())
