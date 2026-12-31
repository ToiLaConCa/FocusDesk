import json
import os
import random
import shutil
import signal
import socket
import subprocess
import time
from datetime import date
from pathlib import Path

import httpx
import pytest

from backend.app import database
from backend.app.auth import verify_password

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/dev-sandbox.sh"
SUBJECT = "Demo: Cơ sở dữ liệu"
HOST = "127.0.0.1"


def test_seed(tmp_path, monkeypatch):
    from scripts.dev_sandbox_seed import seed

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "demo.db")
    database.init_db()
    with database.db_session() as conn:
        password = seed(conn)
        changes = conn.total_changes
        assert seed(conn) is None
        assert conn.total_changes == changes
        user, = conn.execute("SELECT * FROM users")
        assert user["username"] == "demo"
        assert verify_password(user["password_hash"], password)
        assert conn.execute("SELECT ai_provider FROM user_settings").fetchone()[0] == "offline"
        subject, = conn.execute("SELECT * FROM subjects")
        assert subject["name"] == SUBJECT
        session, = conn.execute("SELECT * FROM daily_sessions")
        rows = conn.execute("SELECT * FROM questions").fetchall()
        assert session["total_questions"] == len(rows) == 7
        for q in rows:
            assert q["flashcard_front"].strip() and q["flashcard_front"] == q["question"]
            assert q["flashcard_back"].strip()
            assert q["subject_id"] == subject["id"] and q["session_id"] == session["id"]
            assert q["next_review_date"] == date.today().isoformat()
            options = json.loads(q["options_json"])
            assert len(set(options)) >= 2 and 0 <= q["correct_index"] < len(options)
            assert q["explanation"]


@pytest.fixture
def sandbox(tmp_path):
    for port in random.sample(range(8100, 9000), 900):
        with socket.socket() as sock:
            try:
                sock.bind((HOST, port))
            except OSError:
                continue
            return dict(os.environ, TMPDIR=str(tmp_path), SANDBOX_PORT=str(port),
                        SANDBOX_DRY_RUN="0", AI_PROVIDER="offline")
    pytest.fail("No available port")


def run_script(env, script=SCRIPT):
    # Callers assert 2 for refusals and 0 for dry-runs, so check=True would raise on expected refusals.
    return subprocess.run(
        [script], env=env, text=True, capture_output=True, timeout=15, check=False
    )


@pytest.mark.parametrize("port", ["8000", "abc", "", "65536", "7999"])
def test_invalid_port(sandbox, port):
    result = run_script(dict(sandbox, SANDBOX_PORT=port))
    assert result.returncode == 2 and "cổng" in result.stderr.lower()


def test_busy(sandbox):
    with socket.socket() as sock:
        sock.bind((HOST, int(sandbox["SANDBOX_PORT"])))
        sock.listen()
        result = run_script(sandbox)
        assert result.returncode == 2 and "cổng" in result.stderr.lower()


def test_marker(tmp_path, sandbox):
    script = tmp_path / "scripts" / SCRIPT.name
    script.parent.mkdir()
    shutil.copy(SCRIPT, script)
    (tmp_path / ".data-dir").touch()
    result = run_script(sandbox, script)
    assert result.returncode == 2 and ".data-dir" in result.stderr


def check_data_dir(path, tmp_path, caller):
    assert path != caller and path != ROOT / "data"
    assert path.parent == tmp_path and path.name.startswith("focusdesk-sandbox.")


