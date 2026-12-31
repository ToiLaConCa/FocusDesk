"""Tests for AI_ENABLED switch (default off): server runs without AI libs, keys, or network."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import sqlite3
import subprocess
import sys
import textwrap
import time
import uuid
from pathlib import Path

import pytest
from material import material

ROOT_DIR = Path(__file__).resolve().parents[2]
VENV_PYTHON = sys.executable


def _clean_env(data_dir: Path, ai_enabled: str | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("AI_ENABLED", None)
    env.pop("AI_PROVIDER", None)
    env.pop("GEMINI_API_KEY", None)
    env.pop("OPENAI_API_KEY", None)
    if ai_enabled is not None:
        env["AI_ENABLED"] = ai_enabled
    env["DATA_DIR"] = str(data_dir)
    env["PYTHONPATH"] = str(ROOT_DIR)
    return env


def _http_json(
    port: int,
    method: str,
    path: str,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict | str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    req_headers = dict(headers or {})
    raw_body: bytes | None = None
    if body is not None:
        raw_body = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    try:
        conn.request(method, path, body=raw_body, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            return resp.status, json.loads(raw)
        except json.JSONDecodeError:
            return resp.status, raw
    finally:
        conn.close()


def _http_multipart(
    port: int,
    path: str,
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_bytes: bytes,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict | str]:
    boundary = "----FocusDeskAiOffBoundary7d9f2a"
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{v}\r\n".encode()
        )
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
        f"Content-Type: text/plain\r\n\r\n".encode()
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    payload = b"".join(parts)

    req_headers = {
        **(headers or {}),
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(payload)),
    }
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("POST", path, body=payload, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            return resp.status, json.loads(raw)
        except json.JSONDecodeError:
            return resp.status, raw
    finally:
        conn.close()


_SERVER_RUNNER = textwrap.dedent("""
    import importlib.abc
    import socket
    import sys
    import threading
    import time

    BLOCKED_TOP = {"httpx", "keyring", "cryptography"}
    BLOCKED_EXACT = {
        "backend.app.ai_service",
        "backend.app.ai_guard",
        "backend.app.ai_config",
        "backend.app.api_ai",
    }

    class _BlockAIImports(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path, target=None):
            top = fullname.split(".", 1)[0]
            if top in BLOCKED_TOP or fullname in BLOCKED_EXACT:
                raise ImportError(f"Blocked AI-related import: {fullname}")
            return None

    sys.meta_path.insert(0, _BlockAIImports())

    _orig_connect = socket.socket.connect
    _orig_connect_ex = socket.socket.connect_ex

    def _guard_addr(addr):
        if isinstance(addr, tuple) and addr and addr[0] != "127.0.0.1":
            raise AssertionError(f"Blocked non-loopback socket connection: {addr!r}")

    def _guarded_connect(self, address):
        _guard_addr(address)
        return _orig_connect(self, address)

    def _guarded_connect_ex(self, address):
        _guard_addr(address)
        return _orig_connect_ex(self, address)

    socket.socket.connect = _guarded_connect
    socket.socket.connect_ex = _guarded_connect_ex

    import uvicorn
    from backend.app.main import app

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10.0
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started, "uvicorn did not start"

    print(f"READY {port}", flush=True)
    sys.stdin.readline()

    server.should_exit = True
    thread.join(timeout=5.0)

    loaded_forbidden = sorted(
        m for m in sys.modules
        if m.split(".", 1)[0] in BLOCKED_TOP or m in BLOCKED_EXACT
    )
    assert not loaded_forbidden, f"Forbidden AI modules loaded in sys.modules: {loaded_forbidden}"
    print("CLEAN_EXIT", flush=True)
