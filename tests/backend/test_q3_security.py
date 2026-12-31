import time
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.database import db_session, init_db
from backend.app.auth import reset_login_attempts


@pytest.fixture(autouse=True)
def clean_auth_env():
    init_db()
    with db_session() as conn:
        conn.execute("DELETE FROM auth_tokens")
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM user_settings")
    reset_login_attempts()
    yield
    reset_login_attempts()


@pytest.fixture
def auth_client():
    return TestClient(app)


def test_q3_brute_force_blocked_after_5_failures(auth_client):
    """Q3: Thử sai 5 lần/phút thì lần thứ 6 bị chặn với HTTP 429 TOO_MANY_ATTEMPTS."""
    auth_client.post(
        "/api/auth/setup",
        json={"username": "target_user", "password": "SecurePassword123!"},
    )

    for i in range(5):
        res = auth_client.post(
            "/api/auth/login",
            json={"username": "target_user", "password": f"wrong_password_{i}"},
        )
        assert res.status_code == 401, f"Lần thử {i+1} phải trả về 401"
        assert res.json()["code"] == "INVALID_CREDENTIALS"

    # Lần thử thứ 6 phải trả về 429 TOO_MANY_ATTEMPTS
    res_6th = auth_client.post(
        "/api/auth/login",
        json={"username": "target_user", "password": "SecurePassword123!"},
    )
    assert res_6th.status_code == 429
    data = res_6th.json()
    assert data["code"] == "TOO_MANY_ATTEMPTS"
    assert "Quá nhiều lần thử sai" in data["detail"]


def test_q3_login_error_identical_no_user_enumeration(auth_client):
    """Q3: Lỗi đăng nhập giữa user không tồn tại và sai mật khẩu phải hoàn toàn giống nhau, không lộ user có tồn tại hay không."""
    auth_client.post(
        "/api/auth/setup",
        json={"username": "existing_user", "password": "CorrectPassword123!"},
    )

    # 1. User không tồn tại
    res_non_existent = auth_client.post(
        "/api/auth/login",
        json={"username": "ghost_user_999", "password": "AnyPassword123!"},
    )

    # 2. User tồn tại nhưng sai mật khẩu
    res_wrong_pw = auth_client.post(
        "/api/auth/login",
        json={"username": "existing_user", "password": "WrongPassword123!"},
    )

    assert res_non_existent.status_code == 401
    assert res_wrong_pw.status_code == 401

    data_non_existent = res_non_existent.json()
    data_wrong_pw = res_wrong_pw.json()

    assert data_non_existent["code"] == data_wrong_pw["code"] == "INVALID_CREDENTIALS"
    assert data_non_existent["detail"] == data_wrong_pw["detail"] == "Tên đăng nhập hoặc mật khẩu không chính xác"


def test_q3_token_validation_expired_and_invalid(auth_client):
    """Q3: Token sai, token format hỏng, token hết hạn, token bị thu hồi đều trả về 401 UNAUTHORIZED."""
    setup_res = auth_client.post(
        "/api/auth/setup",
        json={"username": "victim_user", "password": "Password12345!"},
    )
    valid_token = setup_res.json()["token"]

    # 1. Không có header
    assert auth_client.get("/api/auth/me").status_code == 401

    # 2. Header sai định dạng
    assert auth_client.get("/api/auth/me", headers={"Authorization": "Token 12345"}).status_code == 401

    # 3. Token giả / không tồn tại
    assert auth_client.get("/api/auth/me", headers={"Authorization": "Bearer 0123456789abcdef" * 4}).status_code == 401

    # 4. Token hết hạn
    past_date = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    with db_session() as conn:
        conn.execute("UPDATE auth_tokens SET expires_at = ?", (past_date,))

    res_exp = auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {valid_token}"})
    assert res_exp.status_code == 401
    assert res_exp.json()["code"] == "UNAUTHORIZED"

    # 5. Token bị thu hồi (revoked = 1)
    future_date = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
    with db_session() as conn:
        conn.execute("UPDATE auth_tokens SET expires_at = ?, revoked = 1", (future_date,))

    res_revoked = auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {valid_token}"})
    assert res_revoked.status_code == 401
    assert res_revoked.json()["code"] == "UNAUTHORIZED"


def test_q3_change_password_revokes_other_tokens(auth_client):
    """Q3: Đổi mật khẩu thành công phải thu hồi toàn bộ token cũ của các thiết bị khác, giữ nguyên token hiện tại."""
    setup_res = auth_client.post(
        "/api/auth/setup",
        json={"username": "user_devices", "password": "OldPassword123!"},
    )
    token_device_a = setup_res.json()["token"]

    # Đăng nhập thiết bị B
    login_b = auth_client.post(
        "/api/auth/login",
        json={"username": "user_devices", "password": "OldPassword123!", "device_name": "Device B (Phone)"},
    )
    token_device_b = login_b.json()["token"]

    # Đăng nhập thiết bị C
    login_c = auth_client.post(
        "/api/auth/login",
        json={"username": "user_devices", "password": "OldPassword123!", "device_name": "Device C (Tablet)"},
    )
    token_device_c = login_c.json()["token"]

    # Đổi mật khẩu từ Thiết bị A
    change_res = auth_client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token_device_a}"},
        json={"old": "OldPassword123!", "new": "BrandNewPassword456!"},
    )
    assert change_res.status_code == 200
    assert change_res.json()["ok"] is True

    # Thiết bị A (đang thực hiện) vẫn hợp lệ
    assert auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_device_a}"}).status_code == 200

    # Thiết bị B và C phải bị thu hồi ngay lập tức (401)
    res_b = auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_device_b}"})
    assert res_b.status_code == 401
    assert res_b.json()["code"] == "UNAUTHORIZED"

    res_c = auth_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_device_c}"})
    assert res_c.status_code == 401
    assert res_c.json()["code"] == "UNAUTHORIZED"

    # Mật khẩu cũ không đăng nhập được nữa
    res_old_login = auth_client.post(
        "/api/auth/login",
        json={"username": "user_devices", "password": "OldPassword123!"},
    )
    assert res_old_login.status_code == 401

    # Mật khẩu mới đăng nhập thành công
    res_new_login = auth_client.post(
        "/api/auth/login",
        json={"username": "user_devices", "password": "BrandNewPassword456!"},
    )
    assert res_new_login.status_code == 200


def test_q3_xss_in_auth_metadata(auth_client):
    """Q3: XSS payload trong username hoặc device_name không gây lỗi backend và được lưu/trả về đúng định dạng text."""
    xss_username = "user_<script>alert('xss')</script>"
    xss_device = "Chrome <img src=x onerror=alert('pwn')>"

    setup_res = auth_client.post(
        "/api/auth/setup",
        json={"username": xss_username, "password": "Password12345!"},
    )
    assert setup_res.status_code == 200
    assert setup_res.json()["user"]["username"] == xss_username

    login_res = auth_client.post(
        "/api/auth/login",
        json={"username": xss_username, "password": "Password12345!", "device_name": xss_device},
    )
    assert login_res.status_code == 200
    token = login_res.json()["token"]

    devices_res = auth_client.get("/api/auth/devices", headers={"Authorization": f"Bearer {token}"})
    assert devices_res.status_code == 200
    devices = devices_res.json()
    assert any(d["device_name"] == xss_device for d in devices)
