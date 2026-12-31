"""CONTRACT C31: the installed app needs no login, and opens nothing but a folder of its own."""

import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from datetime import date, datetime, timezone

import pytest
from desktop_app import data_of
from desktop_app import env_of as _env
from desktop_app import server as _server
from material import material
from test_ai_off import ROOT_DIR, _http_multipart

PUBLIC = {"/api/health", "/api/auth/setup", "/api/auth/login"}


def _refused(env, cwd) -> str:
    run = subprocess.run([sys.executable, "-c", "from fastapi.testclient import TestClient\nfrom backend.app.main import app\nwith TestClient(app): pass"],
                         cwd=cwd, env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode != 0
    return run.stderr.strip().splitlines()[-1]


@pytest.fixture
def home(tmp_path):
    return tmp_path / "du-lieu"


def test_a_name_is_all_it_asks_for(home):
    with _server(home) as call:
        assert call("GET", "/api/health")[1]["desktop"] is True
        first = call("GET", "/api/desktop")[1]
        first.pop("reset_command")
        assert first == {"desktop": True, "user": None, "pin": "new", "digits": None, "locked": False, "wait": 0, "restart": False}
        status, body = call("GET", "/api/subjects")
        assert (status, body["code"]) == (401, "NAME_NEEDED")
        for bad in ("", "   ", "a" * 41, "a\nb", "a\x00b", "a\u202eb"):
            assert call("POST", "/api/desktop/name", {"name": bad})[0] == 422, repr(bad)
        assert call("GET", "/api/desktop")[1]["user"] is None
        assert call("POST", "/api/desktop/name", {"name": "  Cá  "})[1]["user"] == {"id": "user-0", "name": "Cá"}
        assert call("GET", "/api/subjects") == (200, [])
        assert call("GET", "/api/auth/me")[1]["user"]["username"] == "Cá"
        assert call("POST", "/api/desktop/name", {"name": "Cá Vàng"})[1]["user"] == {"id": "user-0", "name": "Cá Vàng"}
        for path in ("setup", "login", "logout", "change-password", "primary-device"):
            assert call("POST", f"/api/auth/{path}", {"username": "x", "password": "SuperSecret12345!"})[0] in (404, 405)
    with closing(sqlite3.connect(data_of(home) / "moodlearn.db")) as conn:
        assert conn.execute("SELECT id, username FROM users").fetchall() == [("user-0", "Cá Vàng")]
    with _server(home) as call:  # the next start knows the name
        assert call("GET", "/api/desktop")[1]["user"]["name"] == "Cá Vàng"


def test_about_tells_the_folder_and_every_licence(home):
    with _server(home) as call:
        status, about = call("GET", "/api/desktop/about")
        assert (status, about["name"], about["data_dir"]) == (200, "FocusDesk", str(home))
        assert re.fullmatch(r"\d+\.\d+\.\d+", about["version"])
        folder = ROOT_DIR / "backend/qgen/GIAY_PHEP"
        assert [each["name"] for each in about["licences"]][:3] == ["LICENSE", "NOTICE", "NGUON"]
        assert {each["name"]: each["text"] for each in about["licences"]} == {p.stem: p.read_text(encoding="utf-8") for p in [ROOT_DIR / "LICENSE", ROOT_DIR / "NOTICE", *folder.iterdir()]}
        assert about["licences"][0]["text"].lstrip().startswith("GNU GENERAL PUBLIC LICENSE\n                       Version 3, 29 June 2007")
        assert "Copyright (C) 2026 ToiLaConCa" in (ROOT_DIR / "NOTICE").read_text(encoding="utf-8")
    with _server(home, desktop=False) as call:
        assert call("GET", "/api/desktop/about")[0] == 404


def test_the_same_data_without_the_switch_is_closed_to_everyone(home):
    with _server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
    with _server(data_of(home), desktop=False) as call:
        assert "desktop" not in call("GET", "/api/health")[1]
        assert call("GET", "/api/desktop")[0] == 404 and call("POST", "/api/desktop/name", {"name": "B"})[0] == 404
        for password in ("desktop", "", "SuperSecret12345!"):
            assert call("POST", "/api/auth/login", {"username": "Cá", "password": password, "device_name": "x"})[0] in (401, 422)
        assert call("POST", "/api/auth/setup", {"username": "B", "password": "SuperSecret12345!"})[0] == 409
        asked = 0
        for path, methods in call("GET", "/openapi.json")[1]["paths"].items():
            if not path.startswith("/api/") or path in PUBLIC:
                continue
            for method in methods:
                status, body = call(method.upper(), re.sub(r"\{[^}]*\}", "1", path), {})
                assert status == 401 or (path == "/api/auth/primary-device" and status == 422), (method, path, status, body)
                asked += 1
        assert asked > 40


def test_it_refuses_every_folder_that_is_not_its_own(home, tmp_path):
    assert "DATA_DIR" in _refused(_env(), tmp_path)
    assert "vault" in _refused(_env(home, FOCUSDESK_REQUIRE_VAULT="1"), tmp_path)
    assert list(tmp_path.iterdir()) == []

    copy = tmp_path / "ma"  # a copy of the code, so that no .data-dir is written into the project
    shutil.copytree(ROOT_DIR / "backend", copy / "backend", ignore=shutil.ignore_patterns("__pycache__", "qgen", "sim"))
    (copy / ".data-dir").write_text(str(home))
    run = subprocess.run([sys.executable, "-c", "import backend.app.config"], cwd=copy, env={**_env(home), "PYTHONPATH": str(copy)}, capture_output=True, text=True)
    assert run.returncode != 0 and "vault" in run.stderr.splitlines()[-1] and not home.exists()

    with _server(home, desktop=False) as call:
        assert call("POST", "/api/auth/setup", {"username": "a", "password": "SuperSecret12345!"})[0] == 200
    before = {p.relative_to(home): p.read_bytes() for p in home.rglob("*") if p.is_file()}
    assert "bản có đăng nhập" in _refused(_env(home), tmp_path)
    assert {p.relative_to(home): p.read_bytes() for p in home.rglob("*") if p.is_file()} == before
    (home / ".focusdesk-desktop").touch()  # even with the mark: an account with a password is not opened
    assert "có mật khẩu" in _refused(_env(home), tmp_path)


def test_no_env_file_is_read(home, tmp_path):
    copy = tmp_path / "ma"
    shutil.copytree(ROOT_DIR / "backend", copy / "backend", ignore=shutil.ignore_patterns("__pycache__", "qgen", "sim"))
    (copy / ".env").write_text("OLLAMA_MODEL=from-the-file\n")
    asked = [sys.executable, "-c", "import backend.app.config as c; print(c.OLLAMA_MODEL)"]
    for desktop, found in ((True, False), (False, True)):
        env = {**_env(home, desktop), "PYTHONPATH": str(copy)}
        env.pop("OLLAMA_MODEL", None)
        out = subprocess.run(asked, cwd=copy, env=env, capture_output=True, text=True, check=True).stdout.strip()
        assert (out == "from-the-file") is found


def test_the_page_knows_the_person_before_it_draws(home):
    with _server(home) as call:
        page = call("GET", "/")[1].decode()
        assert '<html data-desktop ' in page and '<script type="application/json" id="desktopUser">null</script>' in page
        call("POST", "/api/desktop/name", {"name": "</script><b>"})
        page = call("GET", "/")[1].decode()
        assert '"name": "\\u003c/script>\\u003cb>"' in page and "</script><b>" not in page
    with _server(home, desktop=False) as call:
        assert "data-desktop" not in call("GET", "/")[1].decode()


def test_an_answer_is_stored_before_the_reply_and_counts_once(home):
    with _server(home) as call:
        call("POST", "/api/desktop/name", {"name": "Cá"})
        subject = call("POST", "/api/subjects", {"name": "Sinh"})[1]["id"]
        assert _http_multipart(call.port, f"/api/subjects/{subject}/documents", {}, "file", "a.txt", material().read_bytes())[0] in (200, 201, 202)
        for _ in range(200):
            questions = call("GET", f"/api/subjects/{subject}/questions")[1]["groups"]
            if questions:
                break
            time.sleep(0.05)
        lesson = call("POST", f"/api/subjects/{subject}/sessions/start", {"mood": "normal"})[1]
        question = lesson["questions"][0]
        event = {"event_id": str(uuid.uuid4()), "type": "answer", "client_ts": datetime.now(timezone.utc).isoformat(), "payload": {
            "question_id": question["id"], "session_id": lesson["session"]["id"], "mode": "quiz", "dont_know": True, "local_date": date.today().isoformat()}}
        assert call("POST", "/api/sync/push", {"device_id": "a", "events": [event]})[1]["accepted"] == [event["event_id"]]
        with closing(sqlite3.connect(data_of(home) / "moodlearn.db")) as conn:
            assert conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0] == 1
        assert call("POST", "/api/sync/push", {"device_id": "a", "events": [event]})[1]["duplicate"] == [event["event_id"]]
    with _server(home) as call:
        assert call("POST", "/api/sync/push", {"device_id": "a", "events": [event]})[1]["duplicate"] == [event["event_id"]]
        assert call("GET", "/api/bootstrap")[1]["studied_today_count"] == 1


def test_store_reset_command(home, monkeypatch):
    monkeypatch.delenv("FOCUSDESK_STORE", raising=False)
    with _server(home) as call:
        assert call("GET", "/api/desktop")[1]["reset_command"] != "focusdesk.exe --dat-lai-pin"
    monkeypatch.setenv("FOCUSDESK_STORE", "1")
    with _server(home) as call:
        assert call("GET", "/api/desktop")[1]["reset_command"] == "focusdesk.exe --dat-lai-pin"
        assert '"reset_command": "focusdesk.exe --dat-lai-pin"' in call("GET", "/")[1].decode()
