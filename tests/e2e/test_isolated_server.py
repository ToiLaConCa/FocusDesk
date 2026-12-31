"""Tests for shared IsolatedServer, its warm HTTP spare, and settle helper."""

from __future__ import annotations

import http.client
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from tests.e2e import isolated_server
from tests.e2e.isolated_server import IsolatedServer, settle

ROOT_DIR = Path(__file__).resolve().parents[2]


def _post_json(url: str, body: dict, ssl_context=None) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10, context=ssl_context) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _current_spare():
    with isolated_server._lock:
        assert isolated_server._spares
        return isolated_server._spares[0]


def test_two_servers_in_a_row_have_distinct_port_data_dir_and_empty_db():
    with IsolatedServer() as s1:
        assert s1.url == f"http://127.0.0.1:{s1.port}"
        assert s1.port > 0
        assert Path(s1.tmp_dir).is_dir()
        assert s1.proc is not None and s1.proc.poll() is None
        assert s1.ssl_context is None
        status, _ = _post_json(
            f"{s1.url}/api/auth/setup",
            {"username": "user-0", "password": "SuperSecret12345!", "device_name": "Dev1"},
        )
        assert status in (200, 201)
        s1_port, s1_dir, s1_pid = s1.port, s1.tmp_dir, s1.proc.pid

    with IsolatedServer() as s2:
        assert s2.port != s1_port
        assert s2.tmp_dir != s1_dir
        assert s2.url != f"http://127.0.0.1:{s1_port}"
        assert s2.proc is not None and s2.proc.pid != s1_pid

        db_path = Path(s2.tmp_dir) / "moodlearn.db"
        assert db_path.exists()
        conn = sqlite3.connect(str(db_path))
        try:
            user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        finally:
            conn.close()
        assert user_count == 0

        status, _ = _post_json(
            f"{s2.url}/api/auth/setup",
            {"username": "user-0", "password": "SuperSecret12345!", "device_name": "Dev2"},
        )
        assert status in (200, 201)


def test_warm_spare_used_once_and_never_reused():
    with IsolatedServer():
        spare = _current_spare()
        spare_pid, spare_port, spare_dir = spare.proc.pid, spare.port, spare.tmp_dir

    with IsolatedServer() as s2:
        assert s2.proc.pid == spare_pid
        assert s2.port == spare_port
        assert s2.tmp_dir == spare_dir

        with IsolatedServer() as s3:
            assert s3.proc.pid != s2.proc.pid
            assert s3.port != s2.port
            assert s3.tmp_dir != s2.tmp_dir


def test_changed_env_drops_spare_and_https_never_uses_spare(monkeypatch):
    with IsolatedServer():
        spare = _current_spare()
        spare_pid, spare_port, spare_dir = spare.proc.pid, spare.port, spare.tmp_dir

    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.setenv("FOCUSDESK_TEST_ENV_CHANGED", "1")

    with IsolatedServer() as s2:
        assert s2.proc.pid != spare_pid
        assert s2.port != spare_port
        assert s2.tmp_dir != spare_dir

        # Dropped spare must be stopped and its DATA_DIR removed in background.
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and (_pid_alive(spare_pid) or Path(spare_dir).exists()):
            time.sleep(0.05)
        assert not _pid_alive(spare_pid)
        assert not Path(spare_dir).exists()

    # HTTPS server never consumes the HTTP warm spare.
    http_spare = _current_spare()
    http_spare_pid = http_spare.proc.pid
    with IsolatedServer(https=True) as s_https:
        assert s_https.url.startswith("https://")
        assert s_https.ssl_context is not None
        assert s_https.proc.pid != http_spare_pid
        with urllib.request.urlopen(
            f"{s_https.url}/api/health", timeout=5, context=s_https.ssl_context
        ) as resp:
            assert resp.status == 200
        with isolated_server._lock:
            assert isolated_server._spares[0] is http_spare
            assert http_spare.proc.poll() is None


def test_early_exit_keeps_error_text_and_large_output_does_not_block(monkeypatch):
    def _failing_spawn(own, env, ssl_args, log_fh, shifted):
        return subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stderr.write('boom-early-text\\n'); sys.exit(2)"],
            stdout=log_fh,
            stderr=subprocess.STDOUT,
        )

    monkeypatch.setattr(isolated_server, "_spawn_process", _failing_spawn)
    with (
        pytest.raises(RuntimeError, match="Server exited early: .*boom-early-text"),
        IsolatedServer(https=True),
    ):
        pass

    # Writing >256KB to stdout/stderr must not block on a pipe buffer.
    with tempfile.TemporaryFile(mode="w+b") as log_fh:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import sys; sys.stdout.write('x' * 300000); sys.stderr.write('y' * 300000); sys.stdout.flush()",
            ],
            stdout=log_fh,
            stderr=subprocess.STDOUT,
        )
        assert proc.wait(timeout=5) == 0


