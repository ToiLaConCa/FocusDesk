import os
import tempfile
from pathlib import Path

# The installed app (CONTRACT C31): one person, no login. Its launcher sets this; it never reads a .env.
DESKTOP = os.getenv("FOCUSDESK_DESKTOP", "").strip() == "1"

if not DESKTOP:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR_FILE_NAME = ".data-dir"
VAULT_MARKER_NAME = ".focusdesk-vault"
DESKTOP_MARKER_NAME = ".focusdesk-desktop"


def _read_data_dir_file(marker_file: Path) -> str:
    """Read the single configured absolute data path from BASE_DIR/.data-dir."""
    if not marker_file.is_file():
        raise RuntimeError(
            f"Tệp cấu hình vault không hợp lệ: {marker_file}"
        )
    lines = [
        line.strip()
        for line in marker_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not lines:
        raise RuntimeError(
            f"Tệp cấu hình đường dẫn vault bị trống: {marker_file}"
        )
    if len(lines) > 1:
        raise RuntimeError(
            f"Tệp cấu hình đường dẫn vault chỉ được chứa đúng 1 dòng không trống "
            f"(tìm thấy {len(lines)} dòng): {marker_file}"
        )
    path_str = lines[0]
    if not Path(path_str).is_absolute():
        raise RuntimeError(
            f"Đường dẫn vault trong {marker_file} phải là đường dẫn tuyệt đối "
            f"(không chấp nhận đường dẫn tương đối): {path_str}"
        )
    return path_str


def _ensure_inside_vault(data_dir: Path, label: str, target_path: Path) -> Path:
    """Verify that a vault subpath resolves inside data_dir."""
    try:
        resolved = target_path.resolve()
    except (OSError, RuntimeError) as exc:
        raise RuntimeError(
            f"Đường dẫn {label} trong vault không hợp lệ ({target_path}): {exc}"
        ) from exc
    if not resolved.is_relative_to(data_dir):
        raise RuntimeError(
            f"Đường dẫn {label} nằm ngoài vault ({resolved} không nằm trong {data_dir}). "
            "Từ chối khởi động để không ghi dữ liệu ngoài vault."
        )
    return resolved


def _check_desktop_dir(base_dir: Path) -> None:
    """The app without a login only opens a folder of its own, never the data of an account with a password."""
    if (base_dir / DATA_DIR_FILE_NAME).exists() or os.getenv("FOCUSDESK_REQUIRE_VAULT", "").strip() == "1":
        raise RuntimeError("Chế độ app máy tính không dùng chung với vault. Từ chối khởi động.")
    raw_path = os.getenv("DATA_DIR", "").strip()
    if not raw_path:
        raise RuntimeError("Chế độ app máy tính cần thư mục dữ liệu riêng (DATA_DIR). Từ chối khởi động.")
    data_dir = Path(raw_path).expanduser().resolve()
    if (data_dir / "moodlearn.db").exists() and not (data_dir / DESKTOP_MARKER_NAME).is_file():
        raise RuntimeError(f"Thư mục {data_dir} đang chứa dữ liệu của bản có đăng nhập. Từ chối khởi động để không đụng vào dữ liệu đó.")


def resolve_data_dir(base_dir: Path = BASE_DIR) -> Path:
    """Resolve DATA_DIR and require a mounted gocryptfs vault when configured."""
    data_dir_file = base_dir / DATA_DIR_FILE_NAME
    has_data_dir_file = data_dir_file.exists() or data_dir_file.is_symlink()
    env_require = os.getenv("FOCUSDESK_REQUIRE_VAULT", "").strip() == "1"
    vault_required = has_data_dir_file or env_require

    file_path_str: str | None = None
    if has_data_dir_file:
        file_path_str = _read_data_dir_file(data_dir_file)

    env_data_dir = os.getenv("DATA_DIR", "").strip()
    if env_data_dir:
        raw_path = env_data_dir
    elif file_path_str is not None:
        raw_path = file_path_str
    else:
        raw_path = str(base_dir / "data")

    data_dir = Path(raw_path).expanduser().resolve()

    if vault_required:
        if not data_dir.exists() or not data_dir.is_dir():
            raise RuntimeError(
                f"Vault chưa được mount: thư mục dữ liệu không tồn tại ({data_dir}). "
                "Vui lòng mở khóa/mount vault trước khi khởi động."
            )
        if not os.path.ismount(str(data_dir)):
            raise RuntimeError(
                f"Vault chưa được mount: {data_dir} chưa phải điểm mount. "
                "Từ chối khởi động để không tạo dữ liệu ngoài vault."
            )
        vault_marker = data_dir / VAULT_MARKER_NAME
        if not vault_marker.is_file():
            raise RuntimeError(
                f"Vault không hợp lệ tại {data_dir}: "
                f"thiếu tệp đánh dấu {vault_marker}. "
                "Vui lòng mount đúng gocryptfs vault."
            )
        _ensure_inside_vault(data_dir, "uploads", data_dir / "uploads")
        _ensure_inside_vault(data_dir, "backups", data_dir / "backups")
        raw_backup_dir = os.getenv("BACKUP_DIR", str(data_dir / "backups"))
        _ensure_inside_vault(data_dir, "BACKUP_DIR", Path(raw_backup_dir))

    return data_dir


if DESKTOP:
    _check_desktop_dir(BASE_DIR)
DATA_DIR = resolve_data_dir(BASE_DIR)
DESKTOP_ROOT = DATA_DIR  # What the person knows as the folder of the app. Its one account has the data (CONTRACT C35).
if DESKTOP:
    from .desktop_home import prepare
    ACCOUNT_DIR = prepare(DESKTOP_ROOT)
    tempfile.tempdir = str(ACCOUNT_DIR / "tmp")  # Parts of documents stay in the folder of their owner.
    DATA_DIR = ACCOUNT_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "moodlearn.db"

DEFAULT_USER_ID = os.getenv("DEFAULT_USER_ID", "user-0")

AI_ENABLED = os.getenv("AI_ENABLED", "").strip().lower() in ("1", "true")
AI_PROVIDER = os.getenv("AI_PROVIDER", "gemini").strip().lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
AI_MAX_CHUNKS = max(1, int(os.getenv("AI_MAX_CHUNKS", "8")))

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip().rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip()

DAILY_GEN_LIMIT = int(os.getenv("DAILY_GEN_LIMIT", "25"))
QUESTIONS_PER_SESSION = int(os.getenv("QUESTIONS_PER_SESSION", "10"))

MAX_SUBJECTS_PER_USER = int(os.getenv("MAX_SUBJECTS_PER_USER", "30"))
MAX_FILES_PER_SUBJECT = int(os.getenv("MAX_FILES_PER_SUBJECT", "50"))
MAX_UPLOAD_MB_PER_USER = int(os.getenv("MAX_UPLOAD_MB_PER_USER", "500"))
MAX_QUESTIONS_PER_USER = int(os.getenv("MAX_QUESTIONS_PER_USER", "20000"))

BACKUP_DIR = ACCOUNT_DIR / "backups" if DESKTOP else Path(os.getenv("BACKUP_DIR", str(DATA_DIR / "backups"))).resolve()

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
if DESKTOP:
    (DESKTOP_ROOT / DESKTOP_MARKER_NAME).touch()