""")


def _start_isolated_ai_off_server(data_dir: Path) -> subprocess.Popen[str]:
    proc = subprocess.Popen(
        [VENV_PYTHON, "-c", _SERVER_RUNNER],
        cwd=str(ROOT_DIR),
        env=_clean_env(data_dir, ai_enabled=None),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return proc


def _wait_server_ready(proc: subprocess.Popen[str]) -> int:
    assert proc.stdout is not None
    line = proc.stdout.readline().strip()
    if not line.startswith("READY "):
        stderr = proc.stderr.read() if proc.stderr else ""
        raise AssertionError(f"Server failed to start: stdout={line!r} stderr={stderr!r}")
    return int(line.split()[1])


def _stop_server_and_verify(proc: subprocess.Popen[str]) -> None:
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    proc.stdin.write("quit\n")
    proc.stdin.flush()
    out, err = proc.communicate(timeout=15)
    assert proc.returncode == 0, f"Child exited {proc.returncode}: out={out!r} err={err!r}"
    assert "CLEAN_EXIT" in out, f"Missing CLEAN_EXIT: out={out!r} err={err!r}"


@pytest.mark.parametrize(
    ("raw_val", "expected"),
    [
        (None, False),
        ("", False),
        ("0", False),
        ("false", False),
        ("no", False),
        ("1", True),
        ("true", True),
        ("True", True),
        (" TRUE ", True),
    ],
)
def test_config_ai_enabled_read_once_at_start(tmp_path: Path, raw_val: str | None, expected: bool) -> None:
    script = textwrap.dedent("""
        import os
        from backend.app import config
        initial = config.AI_ENABLED
        os.environ["AI_ENABLED"] = "0" if initial else "1"
        assert config.AI_ENABLED is initial
        print("1" if initial else "0")
    """)
    res = subprocess.run(
        [VENV_PYTHON, "-c", script],
        cwd=str(ROOT_DIR),
        env=_clean_env(tmp_path, ai_enabled=raw_val),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == ("1" if expected else "0")


def test_real_app_full_flow_with_ai_off_blocks_ai_imports_and_network(tmp_path: Path) -> None:
    proc = _start_isolated_ai_off_server(tmp_path)
    try:
        port = _wait_server_ready(proc)

        # 1. Health
        st, health = _http_json(port, "GET", "/api/health")
        assert st == 200 and isinstance(health, dict) and health.get("ok") is True

        # 2. Setup account
        st, setup_data = _http_json(
            port,
            "POST",
            "/api/auth/setup",
            {"username": "student", "password": "strongpassword123"},
        )
        assert st == 200, setup_data
        assert isinstance(setup_data, dict)
        token = setup_data["token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 3. All AI routes answer 404 across methods
        for method in ("GET", "PUT", "POST", "DELETE"):
            st_cfg, _ = _http_json(port, method, "/api/ai-config", headers=headers)
            assert st_cfg == 404, f"{method} /api/ai-config -> {st_cfg}"
            st_test, _ = _http_json(port, method, "/api/ai-config/test", headers=headers)
            assert st_test == 404, f"{method} /api/ai-config/test -> {st_test}"
            st_pf1, _ = _http_json(port, method, "/api/subjects/1/prefetch", headers=headers)
            assert st_pf1 == 404, f"{method} /api/subjects/1/prefetch -> {st_pf1}"
            st_pf2, _ = _http_json(port, method, "/subjects/1/prefetch", headers=headers)
            assert st_pf2 == 404, f"{method} /subjects/1/prefetch -> {st_pf2}"

        # 4. Create subject
        st, subj = _http_json(
            port,
            "POST",
            "/api/subjects",
            {"name": "Sinh hoc", "description": "Te bao", "icon": "🧬", "color": "#22aa66"},
            headers=headers,
        )
        assert st == 200, subj
        assert isinstance(subj, dict)
        subj_id = subj["id"]

        # 5. Upload a .txt and wait for job ready with offline questions
        content = material().read_bytes()
        sha = hashlib.sha256(content).hexdigest()
        upload_id = str(uuid.uuid4())
        st, up_res = _http_multipart(
            port,
            "/api/uploads",
            fields={"subject_id": str(subj_id), "upload_id": upload_id, "sha256": sha},
            file_field="file",
            filename="bio.txt",
            file_bytes=content,
            headers=headers,
        )
        assert st == 202, up_res
        assert isinstance(up_res, dict)
        job_id = up_res["job_id"]

        job_data = None
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            st, jd = _http_json(port, "GET", f"/api/jobs/{job_id}", headers=headers)
            assert st == 200 and isinstance(jd, dict)
            if jd["status"] in ("ready", "failed"):
                job_data = jd
                break
            time.sleep(0.05)
        assert job_data is not None, "Upload job timed out"
        assert job_data["status"] == "ready", job_data
        assert job_data["result"]["questions_count"] > 0

        # 6. Start a lesson
        st, sess = _http_json(
            port,
            "POST",
            f"/api/subjects/{subj_id}/sessions/start",
            {"count": 4},
            headers=headers,
        )
        assert st == 200, sess
        assert isinstance(sess, dict)
        questions = sess["questions"]
        assert len(questions) >= 2
        session_id = sess["session"]["id"]

        # 7. Answer via /api/questions/{id}/answer
        q0 = questions[0]
        st, ans0 = _http_json(
            port,
            "POST",
            f"/api/questions/{q0['id']}/answer",
            {
                "mode": "quiz",
                "selected_index": q0["correct_index"],
                "confidence": "sure",
                "dont_know": False,
                "response_ms": 1200,
                "session_id": session_id,
            },
            headers=headers,
        )
        assert st == 200, ans0

        # 8. Answer via /api/sync/push
        q1 = questions[1]
        st, sync_res = _http_json(
            port,
            "POST",
            "/api/sync/push",
            {
                "device_id": "dev-ai-off",
                "events": [
                    {
                        "event_id": str(uuid.uuid4()),
                        "type": "answer",
                        "payload": {
                            "question_id": q1["id"],
                            "mode": "quiz",
                            "selected_index": q1["correct_index"],
                            "confidence": "sure",
                            "dont_know": False,
                            "response_ms": 900,
                            "session_id": session_id,
                            "local_date": "2026-12-25",
                            "local_hour": 15,
                        },
                    }
                ],
            },
            headers=headers,
        )
        assert st == 200, sync_res

        # 9. Notes and progress
        st, note = _http_json(
            port,
            "POST",
            "/api/notes",
            {"subject_id": subj_id, "title": "Tom tat", "content_md": "Ty the tao ATP."},
            headers=headers,
        )
        assert st == 200, note
        st, notes = _http_json(port, "GET", f"/api/notes?subject_id={subj_id}", headers=headers)
        assert st == 200 and isinstance(notes, list) and len(notes) == 1

        st, prog = _http_json(port, "GET", "/api/progress", headers=headers)
        assert st == 200 and isinstance(prog, dict) and len(prog["subjects"]) == 1

        # 10. Exhaust daily limit and check 429 message contains no AI/API key/Gemini
        st, _ = _http_json(
            port,
            "PUT",
            "/api/settings",
            {"daily_gen_limit": 5, "questions_per_session": 10},
            headers=headers,
        )
        assert st == 200
        # Complete current session so day unlocks, then trigger daily limit
        for q in questions[2:]:
            _http_json(
                port,
                "POST",
                f"/api/questions/{q['id']}/answer",
                {
                    "mode": "quiz",
                    "selected_index": q["correct_index"],
                    "confidence": "sure",
                    "dont_know": False,
                    "response_ms": 500,
                    "session_id": session_id,
                },
                headers=headers,
            )
        # Create second subject with a document & 0 existing questions, start session -> 429 QUOTA_EXCEEDED
        st, subj2 = _http_json(
            port,
            "POST",
            "/api/subjects",
            {"name": "Hoa hoc", "description": "", "icon": "⚗️", "color": "#3366cc"},
            headers=headers,
        )
        assert st == 200 and isinstance(subj2, dict)
        subj2_id = subj2["id"]
        with sqlite3.connect(tmp_path / "moodlearn.db") as conn:
            conn.execute(
                """
                INSERT INTO generation_usage (user_id, usage_date, generated_count)
                VALUES ('user-0', date('now', 'localtime'), 5)
                ON CONFLICT(user_id, usage_date) DO UPDATE SET generated_count = 5
                """
            )
            cur = conn.execute(
                "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count) VALUES ('user-0', ?, 'c.txt', '/tmp/c.txt', 'txt', 100, 1)",
                (subj2_id,),
            )
            conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, content) VALUES ('user-0', ?, ?, 0, 'C1', 'Oxi la nguyen to phi kim pho bien trong vo Trai Dat.')",
                (subj2_id, cur.lastrowid),
            )
            conn.commit()
        st, limit_res = _http_json(
            port,
            "POST",
            f"/api/subjects/{subj2_id}/sessions/start",
            {"count": 2},
            headers=headers,
        )
        assert st == 429, limit_res
        assert isinstance(limit_res, dict)
        detail = limit_res["detail"]
        assert not re.search(r"\bAI\b", detail), f"Found AI in {detail!r}"
        assert "api key" not in detail.lower(), f"Found API key in {detail!r}"
        assert "gemini" not in detail.lower(), f"Found Gemini in {detail!r}"

        _stop_server_and_verify(proc)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def test_leftover_prefetch_and_postponed_upload_jobs_when_ai_off(tmp_path: Path) -> None:
    material()  # the script below reads it
    # Seed DB first with clean init_db
    seed_script = textwrap.dedent("""
        import hashlib, json, os, uuid
        from pathlib import Path
        from backend.app.auth import generate_token, get_token_expiration, hash_password, hash_token
        from backend.app.database import db_session, init_db

        init_db()
        data_dir = Path(os.environ["DATA_DIR"])
        doc_path = data_dir / "uploads" / "user-0" / "sample.txt"
        doc_path.parent.mkdir(parents=True, exist_ok=True)
        raw = Path("tests/qgen/kiem_tra/tai_lieu/en_bio_components_of_the_blood.txt").read_bytes()
        doc_path.write_bytes(raw)
        sha = hashlib.sha256(raw).hexdigest()

        token = generate_token()
        with db_session(mode="immediate") as conn:
            conn.execute(
                "INSERT INTO users (id, username, password_hash, created_at) VALUES ('user-0', 'u0', ?, datetime('now'))",
                (hash_password("password1234"),),
            )
            conn.execute(
                "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-0', 25, 10)"
            )
            conn.execute(
                "INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked) VALUES (?, 'user-0', ?, 'test', datetime('now'), ?, 0)",
                (str(uuid.uuid4()), hash_token(token), get_token_expiration()),
            )
            cur = conn.execute(
                "INSERT INTO subjects (user_id, name, description, icon, color) VALUES ('user-0', 'Vat ly', '', '⚡', '#ffaa00')"
            )
            subj_id = cur.lastrowid
            # Leftover prefetch job created earlier
            conn.execute(
                \"\"\"
                INSERT INTO jobs (id, user_id, subject_id, type, status, progress, filename, stored_path, created_at, updated_at)
                VALUES ('leftover-prefetch', 'user-0', ?, 'prefetch', 'received', 0.0, 'prefetch_2', '2', datetime('now', '-2 minutes'), datetime('now', '-2 minutes'))
                \"\"\",
                (subj_id,),
            )
            # Postponed upload job due to an AI error
            conn.execute(
                \"\"\"
                INSERT INTO jobs (
                    id, user_id, subject_id, type, status, progress,
                    upload_id, sha256, filename, stored_path, attempts, max_attempts,
                    next_run_at, error_code, error_detail, result_json, created_at, updated_at
                )
                VALUES (
                    'postponed-upload', 'user-0', ?, 'upload', 'received', 0.5,
                    ?, ?, 'sample.txt', ?, 1, 3,
                    datetime('now', '+600 seconds'), 'NETWORK', 'AI unreachable',
                    ?, datetime('now', '-1 minutes'), datetime('now', '-1 minutes')
                )
                \"\"\",
                (
                    subj_id,
                    str(uuid.uuid4()),
                    sha,
                    str(doc_path),
                    json.dumps({"breaker_postponed": True, "postponed_host": "generativelanguage.googleapis.com"}),
                ),
            )
        print(token)
    """)
    seed_res = subprocess.run(
        [VENV_PYTHON, "-c", seed_script],
        cwd=str(ROOT_DIR),
        env=_clean_env(tmp_path, ai_enabled=None),
        capture_output=True,
        text=True,
        check=False,
    )
    assert seed_res.returncode == 0, seed_res.stderr
    token = seed_res.stdout.strip().splitlines()[-1]
    headers = {"Authorization": f"Bearer {token}"}

    proc = _start_isolated_ai_off_server(tmp_path)
    try:
        port = _wait_server_ready(proc)
        deadline = time.monotonic() + 10.0
        pf_job = None
        up_job = None
        while time.monotonic() < deadline:
            _, pf = _http_json(port, "GET", "/api/jobs/leftover-prefetch", headers=headers)
            _, up = _http_json(port, "GET", "/api/jobs/postponed-upload", headers=headers)
            if (
                isinstance(pf, dict)
                and isinstance(up, dict)
                and pf.get("status") in ("ready", "failed")
                and up.get("status") in ("ready", "failed")
            ):
                pf_job, up_job = pf, up
                break
            time.sleep(0.05)

        assert pf_job is not None and pf_job["status"] == "ready", pf_job
        assert pf_job["error"] is None
        assert pf_job["result"]["questions_count"] == 0

        assert up_job is not None and up_job["status"] == "ready", up_job
        assert up_job["error"] is None
        assert up_job["result"]["questions_count"] > 0

        _stop_server_and_verify(proc)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
