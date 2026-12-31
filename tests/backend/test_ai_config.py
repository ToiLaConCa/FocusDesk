import logging
import os
import stat
from pathlib import Path
from unittest.mock import patch

import httpx
import keyring
import keyring.errors
import pytest
from cryptography.fernet import Fernet
from keyring.backend import KeyringBackend

from backend.app import ai_config, ai_guard, ai_service, config, database
from backend.app.ai_service import AIServiceError
from backend.app.config import DATA_DIR
from backend.app.database import db_session


class _LocalFakeKeyring(KeyringBackend):
    priority = 10

    def __init__(self) -> None:
        super().__init__()
        self._store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._store[(service, username)] = password


def test_get_ai_config_default(client):
    res = client.get("/api/ai-config")
    assert res.status_code == 200
    data = res.json()
    assert "provider" in data
    assert "model" in data
    assert "has_key" in data
    assert "key_hint" in data
    assert "providers" in data
    assert "offline" in data["providers"]
    assert "gemini" in data["providers"]
    # Key must NEVER be plaintext
    assert "api_key" not in data


def test_put_ai_config_encryption_and_hint(client, fake_keyring):
    payload = {
        "provider": "gemini",
        "model": "gemini-2.5-flash",
        "api_key": "AIzaSySecretTestKey1234",
    }
    res = client.put("/api/ai-config", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["provider"] == "gemini"
    assert data["model"] == "gemini-2.5-flash"
    assert data["has_key"] is True
    assert data["key_hint"] == "…1234"
    assert "AIzaSySecretTestKey1234" not in str(data)

    # Master key is stored in keyring under service "FocusDesk", not on disk
    secret_path = DATA_DIR / ".secret"
    assert not secret_path.exists()
    stored_master = fake_keyring.get_password("FocusDesk", ai_config.KEYRING_USERNAME)
    assert stored_master is not None
    Fernet(stored_master.encode("ascii"))

    # Test clear_key
    clear_res = client.put("/api/ai-config", json={"provider": "gemini", "clear_key": True})
    assert clear_res.status_code == 200
    clear_data = clear_res.json()
    assert clear_data["has_key"] is False
    assert clear_data["key_hint"] is None

    # Khôi phục provider offline cho các test khác
    client.put("/api/ai-config", json={"provider": "offline"})


def test_ai_config_test_offline(client):
    res = client.post("/api/ai-config/test", json={"provider": "offline"})
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "latency_ms" in data
    assert data["model"] == "offline"


def test_ai_config_test_gemini_missing_key(client):
    res = client.post(
        "/api/ai-config/test",
        json={"provider": "gemini", "api_key": ""},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is False
    assert data["code"] == "AUTH"


@pytest.mark.anyio
async def test_session_start_gen_source_offline(client):
    # Create subject
    subj_res = client.post("/api/subjects", json={"name": "Sinh học", "icon": "🧬", "color": "#10b981"})
    assert subj_res.status_code == 200
    subj_id = subj_res.json()["id"]

    # Upload document to produce chunks
    txt_content = (
        "# Tế bào học\n"
        "Tế bào là đơn vị cơ bản cấu tạo nên mọi cơ thể sống.\n\n"
        "Ty thể là bào quan chịu trách nhiệm sản xuất năng lượng ATP chính cho tế bào.\n\n"
        "Lục lạp thực hiện quá trình quang hợp ở tế bào thực vật để tổng hợp đường glucose.\n\n"
        "Ribosome là nơi diễn ra quá trình tổng hợp protein của tế bào sống.\n"
    )
    files = {"file": ("biology.txt", txt_content.encode("utf-8"), "text/plain")}
    doc_res = client.post(f"/api/subjects/{subj_id}/documents", files=files)
    assert doc_res.status_code == 200

    # Put AI config to offline
    client.put("/api/ai-config", json={"provider": "offline"})

    # Start session
    sess_res = client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
    assert sess_res.status_code == 200
    sess_data = sess_res.json()
    assert sess_data["ai_source"] == "offline-fallback"
    assert len(sess_data["questions"]) >= 1
    for q in sess_data["questions"]:
        assert q["gen_source"] == "offline-fallback"


@pytest.mark.anyio
async def test_quota_error_does_not_increment_quota(client):
    # Create subject
    subj_res = client.post("/api/subjects", json={"name": "Hoá học", "icon": "🧪", "color": "#ef4444"})
    subj_id = subj_res.json()["id"]

    # Upload document
    txt_content = (
        "# Hoá hữu cơ\n"
        "Metan là hidrocacbon no đơn giản nhất có công thức phân tử CH4.\n\n"
        "Benzen có cấu trúc vòng sáu cạnh đều với ba liên kết đôi xen kẽ.\n"
    )
    files = {"file": ("chemistry.txt", txt_content.encode("utf-8"), "text/plain")}
    client.post(f"/api/subjects/{subj_id}/documents", files=files)

    # Mock _call_gemini to raise QUOTA error
    bootstrap_before = client.get("/api/bootstrap").json()
    used_before = bootstrap_before["daily_gen_used"]

    # Set config to gemini with dummy key
    client.put("/api/ai-config", json={"provider": "gemini", "api_key": "test_key"})

    with patch("backend.app.ai_service._call_gemini", side_effect=AIServiceError("QUOTA", "Quota exceeded")):
        sess_res = client.post(f"/api/subjects/{subj_id}/sessions/start", json={"count": 2})
        assert sess_res.status_code == 200
        sess_data = sess_res.json()
        assert "ai_error" in sess_data
        assert sess_data["ai_error"]["code"] == "QUOTA"

    client.put("/api/ai-config", json={"provider": "offline"})

    bootstrap_after = client.get("/api/bootstrap").json()
    assert bootstrap_after["daily_gen_used"] == used_before


def test_default_gemini_model_is_3_5_flash_lite_and_keeps_saved_model(client, monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("AI_PROVIDER", "gemini")

    with db_session(mode="immediate") as conn:
        conn.execute("DELETE FROM ai_config WHERE user_id = 'user-0'")
        cfg = ai_config.get_active_ai_config(conn, "user-0")
        assert cfg["provider"] == "gemini"
        assert cfg["model"] == "gemini-3.5-flash-lite"

    res = client.get("/api/ai-config")
    assert res.status_code == 200
    assert res.json()["model"] == "gemini-3.5-flash-lite"

    # Saved user model must be preserved
    put_res = client.put("/api/ai-config", json={"provider": "gemini", "model": "gemini-2.5-pro"})
    assert put_res.status_code == 200
    assert put_res.json()["model"] == "gemini-2.5-pro"
    assert client.get("/api/ai-config").json()["model"] == "gemini-2.5-pro"

    # Clear saved model back to NULL -> falls back to default again
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE ai_config SET model = NULL, provider = 'offline' WHERE user_id = 'user-0'")


@pytest.mark.anyio
async def test_test_ai_connection_uses_default_gemini_3_5_flash_lite(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "conn_default.db"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", tmp_path / "backups")
    database.init_db()

    captured = {}
    real_async_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        return httpx.Response(200, json={"candidates": []})

    def _factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(ai_service.httpx, "AsyncClient", _factory)
    res = await ai_service.test_ai_connection(provider="gemini", model=None, api_key="AIzaDummyKey1234")
    assert res["ok"] is True
    assert res["model"] == "gemini-3.5-flash-lite"
    assert "gemini-3.5-flash-lite" in captured["url"]


def test_keyring_migrates_existing_secret_file_and_deletes_after_match(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    secret_path = tmp_path / ".secret"
    raw_key = Fernet.generate_key()
    secret_path.write_bytes(raw_key)
    os.chmod(secret_path, 0o600)
    cipher = Fernet(raw_key).encrypt(b"AIzaSyMySuperSecretKey9999").decode("utf-8")

    fresh_kr = _LocalFakeKeyring()
    keyring.set_keyring(fresh_kr)

    assert ai_config.decrypt_secret(cipher) == "AIzaSyMySuperSecretKey9999"
    assert not secret_path.exists()
    assert fresh_kr.get_password("FocusDesk", ai_config.KEYRING_USERNAME) == raw_key.decode("ascii")


def test_keyring_readback_mismatch_keeps_secret_file(tmp_path, monkeypatch):
    class NullReadbackKeyring(_LocalFakeKeyring):
        def set_password(self, service: str, username: str, password: str) -> None:
            return None

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    secret_path = tmp_path / ".secret"
    raw_key = Fernet.generate_key()
    secret_path.write_bytes(raw_key)
    os.chmod(secret_path, 0o644)

    keyring.set_keyring(NullReadbackKeyring())
    token = ai_config.encrypt_secret("AIzaSyKeepFileKey4321")
    assert secret_path.exists()
    assert oct(stat.S_IMODE(secret_path.stat().st_mode)) == "0o600"
    assert ai_config.decrypt_secret(token) == "AIzaSyKeepFileKey4321"


def test_keyring_exception_falls_back_to_0600_secret_file_without_logging_key(tmp_path, monkeypatch, caplog):
    class BrokenKeyring(_LocalFakeKeyring):
        def get_password(self, service: str, username: str) -> str | None:
            raise keyring.errors.NoKeyringError("D-Bus secret service unavailable")

        def set_password(self, service: str, username: str, password: str) -> None:
            raise keyring.errors.NoKeyringError("D-Bus secret service unavailable")

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    keyring.set_keyring(BrokenKeyring())

    api_secret = "AIzaSySecretKeyShouldNeverLeak8888"
    with caplog.at_level(logging.DEBUG):
        cipher = ai_config.encrypt_secret(api_secret)
        plain = ai_config.decrypt_secret(cipher)

    assert plain == api_secret
    secret_path = tmp_path / ".secret"
    assert secret_path.exists()
    assert oct(stat.S_IMODE(secret_path.stat().st_mode)) == "0o600"
    master_key = secret_path.read_text(encoding="ascii").strip()
    assert api_secret not in caplog.text
    assert master_key not in caplog.text


def test_default_model_in_env_example_and_frontend():
    root = Path(__file__).resolve().parents[2]
    env_example = (root / ".env.example").read_text(encoding="utf-8")
    # The AI settings are kept beside the app, not loaded by it.
    settings_html = (root / "frontend/js/views/ai-settings.html").read_text(encoding="utf-8")
    settings_js = (root / "frontend/js/views/ai-settings.js").read_text(encoding="utf-8")

    assert "GEMINI_MODEL=gemini-3.5-flash-lite" in env_example
    assert "gemini-3.5-flash-lite" in settings_html
    assert "gemini-3.5-flash-lite" in settings_js
    assert "gemini-2.5-flash" not in env_example
    assert "gemini-2.5-flash" not in settings_html
    assert "gemini-2.5-flash" not in settings_js


@pytest.mark.anyio
async def test_test_connection_sends_config_output_tokens_and_closes_breaker(
    client, monkeypatch: pytest.MonkeyPatch
):
    ai_guard.reset_breakers()
    captured_bodies: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = {}
        if request.content:
            import json
            body = json.loads(request.content.decode("utf-8"))
        captured_bodies.append((str(request.url), body))
        if "generativelanguage" in str(request.url):
            return httpx.Response(200, json={"candidates": []})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(handler), **kw),
    )

    # Open breaker for Gemini host
    host_key = ai_guard.resolve_host_key("gemini", None)
    ai_guard.open_breaker(host_key, 60.0)
    assert ai_guard.is_breaker_open(host_key) is not None

    # Create a postponed job in DB
    subj_id = client.post("/api/subjects", json={"name": "Net", "icon": "📘", "color": "#000"}).json()["id"]
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO jobs (id, user_id, subject_id, type, status, next_run_at, result_json)
            VALUES ('postponed-1', 'user-0', ?, 'prefetch', 'received', datetime('now', '+60 seconds'), ?)
            """,
            (subj_id, f'{{"breaker_postponed": true, "postponed_host": "{host_key}"}}'),
        )

    res = client.post(
        "/api/ai-config/test",
        json={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key"},
    )
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert ai_guard.is_breaker_open(host_key) is None

    with db_session() as conn:
        row = conn.execute("SELECT next_run_at FROM jobs WHERE id = 'postponed-1'").fetchone()
    assert row["next_run_at"] is None

    # Verify test_connection sent maxOutputTokens == 2 for gemini, max_completion_tokens == 2 for api.openai.com, max_tokens == 2 for other host
    assert captured_bodies[0][1]["generationConfig"]["maxOutputTokens"] == 2

    res_oa = client.post(
        "/api/ai-config/test",
        json={"provider": "openai", "model": "gpt-4o-mini", "base_url": "https://api.openai.com/v1", "api_key": "fake-key"},
    )
    assert res_oa.json()["ok"] is True
    assert captured_bodies[1][1]["max_completion_tokens"] == 2
    assert "max_tokens" not in captured_bodies[1][1]

    res_or = client.post(
        "/api/ai-config/test",
        json={"provider": "openai", "model": "gpt-4o-mini", "base_url": "https://openrouter.ai/api/v1", "api_key": "fake-key"},
    )
    assert res_or.json()["ok"] is True
    assert captured_bodies[2][1]["max_tokens"] == 2
    assert "max_completion_tokens" not in captured_bodies[2][1]
