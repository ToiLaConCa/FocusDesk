import time
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database import db_session, init_db
from backend.app.auth import reset_login_attempts


@pytest.fixture(autouse=True)
def clean_auth_state():
    """Reset auth tables and brute-force tracker before each test in this module."""
    init_db()
    with db_session() as conn:
        conn.execute("DELETE FROM auth_tokens")
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM user_settings")
    reset_login_attempts()
    yield
    reset_login_attempts()


@pytest.fixture
def unauth_client():
    return TestClient(app)


def test_health_public(unauth_client):
    """GET /api/health is public and returns 200 with ok and version."""
    res = unauth_client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "version" in data


def test_protected_endpoints_require_token(unauth_client):
    """Protected endpoints reject requests without token or with invalid token."""
    # No header
    res = unauth_client.get("/api/bootstrap")
    assert res.status_code == 401
    assert res.json()["code"] == "UNAUTHORIZED"

    # Bad format header
    res = unauth_client.get("/api/bootstrap", headers={"Authorization": "Basic 12345"})
    assert res.status_code == 401
    assert res.json()["code"] == "UNAUTHORIZED"

    # Non-existent token
    res = unauth_client.get("/api/bootstrap", headers={"Authorization": "Bearer non_existent_token_hex"})
    assert res.status_code == 401
    assert res.json()["code"] == "UNAUTHORIZED"


def test_auth_setup_success(unauth_client):
    """First-time setup succeeds, creates user-0 and returns token."""
    res = unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "securepassword123"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "token" in data
    assert len(data["token"]) == 64  # secrets.token_hex(32) -> 64 chars
    assert "expires_at" in data
    assert data["user"]["id"] == "user-0"
    assert data["user"]["username"] == "admin"

    # Verify that bootstrap can now be accessed with this token
    token = data["token"]
    res_boot = unauth_client.get(
        "/api/bootstrap",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res_boot.status_code == 200
    assert res_boot.json()["user_id"] == "user-0"


def test_auth_setup_password_too_short(unauth_client):
    """Setup rejects password shorter than 10 characters with 400 INVALID_PASSWORD."""
    res = unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "short9ch"},
    )
    assert res.status_code == 400
    data = res.json()
    assert data["code"] == "INVALID_PASSWORD"


def test_auth_setup_already_setup(unauth_client):
    """Setup fails with 409 ALREADY_SETUP when a user already exists."""
    res1 = unauth_client.post(
        "/api/auth/setup",
        json={"username": "first_user", "password": "password12345"},
    )
    assert res1.status_code == 200

    # Second setup call
    res2 = unauth_client.post(
        "/api/auth/setup",
        json={"username": "second_user", "password": "password12345"},
    )
    assert res2.status_code == 409
    assert res2.json()["code"] == "ALREADY_SETUP"


def test_auth_login_success(unauth_client):
    """Login with correct credentials returns a new token."""
    # Setup first
    unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "password12345"},
    )

    # Login
    res = unauth_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "password12345", "device_name": "Chrome on Linux"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "token" in data
    assert data["user"]["id"] == "user-0"
    assert data["user"]["username"] == "admin"

    # Verify token works
    token = data["token"]
    me_res = unauth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["user"]["username"] == "admin"


def test_auth_login_invalid_credentials(unauth_client):
    """Login with wrong password or username returns 401 INVALID_CREDENTIALS."""
    unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "password12345"},
    )

    # Wrong password
    res_wrong_pw = unauth_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "wrongpassword123"},
    )
    assert res_wrong_pw.status_code == 401
    assert res_wrong_pw.json()["code"] == "INVALID_CREDENTIALS"

    # Wrong username
    res_wrong_user = unauth_client.post(
        "/api/auth/login",
        json={"username": "wrong_user", "password": "password12345"},
    )
    assert res_wrong_user.status_code == 401
    assert res_wrong_user.json()["code"] == "INVALID_CREDENTIALS"


def test_auth_login_brute_force_protection(unauth_client):
    """5 consecutive failed logins trigger 429 TOO_MANY_ATTEMPTS on the 6th attempt."""
    unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "password12345"},
    )

    for i in range(5):
        res = unauth_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": f"wrongpassword_{i}"},
        )
        assert res.status_code == 401
        assert res.json()["code"] == "INVALID_CREDENTIALS"

    # 6th attempt should be blocked with 429
    res_blocked = unauth_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "password12345"},
    )
    assert res_blocked.status_code == 429
    assert res_blocked.json()["code"] == "TOO_MANY_ATTEMPTS"


