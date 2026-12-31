"""The installed app as its launcher starts it: a process of its own on a folder of its own. For the tests of C31 and C35."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing, contextmanager
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]


def data_of(home: Path) -> Path:
    return home / "accounts" / "user-0" / "data"


def env_of(data_dir=None, desktop=True, **more):
    env = {k: v for k, v in os.environ.items() if k not in ("DATA_DIR", "BACKUP_DIR", "AI_ENABLED", "FOCUSDESK_REQUIRE_VAULT")}
    env.update(PYTHONPATH=str(ROOT_DIR), AI_PROVIDER="offline", PYTHONDONTWRITEBYTECODE="1", **more)
    if data_dir:
        env["DATA_DIR"] = str(data_dir)
    if desktop:
        env["FOCUSDESK_DESKTOP"] = "1"
    return env


@contextmanager
def server(home, desktop=True, log=None):
    """Yields call(method, path, body) -> (status, JSON or bytes)."""
    with closing(socket.socket()) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    out = open(log, "ab") if log else subprocess.DEVNULL  # noqa: SIM115
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "debug" if log else "warning"],
        cwd=home.parent, env=env_of(home, desktop), stdout=out, stderr=out)

    def call(method, path, body=None):
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:
                status, content = reply.status, reply.read()
        except urllib.error.HTTPError as reply:
            status, content = reply.code, reply.read()
        try:
            return status, json.loads(content)
        except ValueError:
            return status, content

    call.port, call.process = port, process
    try:
        for _ in range(400):
            assert process.poll() is None, "the server went down"
            try:
                assert call("GET", "/api/health")[0] == 200
                break
            except OSError:
                time.sleep(0.05)
        yield call
    finally:
        process.terminate()
        process.wait(10)
        if log:
            out.close()
