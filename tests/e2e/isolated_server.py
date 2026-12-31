"""Shared IsolatedServer with warm HTTP spares and settle helper for E2E tests."""

from __future__ import annotations

import atexit
import http.client
import ipaddress
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parents[2]
_lock = threading.Lock()
_spares: list[SimpleNamespace] = []  # oldest first: a server starts slower than a short test runs
SPARES = 2
_cleanup_threads: set[threading.Thread] = set()
_shutting_down = False


def _https_cert(tmp_dir: str) -> tuple[ssl.SSLContext, list[str]]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now).not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
        .sign(key, hashes.SHA256())
    )
    kp, cp = Path(tmp_dir) / "key.pem", Path(tmp_dir) / "cert.pem"
    kp.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return ssl.create_default_context(cafile=str(cp)), ["--ssl-keyfile", str(kp), "--ssl-certfile", str(cp)]


# The server of a test that moves the time: its clock is the real one plus the seconds in DATA_DIR/clock-shift.
SHIFTED = """
import datetime, os, pathlib, sys
from backend.app import clock
real, shift = clock.now, pathlib.Path(os.environ["DATA_DIR"]) / "clock-shift"
clock.now = lambda: real() + datetime.timedelta(seconds=float(shift.read_text()) if shift.exists() else 0)
from uvicorn.main import main
main(sys.argv[1:])
"""


def _spawn_process(own: socket.socket, env: dict[str, str], ssl_args: list[str], log_fh, shifted: bool = False) -> subprocess.Popen:
    cmd = [sys.executable, *(["-c", SHIFTED] if shifted else ["-m", "uvicorn"]), "backend.app.main:app",
           "--fd", str(own.fileno()), "--log-level", "warning", *ssl_args]
    return subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env, stdout=log_fh, stderr=subprocess.STDOUT, pass_fds=(own.fileno(),))


def _start(https: bool = False, shifted: bool = False) -> SimpleNamespace:
    tmp_dir = tempfile.mkdtemp(prefix="moodlearn_e2e_")
    log_fh = tempfile.TemporaryFile(mode="w+b")  # noqa: SIM115
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # uvicorn --fd does not set it: 40 ms per reply
            s.bind(("127.0.0.1", 0))
            port = int(s.getsockname()[1])
            ssl_context, ssl_args = _https_cert(tmp_dir) if https else (None, [])
            env_snap = os.environ.copy()
            env = {**env_snap, "DATA_DIR": tmp_dir, "AI_PROVIDER": "offline",
                   "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring", "PYTHONPATH": str(ROOT_DIR)}
            # the open socket goes to the server: a port only looked up can go to another server
            proc = _spawn_process(s, env, ssl_args, log_fh, shifted)
    except BaseException:
        log_fh.close()
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    url = f"{'https' if https else 'http'}://127.0.0.1:{port}"
    return SimpleNamespace(proc=proc, port=port, url=url, tmp_dir=tmp_dir, log_fh=log_fh, env=env_snap, ssl_context=ssl_context)


