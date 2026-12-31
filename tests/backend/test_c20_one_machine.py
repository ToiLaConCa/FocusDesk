"""Tests for C20 one-machine backend: migration v12, /api/health has_account, /api/auth/primary-device."""

import sqlite3
import threading
import uuid

from fastapi.testclient import TestClient

from backend.app import auth as auth_mod
from backend.app import config as app_config
from backend.app import database as db_mod
from backend.app.main import app


def _setup_or_login(client: TestClient, username: str = "owner", password: str = "SuperSecret12345!") -> str:
    res = client.post("/api/auth/setup", json={"username": username, "password": password})
    if res.status_code == 409:
        res = client.post(
            "/api/auth/login",
            json={"username": username, "password": password, "device_name": "TestBrowser"},
        )
    assert res.status_code == 200, res.text
    return res.json()["token"]


def _reset_db():
    db_mod.init_db()
    with db_mod.db_session(mode="immediate") as conn:
        conn.execute("DELETE FROM auth_tokens")
        conn.execute("DELETE FROM user_settings")
        conn.execute("DELETE FROM users")
    auth_mod.reset_login_attempts()


def test_migration_v12_adds_nullable_primary_device_id_without_deleting(tmp_path, monkeypatch):
    db_path = tmp_path / "v11_existing.db"
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(app_config, "DB_PATH", db_path)
    monkeypatch.setattr(app_config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", db_path)
    monkeypatch.setattr(db_mod, "BACKUP_DIR", backup_dir)

    # Create a v11 database directly (migrations 1..11) with an existing user & settings
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
        for ver, _desc, fn in db_mod.MIGRATIONS:
            if ver <= 11:
                fn(conn)
                conn.execute("INSERT INTO schema_version (version) VALUES (?)", (ver,))
        conn.execute(
            "INSERT INTO users (id, username, password_hash) VALUES ('user-0', 'existing_owner', ?)",
            (auth_mod.hash_password("ExistingPass123!"),),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-0', 25, 10)"
        )
        conn.commit()
    finally:
        conn.close()

    db_mod.init_db()

    check = sqlite3.connect(str(db_path))
    check.row_factory = sqlite3.Row
    try:
        versions = {r[0] for r in check.execute("SELECT version FROM schema_version").fetchall()}
        assert 12 in versions
        cols = {r["name"]: r for r in check.execute("PRAGMA table_info(user_settings)").fetchall()}
        assert "primary_device_id" in cols
        assert cols["primary_device_id"]["notnull"] == 0
        row = check.execute("SELECT user_id, primary_device_id FROM user_settings WHERE user_id = 'user-0'").fetchone()
        assert row is not None
        assert row["primary_device_id"] is None
        user_row = check.execute("SELECT username FROM users WHERE id = 'user-0'").fetchone()
        assert user_row is not None and user_row["username"] == "existing_owner"
    finally:
        check.close()


def test_health_reports_has_account(unauth_client):
    _reset_db()
    r0 = unauth_client.get("/api/health")
    assert r0.status_code == 200
    assert r0.json()["ok"] is True
    assert r0.json()["has_account"] is False

    _setup_or_login(unauth_client)
    r1 = unauth_client.get("/api/health")
    assert r1.status_code == 200
    assert r1.json()["has_account"] is True


def test_primary_device_requires_auth_and_valid_uuid(unauth_client):
    _reset_db()
    token = _setup_or_login(unauth_client)
    headers = {"Authorization": f"Bearer {token}"}

    unauth = unauth_client.post("/api/auth/primary-device", json={"device_id": str(uuid.uuid4())})
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "UNAUTHORIZED"

    for bad_payload in [
        {"device_id": "not-a-uuid"},
        {"device_id": "dev-550e8400-e29b-41d4-a716-446655440000"},
        {"device_id": ""},
        {},
    ]:
        res = unauth_client.post("/api/auth/primary-device", headers=headers, json=bad_payload)
        assert res.status_code == 422, f"Expected 422 for {bad_payload}, got {res.status_code}: {res.text}"
        assert res.json()["code"] == "INVALID_DEVICE_ID"


def test_primary_device_claim_check_and_password_unlock(unauth_client):
    _reset_db()
    token1 = _setup_or_login(unauth_client, "owner", "SuperSecret12345!")
    token2 = _setup_or_login(unauth_client, "owner", "SuperSecret12345!")
    h1 = {"Authorization": f"Bearer {token1}"}
    h2 = {"Authorization": f"Bearer {token2}"}
    dev1 = str(uuid.uuid4())
    dev2 = str(uuid.uuid4())

    # First claim sets primary
    r1 = unauth_client.post("/api/auth/primary-device", headers=h1, json={"device_id": dev1})
    assert r1.status_code == 200
    assert r1.json() == {"primary": True}

    # Same device returns True (even uppercase)
    r1_again = unauth_client.post("/api/auth/primary-device", headers=h1, json={"device_id": dev1.upper()})
    assert r1_again.status_code == 200
    assert r1_again.json() == {"primary": True}

    # Second device without password returns False and changes nothing
    r2 = unauth_client.post("/api/auth/primary-device", headers=h2, json={"device_id": dev2})
    assert r2.status_code == 200
    assert r2.json() == {"primary": False}

    # Second device with wrong password returns 403 WRONG_PASSWORD (not 401; token2 still works)
    r2_bad = unauth_client.post(
        "/api/auth/primary-device",
        headers=h2,
        json={"device_id": dev2, "password": "WrongPassword999!"},
    )
    assert r2_bad.status_code == 403
    assert r2_bad.json()["code"] == "WRONG_PASSWORD"
    assert unauth_client.get("/api/auth/me", headers=h2).status_code == 200

    # Second device with correct password takes primary role; nothing is deleted
    r2_ok = unauth_client.post(
        "/api/auth/primary-device",
        headers=h2,
        json={"device_id": dev2, "password": "SuperSecret12345!"},
    )
    assert r2_ok.status_code == 200
    assert r2_ok.json() == {"primary": True}

    # Previous device token is still valid and now sees primary: False
    assert unauth_client.get("/api/auth/me", headers=h1).status_code == 200
    r1_after = unauth_client.post("/api/auth/primary-device", headers=h1, json={"device_id": dev1})
    assert r1_after.status_code == 200
    assert r1_after.json() == {"primary": False}


def test_primary_device_wrong_password_shares_login_brute_force_limit(unauth_client):
    _reset_db()
    token1 = _setup_or_login(unauth_client, "owner", "SuperSecret12345!")
    token2 = _setup_or_login(unauth_client, "owner", "SuperSecret12345!")
    h1 = {"Authorization": f"Bearer {token1}"}
    h2 = {"Authorization": f"Bearer {token2}"}
    dev1 = str(uuid.uuid4())
    dev2 = str(uuid.uuid4())

    assert unauth_client.post("/api/auth/primary-device", headers=h1, json={"device_id": dev1}).json() == {"primary": True}

    # 3 wrong passwords on primary-device + 2 wrong passwords on login = 5 failures
    for i in range(3):
        res = unauth_client.post(
            "/api/auth/primary-device",
            headers=h2,
            json={"device_id": dev2, "password": f"wrong_pd_{i}"},
        )
        assert res.status_code == 403
        assert res.json()["code"] == "WRONG_PASSWORD"

    for i in range(2):
        res = unauth_client.post(
            "/api/auth/login",
            json={"username": "owner", "password": f"wrong_login_{i}"},
        )
        assert res.status_code == 401

    # 6th attempt on primary-device is blocked even with the right password
    blocked_pd = unauth_client.post(
        "/api/auth/primary-device",
        headers=h2,
        json={"device_id": dev2, "password": "SuperSecret12345!"},
    )
    assert blocked_pd.status_code == 429
    assert blocked_pd.json()["code"] == "TOO_MANY_ATTEMPTS"

    # And login is also blocked
    blocked_login = unauth_client.post(
        "/api/auth/login",
        json={"username": "owner", "password": "SuperSecret12345!"},
    )
    assert blocked_login.status_code == 429
    assert blocked_login.json()["code"] == "TOO_MANY_ATTEMPTS"


def test_two_simultaneous_first_claims_only_one_wins(unauth_client):
    _reset_db()
    token1 = _setup_or_login(unauth_client, "owner", "SuperSecret12345!")
    token2 = _setup_or_login(unauth_client, "owner", "SuperSecret12345!")
    dev1 = str(uuid.uuid4())
    dev2 = str(uuid.uuid4())

    barrier = threading.Barrier(2)
    results: list[tuple[str, bool]] = []
    lock = threading.Lock()

    def claim(tok: str, dev: str):
        with TestClient(app) as c:
            barrier.wait(timeout=5)
            r = c.post(
                "/api/auth/primary-device",
                headers={"Authorization": f"Bearer {tok}"},
                json={"device_id": dev},
            )
            assert r.status_code == 200, r.text
            with lock:
                results.append((dev, r.json()["primary"]))

    t1 = threading.Thread(target=claim, args=(token1, dev1))
    t2 = threading.Thread(target=claim, args=(token2, dev2))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert len(results) == 2
    winners = [dev for dev, is_primary in results if is_primary]
    losers = [dev for dev, is_primary in results if not is_primary]
    assert len(winners) == 1 and len(losers) == 1

    with db_mod.db_session() as conn:
        stored = conn.execute("SELECT primary_device_id FROM user_settings WHERE user_id = 'user-0'").fetchone()[0]
        assert stored == winners[0]