def test_auth_logout(unauth_client):
    """Logging out revokes the current token."""
    setup_res = unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "password12345"},
    )
    token = setup_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Verify access
    res = unauth_client.get("/api/auth/me", headers=headers)
    assert res.status_code == 200

    # Logout
    logout_res = unauth_client.post("/api/auth/logout", headers=headers)
    assert logout_res.status_code == 200
    assert logout_res.json()["ok"] is True

    # Access after logout should fail
    res_after = unauth_client.get("/api/auth/me", headers=headers)
    assert res_after.status_code == 401
    assert res_after.json()["code"] == "UNAUTHORIZED"


def test_auth_change_password(unauth_client):
    """Changing password revokes all other tokens and requires new password for login."""
    setup_res = unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "password12345"},
    )
    token_1 = setup_res.json()["token"]

    # Login second device
    login_res = unauth_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "password12345", "device_name": "Device 2"},
    )
    token_2 = login_res.json()["token"]

    # Attempt change password with short new password
    res_short = unauth_client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token_1}"},
        json={"old": "password12345", "new": "short"},
    )
    assert res_short.status_code == 400
    assert res_short.json()["code"] == "INVALID_PASSWORD"

    # Attempt change password with wrong old password
    res_wrong = unauth_client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token_1}"},
        json={"old": "wrong_old_password", "new": "brandnewpassword123"},
    )
    assert res_wrong.status_code == 401
    assert res_wrong.json()["code"] == "INVALID_CREDENTIALS"

    # The same password again is no change: refused, nobody is signed out
    res_same = unauth_client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token_1}"},
        json={"old": "password12345", "new": "password12345"},
    )
    assert res_same.status_code == 400
    assert res_same.json() == {"detail": "Mật khẩu mới phải khác mật khẩu hiện tại.", "code": "INVALID_PASSWORD"}
    assert unauth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_2}"}).status_code == 200

    # Successful change password from token_1
    res_ok = unauth_client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token_1}"},
        json={"old": "password12345", "new": "brandnewpassword123"},
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["ok"] is True

    # token_1 should still be valid
    res_t1 = unauth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_1}"})
    assert res_t1.status_code == 200

    # token_2 should have been revoked
    res_t2 = unauth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_2}"})
    assert res_t2.status_code == 401
    assert res_t2.json()["code"] == "UNAUTHORIZED"

    # Login with old password should fail
    res_old_login = unauth_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "password12345"},
    )
    assert res_old_login.status_code == 401

    # Login with new password should succeed
    res_new_login = unauth_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "brandnewpassword123"},
    )
    assert res_new_login.status_code == 200


def test_auth_devices_management(unauth_client):
    """Listing and revoking user devices."""
    setup_res = unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "password12345"},
    )
    token_1 = setup_res.json()["token"]

    login_res = unauth_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "password12345", "device_name": "Tablet Device"},
    )
    token_2 = login_res.json()["token"]

    # List devices using token_1
    dev_res = unauth_client.get("/api/auth/devices", headers={"Authorization": f"Bearer {token_1}"})
    assert dev_res.status_code == 200
    devices = dev_res.json()
    assert isinstance(devices, list)
    assert len(devices) == 2

    dev_1 = next(d for d in devices if d["is_current"] is True)
    dev_2 = next(d for d in devices if d["is_current"] is False)
    assert dev_2["device_name"] == "Tablet Device"

    # Delete device 2 using token 1
    del_res = unauth_client.delete(f"/api/auth/devices/{dev_2['id']}", headers={"Authorization": f"Bearer {token_1}"})
    assert del_res.status_code == 200
    assert del_res.json()["ok"] is True

    # token_2 should now be revoked
    res_revoked = unauth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_2}"})
    assert res_revoked.status_code == 401

    # Deleting non-existent device returns 404
    del_404 = unauth_client.delete("/api/auth/devices/non_existent_id", headers={"Authorization": f"Bearer {token_1}"})
    assert del_404.status_code == 404
    assert del_404.json()["code"] == "NOT_FOUND"


def test_token_expiration(unauth_client):
    """Expired token returns 401 UNAUTHORIZED."""
    setup_res = unauth_client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "password12345"},
    )
    token = setup_res.json()["token"]

    # Manually expire the token in the database
    past_date = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    with db_session() as conn:
        conn.execute("UPDATE auth_tokens SET expires_at = ?", (past_date,))

    res = unauth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert res.json()["code"] == "UNAUTHORIZED"


def test_cors_same_origin_by_default(unauth_client):
    """When ALLOWED_ORIGINS is not set, cross-origin requests do not get allow-origin header."""
    res = unauth_client.get(
        "/api/health",
        headers={"Origin": "https://malicious-site.example.com"},
    )
    assert res.status_code == 200
    assert "access-control-allow-origin" not in res.headers