def _poll(srv: SimpleNamespace) -> None:
    deadline = time.monotonic() + 8.0
    while True:
        if srv.proc.poll() is not None:
            srv.log_fh.seek(0)
            raise RuntimeError(f"Server exited early: {srv.log_fh.read().decode('utf-8', errors='replace')}")
        try:
            with urllib.request.urlopen(f"{srv.url}/api/health", timeout=0.5, context=srv.ssl_context) as resp:
                if resp.status == 200:
                    srv.log_fh.close()
                    return
        except (urllib.error.URLError, http.client.HTTPException, OSError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Timed out waiting for {srv.url}")
        time.sleep(0.02)


def _leave(srv: SimpleNamespace) -> None:
    with suppress(OSError):
        srv.log_fh.close()
    if srv.proc.poll() is None:
        with suppress(OSError):
            srv.proc.terminate()

    def _finish() -> None:
        try:
            try:
                srv.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                srv.proc.kill()
                srv.proc.wait(timeout=5)
        finally:
            shutil.rmtree(srv.tmp_dir, ignore_errors=True)
            with _lock:
                _cleanup_threads.discard(threading.current_thread())

    with _lock:
        t = None if _shutting_down else threading.Thread(target=_finish, daemon=False)
        if t is not None:
            _cleanup_threads.add(t)
    if t is None:
        return _finish()
    try:
        t.start()
    except (RuntimeError, OSError):
        with _lock:
            _cleanup_threads.discard(t)
        _finish()


@atexit.register
def _atexit_cleanup() -> None:
    global _shutting_down
    with _lock:
        _shutting_down = True
        spares = _spares.copy()
        _spares.clear()
    for spare in spares:
        _leave(spare)
    while True:
        with _lock:
            threads = list(_cleanup_threads)
        if not threads:
            return
        for t in threads:
            t.join(timeout=6.0)


class IsolatedServer:
    """Spawn a clean uvicorn server with its own DATA_DIR and job worker."""

    def __init__(self, https: bool = False, shifted: bool = False):
        self.shifted = shifted  # move its clock with set_clock()
        self.https, self.tmp_dir, self.port, self.url = bool(https), "", 0, ""
        self.ssl_context, self.proc, self._srv = None, None, None

    def __enter__(self):
        srv, dropped = None, []
        if not self.https and not self.shifted:
            with _lock:
                dropped = [spare for spare in _spares if spare.env != os.environ]
                _spares[:] = [spare for spare in _spares if spare.env == os.environ]
                srv = _spares.pop(0) if _spares else None
        for spare in dropped:
            _leave(spare)
        if srv is None:
            srv = _start(self.https, self.shifted)
        try:
            _poll(srv)
        except BaseException:
            _leave(srv)
            raise
        self._srv = srv
        self.tmp_dir, self.port, self.url, self.proc, self.ssl_context = (
            srv.tmp_dir, srv.port, srv.url, srv.proc, srv.ssl_context,
        )
        if not self.https:
            with _lock:
                while not _shutting_down and len(_spares) < SPARES:
                    _spares.append(_start(False))
        return self

    def set_clock(self, when: datetime) -> None:
        """The server goes on from this local time."""
        (Path(self.tmp_dir) / "clock-shift").write_text(str((when - datetime.now()).total_seconds()))

    def __exit__(self, exc_type, exc, tb):
        if self._srv is not None:
            _leave(self._srv)
            self._srv = None


# The app starts its first sync 1 s after loading, and a sync that brings rows refreshes the screen from the server. For a test
# that puts rows of its own in `state`: done here, the app's own sync finds nothing new and the refresh is over.
FIRST_SYNC = """async () => {
    await FocusDeckSync._syncPromise;
    await FocusDeckSync.sync();
    await refreshAll().catch(() => {});
}"""


# For a test that starts every sync itself: the app's own (1 s after loading, then every 45 s) does not cut in.
ONLY_MY_SYNCS = """async () => {
    for (let id = setTimeout(() => {}, 0); id > 0; id -= 1) clearTimeout(id);
    await FocusDeckSync._syncPromise;
    FocusDeckSync.init = () => {};
}"""


@contextmanager
def settle(page, quiet_ms: int = 100, timeout_ms: int = 15000):
    pending, seen, loaded, last_change = set(), set(), False, time.monotonic()

    def on_load(_=None) -> None:
        nonlocal loaded, last_change
        loaded = True
        last_change = time.monotonic()

    def on_req(req) -> None:
        nonlocal last_change
        pending.add(req)
        last_change = time.monotonic()

    def on_done(req) -> None:
        nonlocal last_change
        pending.discard(req)
        seen.add(req.url.partition("?")[0].rpartition("/api")[2])
        last_change = time.monotonic()

    handlers = (("load", on_load), ("request", on_req), ("requestfinished", on_done), ("requestfailed", on_done))
    for ev, fn in handlers:
        page.on(ev, fn)
    try:
        yield
        signed_out = page.evaluate("() => !localStorage.getItem('auth_token')")
        deadline = time.monotonic() + timeout_ms / 1000.0
        # A signed-in page fills the screen from /api/game, the last of its opening requests to be used.
        while not (loaded and not pending and (signed_out or "/game" in seen) and time.monotonic() - last_change >= quiet_ms / 1000.0):
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Page did not settle within {timeout_ms} ms")
            page.wait_for_timeout(20)
        # Entrance animations scale what the tests measure: brought to their end here. Endless ones never finish.
        page.wait_for_function(
            """() => {
                const running = document.getAnimations().filter((a) => a.playState === 'running'
                    && a.effect.getComputedTiming().endTime !== Infinity);
                running.forEach((a) => a.finish());
                return !running.length;
            }""", timeout=timeout_ms)
    finally:
        for ev, fn in handlers:
            page.remove_listener(ev, fn)
