import os
from pathlib import Path
from typing import Any, Dict, Optional
import keyring
from cryptography.fernet import Fernet
from . import config
from .config import DEFAULT_USER_ID

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
KEYRING_SERVICE = "FocusDesk"
KEYRING_USERNAME = "fernet_master_key"


def _ensure_secret_mode(secret_path: Path) -> None:
    try:
        os.chmod(secret_path, 0o600)
    except OSError:
        pass


def _write_secret_file(secret_path: Path, key_bytes: bytes) -> None:
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(secret_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, key_bytes)
    finally:
        os.close(fd)
    _ensure_secret_mode(secret_path)


def _read_keyring_key() -> Optional[str]:
    try:
        val = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
    except Exception:
        return None
    return val.strip() if isinstance(val, str) and val.strip() else None


def _store_and_verify_keyring_key(key_str: str) -> bool:
    try:
        keyring.set_password(KEYRING_SERVICE, KEYRING_USERNAME, key_str)
        readback = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
    except Exception:
        return False
    return isinstance(readback, str) and readback.strip() == key_str


def get_fernet() -> Fernet:
    secret_path = config.DATA_DIR / ".secret"
    if secret_path.exists():
        file_key = secret_path.read_bytes().strip().decode("utf-8")
        existing_kr = _read_keyring_key()
        if existing_kr == file_key or (existing_kr is None and _store_and_verify_keyring_key(file_key)):
            try:
                secret_path.unlink()
            except OSError:
                _ensure_secret_mode(secret_path)
        else:
            _ensure_secret_mode(secret_path)
        return Fernet(file_key.encode("ascii"))

    kr_key = _read_keyring_key()
    if kr_key is not None:
        try:
            return Fernet(kr_key.encode("ascii"))
        except Exception:
            pass

    new_key = Fernet.generate_key().decode("ascii")
    if not _store_and_verify_keyring_key(new_key):
        _write_secret_file(secret_path, new_key.encode("ascii"))
    return Fernet(new_key.encode("ascii"))


def encrypt_secret(plain: str) -> str:
    if not plain:
        return ""
    f = get_fernet()
    return f.encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt_secret(cipher_text: str) -> str:
    if not cipher_text:
        return ""
    try:
        f = get_fernet()
        return f.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
    except Exception:
        return ""


def get_active_ai_config(conn, user_id: str = DEFAULT_USER_ID) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM ai_config WHERE user_id = ?", (user_id,)
    ).fetchone()

    env_provider = os.getenv("AI_PROVIDER", "gemini").strip().lower()
    if row:
        provider = row["provider"] or env_provider
        model = row["model"]
        base_url = row["base_url"]
        encrypted_key = row["encrypted_key"]
        api_key = decrypt_secret(encrypted_key) if encrypted_key else ""
    else:
        provider = env_provider
        model = None
        base_url = None
        api_key = ""
        # Fallback to environment variables only when not configured in DB
        if provider == "gemini":
            api_key = os.getenv("GEMINI_API_KEY", "").strip()
        elif provider == "openai":
            api_key = os.getenv("OPENAI_API_KEY", "").strip()

    if not model:
        if provider == "gemini":
            model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        elif provider == "openai":
            model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
        elif provider == "ollama":
            model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip()
        else:
            model = "offline"

    if not base_url:
        if provider == "openai":
            base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
        elif provider == "ollama":
            base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip().rstrip("/")

    return {
        "provider": provider,
        "model": model,
        "base_url": base_url,
        "api_key": api_key,
    }


def format_ai_config_response(cfg: Dict[str, Any]) -> Dict[str, Any]:
    key = cfg.get("api_key") or ""
    has_key = bool(key)
    if has_key:
        key_hint = f"…{key[-4:]}" if len(key) >= 4 else "…****"
    else:
        key_hint = None

    return {
        "provider": cfg.get("provider", "gemini"),
        "model": cfg.get("model", DEFAULT_GEMINI_MODEL),
        "base_url": cfg.get("base_url"),
        "has_key": has_key,
        "key_hint": key_hint,
        "providers": ["gemini", "openai", "ollama", "offline"],
    }
