import os

# Tests run a real server: never let it touch the OS keyring.
os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path

import playwright.sync_api
import pytest
import uvicorn

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
sys.path.append(str(ROOT_DIR / "tests/backend"))  # shared helpers; last, because some files have the same name

temp_dir = tempfile.mkdtemp(prefix="moodlearn_e2e_")
os.environ["DATA_DIR"] = temp_dir
os.environ["AI_PROVIDER"] = "offline"

from backend.app.config import DB_PATH
from backend.app.database import get_connection, init_db
from backend.app.main import app

_start_playwright = playwright.sync_api.sync_playwright
_playwright = None


@contextmanager
def _shared_playwright():
    """One Playwright driver for the whole run: starting it took 0.25 s in every test. Browsers stay one per test."""
    global _playwright
    if _playwright is None:
        _playwright = _start_playwright().start()
    yield _playwright


playwright.sync_api.sync_playwright = _shared_playwright  # before the test modules import it


@pytest.fixture(scope="session", autouse=True)
def cleanup_e2e_temp_dir():
    yield
    if _playwright is not None:
        _playwright.stop()
    import shutil
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture(scope="session")
def empty_database():
    if DB_PATH.parent != Path(temp_dir).resolve():
        pytest.exit(f"The tests overwrite their database, and this is not theirs: {DB_PATH}")
    init_db()
    with closing(sqlite3.connect(":memory:")) as empty:
        with closing(get_connection()) as conn:
            conn.backup(empty)
        yield empty


@pytest.fixture(scope="module", autouse=True)
def own_database(empty_database):
    """Every file starts with an empty shared database: which files share a process changes from run to run."""
    with closing(get_connection()) as conn:
        empty_database.backup(conn)


# Definitions: the rule generator makes a question with four choices of twelve of them, and cards after those.
_DEFINITIONS = {
    "Ngăn xếp": "hoạt động theo nguyên tắc vào sau ra trước", "Hàng đợi": "hoạt động theo nguyên tắc vào trước ra trước",
    "Danh sách liên kết": "gồm các nút nối với nhau bằng con trỏ", "Bảng băm": "ánh xạ khóa tới giá trị thông qua hàm băm",
    "Cây nhị phân": "phân cấp trong đó mỗi nút có tối đa hai con", "Đồ thị": "gồm các đỉnh và các cạnh nối chúng",
    "Đống": "dạng cây luôn giữ phần tử nhỏ nhất ở gốc", "Mảng động": "tự tăng kích thước khi thêm phần tử",
    "Tập hợp": "chỉ chứa các phần tử khác nhau", "Từ điển": "lưu các cặp khóa và giá trị",
    "Cây tiền tố": "lưu các từ theo từng chữ cái", "Hàng đợi ưu tiên": "luôn lấy ra phần tử có độ ưu tiên cao nhất",
    "Ma trận": "xếp các phần tử theo hàng và cột", "Danh sách kề": "lưu các đỉnh kề của từng đỉnh",
    "Cây đỏ đen": "tự cân bằng nhờ tô màu các nút",
}


def glossary(*chapters):
    """A Markdown document with these chapters that gives a full lesson."""
    lines = [f"{term} là cấu trúc dữ liệu {what}.\n" for term, what in _DEFINITIONS.items()]
    return "\n".join(f"# {title}\n\n{''.join(lines[i::len(chapters)])}" for i, title in enumerate(chapters))


def free_port():
    """The test files run in several processes: a fixed port would be shared by two servers."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="session")
def live_server():
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.started, "the test server did not start"
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=2.0)


def pick_first_card(page):
    """The flashcard fan comes first when 2+ cards are left; card 1 is the current question."""
    first = page.locator(".fc-fan-card").first
    first.wait_for(state="visible", timeout=5000)
    first.press("Enter")
    page.locator("#flashcardEl").wait_for(state="visible", timeout=5000)


# The stations of Luyện tập start at no size every time the page opens. A forced click does not wait for them, so the test has to.
STATIONS_UP = """() => !document.getElementById('page-path').getAnimations({ subtree: true })
    .some((a) => a.playState === 'running' && a.effect.getTiming().iterations !== Infinity)"""


def answer_quiz(page, index, confidence="sure"):
    page.locator(f"#quizOptions [data-idx='{index}']").click()
    button = page.get_by_role("button", name={"sure": "Chắc chắn", "guess": "Đoán"}[confidence], exact=True)
    feedback = page.locator("#quizFeedback .feedback-box")
    button.or_(feedback).first.wait_for(state="visible", timeout=5000)
    if button.is_visible():
        button.click()
    feedback.wait_for(state="visible", timeout=5000)
