import hashlib
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import argon2
from fastapi import HTTPException, Request

from . import config
from .database import db_session
from .desktop_home import NO_PASSWORD

ph = argon2.PasswordHasher()


TOKEN_TTL_DAYS = int(os.getenv("TOKEN_TTL_DAYS", "60"))

# In-memory brute-force protection: (client_ip, username) -> list of failure timestamps
_failed_attempts: Dict[Tuple[str, str], List[float]] = {}


class AuthError(HTTPException):
    def __init__(self, status_code: int, code: str, detail: str):
        super().__init__(status_code=status_code, detail={"detail": detail, "code": code})
        self.status_code = status_code
        self.code = code
        self.detail_msg = detail


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(hash_val: str, password: str) -> bool:
    try:
        return ph.verify(hash_val, password)
    except (
        argon2.exceptions.VerifyMismatchError,
        argon2.exceptions.VerificationError,
        argon2.exceptions.InvalidHashError,
    ):
        return False


def validate_password_length(password: str) -> None:
    if len(password) < 10:
        raise AuthError(status_code=400, code="INVALID_PASSWORD", detail="Mật khẩu tối thiểu 10 ký tự")


def check_brute_force(client_ip: str, username: str) -> None:
    now = time.time()
    key = (client_ip, username)
    attempts = [t for t in _failed_attempts.get(key, []) if now - t < 60.0]
    _failed_attempts[key] = attempts
    if len(attempts) >= 5:
        raise AuthError(
            status_code=429,
            code="TOO_MANY_ATTEMPTS",
            detail="Quá nhiều lần thử sai. Vui lòng thử lại sau.",
        )


def record_failed_login(client_ip: str, username: str) -> None:
    now = time.time()
    key = (client_ip, username)
    attempts = [t for t in _failed_attempts.get(key, []) if now - t < 60.0]
    attempts.append(now)
    _failed_attempts[key] = attempts


def clear_failed_logins(client_ip: str, username: str) -> None:
    key = (client_ip, username)
    _failed_attempts.pop(key, None)


def reset_login_attempts() -> None:
    _failed_attempts.clear()


def generate_token() -> str:
    return secrets.token_hex(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_token_expiration() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=TOKEN_TTL_DAYS)).isoformat()


def get_client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


def desktop_user() -> Optional[dict]:
    with db_session() as conn:
        row = conn.execute("SELECT id, username FROM users WHERE password_hash = ?", (NO_PASSWORD,)).fetchone()
    return dict(row) if row else None


async def get_current_user(request: Request) -> dict:
    if config.DESKTOP:
        user = desktop_user()
        if user is None:
            raise AuthError(status_code=401, code="NAME_NEEDED", detail="Hãy cho biết tên của bạn")
        return {**user, "token_id": None}

    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise AuthError(status_code=401, code="UNAUTHORIZED", detail="Yêu cầu đăng nhập")

    token = auth_header[7:].strip()
    if not token:
        raise AuthError(status_code=401, code="UNAUTHORIZED", detail="Yêu cầu đăng nhập")

    token_hash_val = hash_token(token)

    with db_session() as conn:
        row = conn.execute(
            """
            SELECT t.id AS token_id, t.user_id, t.expires_at, t.revoked, u.username
            FROM auth_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token_hash = ?
            """,
            (token_hash_val,),
        ).fetchone()

        if not row:
            raise AuthError(status_code=401, code="UNAUTHORIZED", detail="Yêu cầu đăng nhập")

        if row["revoked"] == 1:
            raise AuthError(status_code=401, code="UNAUTHORIZED", detail="Yêu cầu đăng nhập")

        # Check token expiration
        try:
            exp = datetime.fromisoformat(row["expires_at"])
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < datetime.now(timezone.utc):
                raise AuthError(status_code=401, code="UNAUTHORIZED", detail="Yêu cầu đăng nhập")
        except (ValueError, TypeError):
            raise AuthError(status_code=401, code="UNAUTHORIZED", detail="Yêu cầu đăng nhập")

        # Sliding expiration: renew token expires_at
        new_expires = get_token_expiration()
        conn.execute("UPDATE auth_tokens SET expires_at = ? WHERE id = ?", (new_expires, row["token_id"]))

        return {
            "id": row["user_id"],
            "username": row["username"],
            "token_id": row["token_id"],
        }