def test_subprocess_run_leaves_no_servers_or_dirs(tmp_path):
    normal_record = tmp_path / "normal.json"
    normal_script = (
        "import json, time\n"
        "from pathlib import Path\n"
        "from tests.e2e import isolated_server\n"
        "from tests.e2e.isolated_server import IsolatedServer\n"
        "pids, dirs = [], []\n"
        "with IsolatedServer() as s1:\n"
        "    pids.append(s1.proc.pid); dirs.append(s1.tmp_dir)\n"
        "    time.sleep(0.9)\n"
        "with IsolatedServer() as s2:\n"
        "    pids.append(s2.proc.pid); dirs.append(s2.tmp_dir)\n"
        "    with isolated_server._lock:\n"
        "        for sp in isolated_server._spares:\n"
        "            pids.append(sp.proc.pid); dirs.append(sp.tmp_dir)\n"
        f"Path({str(normal_record)!r}).write_text(json.dumps({{'pids': list(set(pids)), 'dirs': list(set(dirs))}}))\n"
    )
    res = subprocess.run(
        [sys.executable, "-c", normal_script],
        cwd=str(ROOT_DIR),
        env={**os.environ, "PYTHONPATH": str(ROOT_DIR)},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    info = json.loads(normal_record.read_text())
    assert info["pids"] and info["dirs"]
    for pid in info["pids"]:
        assert not _pid_alive(pid), f"Process {pid} leaked after normal exit"
    for d in info["dirs"]:
        assert not Path(d).exists(), f"DATA_DIR {d} leaked after normal exit"

    sigint_record = tmp_path / "sigint.json"
    ready_flag = tmp_path / "ready.flag"
    sigint_script = (
        "import json, time\n"
        "from pathlib import Path\n"
        "from tests.e2e import isolated_server\n"
        "from tests.e2e.isolated_server import IsolatedServer\n"
        "with IsolatedServer() as s1:\n"
        "    with isolated_server._lock:\n"
        "        spares = list(isolated_server._spares)\n"
        "    pids = [s1.proc.pid] + [sp.proc.pid for sp in spares]\n"
        "    dirs = [s1.tmp_dir] + [sp.tmp_dir for sp in spares]\n"
        f"    Path({str(sigint_record)!r}).write_text(json.dumps({{'pids': pids, 'dirs': dirs}}))\n"
        f"    Path({str(ready_flag)!r}).write_text('ready')\n"
        "    while True:\n"
        "        time.sleep(0.2)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", sigint_script],
        cwd=str(ROOT_DIR),
        env={**os.environ, "PYTHONPATH": str(ROOT_DIR)},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 15.0
        while not ready_flag.exists() and time.monotonic() < deadline:
            assert proc.poll() is None, proc.stderr.read().decode("utf-8", errors="replace")
            time.sleep(0.05)
        assert ready_flag.exists(), "Subprocess did not become ready"
        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)

    sig_info = json.loads(sigint_record.read_text())
    assert len(sig_info["pids"]) >= 2
    assert len(sig_info["dirs"]) >= 2
    for pid in sig_info["pids"]:
        assert not _pid_alive(pid), f"Process {pid} leaked after SIGINT"
    for d in sig_info["dirs"]:
        assert not Path(d).exists(), f"DATA_DIR {d} leaked after SIGINT"


def test_settle_waits_for_held_request():
    slow_done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/slow":
                time.sleep(0.4)
                body = b'{"ok": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                slow_done.set()
                return
            body = b"<!doctype html><html><body><script>fetch('/slow');</script></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()
            try:
                t0 = time.monotonic()
                with settle(page):
                    page.goto(f"http://127.0.0.1:{port}/", wait_until="load")
                elapsed = time.monotonic() - t0
                assert slow_done.is_set()
                assert elapsed >= 0.45
            finally:
                context.close()
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_the_server_answers_without_the_40_ms_of_a_delayed_ack():
    """uvicorn takes the handed-over socket for a unix one and leaves Nagle on: every reply was 40 ms late."""
    with IsolatedServer() as srv, closing(http.client.HTTPConnection(srv.url.removeprefix("http://"))) as conn:
        times = []
        for _ in range(30):
            start = time.perf_counter()
            conn.request("GET", "/api/health")
            conn.getresponse().read()
            times.append(time.perf_counter() - start)
    assert sorted(times)[15] < 0.02, f"median reply {sorted(times)[15] * 1000:.0f} ms"