def test_environment(tmp_path, sandbox):
    caller = tmp_path / "focusdesk-sandbox.caller"
    caller.mkdir()
    marker = caller / "keep"
    marker.touch()
    sandbox.update(SANDBOX_DRY_RUN="1", DATA_DIR=str(caller), DEFAULT_USER_ID="other",
                   BACKUP_DIR=str(caller), FOCUSDESK_REQUIRE_VAULT="1",
                   PYTHON_KEYRING_BACKEND="invalid", GEMINI_API_KEY="fake", OPENAI_API_KEY="fake")
    paths = set()
    for _ in range(2):
        result = run_script(sandbox)
        assert result.returncode == 0
        env = dict(line.split("=", 1) for line in result.stdout.splitlines())
        path = Path(env["DATA_DIR"])
        check_data_dir(path, tmp_path, caller)
        assert marker.is_file()
        assert path != Path(os.environ["DATA_DIR"])
        assert not path.exists()
        paths.add(path)
        assert env["BACKUP_DIR"] == str(path / "backups")
        assert env["AI_PROVIDER"] == "offline" and env["FOCUSDESK_REQUIRE_VAULT"] == "0"
        assert env["PYTHON_KEYRING_BACKEND"] == "keyring.backends.null.Keyring"
        assert env["GEMINI_API_KEY"] == env["OPENAI_API_KEY"] == ""
        assert "DEFAULT_USER_ID" not in env
    assert len(paths) == 2
    with pytest.raises(AssertionError):
        check_data_dir(caller, tmp_path, caller)


def listeners(port):
    addresses = []
    for table in ("tcp", "tcp6"):
        for line in Path("/proc/net", table).read_text().splitlines()[1:]:
            fields = line.split()
            address, number = fields[1].split(":")
            if fields[3] == "0A" and int(number, 16) == port:
                addresses.append(address)
    return addresses


@pytest.mark.parametrize("stop", [signal.SIGINT, signal.SIGTERM])
def test_server(tmp_path, sandbox, stop):
    port = int(sandbox["SANDBOX_PORT"])
    url = f"http://{HOST}:{port}"
    with subprocess.Popen([SCRIPT], env=sandbox, stdout=subprocess.PIPE, text=True,
                          start_new_session=True) as proc, httpx.Client(
        base_url=url, trust_env=False, timeout=2
    ) as client:
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                assert proc.poll() is None
                try:
                    if client.get("/api/health").status_code == 200:
                        break
                except httpx.ConnectError:
                    time.sleep(0.1)
            else:
                pytest.fail("Sandbox startup timed out")
            assert listeners(port) == ["0100007F"]
            assert proc.stdout.readline().strip() == url
            path = Path(proc.stdout.readline().strip().removeprefix("DATA_DIR="))
            assert path.parent == tmp_path and path.stat().st_mode & 0o777 == 0o700
            username = proc.stdout.readline().strip().removeprefix("Tài khoản: ")
            password = proc.stdout.readline().strip().removeprefix("Mật khẩu: ")
            assert username == "demo"
            assert proc.stdout.readline().strip() == "Ctrl+C để dừng và xóa dữ liệu tạm"
            login = client.post("/api/auth/login", json={
                "username": username, "password": password, "device_name": "sandbox"
            }).raise_for_status()
            client.headers["Authorization"] = "Bearer " + login.json()["token"]
            assert client.get("/api/bootstrap").json()["subject_count"] == 1
            subject, = client.get("/api/subjects").json()
            assert subject["name"] == SUBJECT
            session = client.post(f"/api/subjects/{subject['id']}/sessions/start",
                                  json={"day_number": 0}).raise_for_status()
            assert len(session.json()["questions"]) == 7
            cards = client.get(f"/api/subjects/{subject['id']}/flashcards").raise_for_status().json()
            assert len(cards) == 7
            assert all(c["flashcard_front"].strip() and c["flashcard_back"].strip() for c in cards)
            answer = client.post(f"/api/questions/{cards[0]['id']}/answer",
                                 json={"mode": "flashcard", "quality": 4})
            assert answer.status_code == 200
        finally:
            if proc.poll() is None:
                proc.send_signal(stop)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                # The shell cannot run its cleanup trap after SIGKILL.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                for directory in tmp_path.glob("focusdesk-sandbox.*"):
                    shutil.rmtree(directory)
                raise
    assert not path.exists() and not listeners(port)
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, port))
