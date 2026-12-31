import os
import shutil
import tempfile
import uuid
from pathlib import Path
import keyring
from keyring.backend import KeyringBackend
import pytest
from fastapi.testclient import TestClient


class InMemoryKeyring(KeyringBackend):
    """Fake in-memory keyring backend so tests never touch the OS keyring."""

    priority = 10

    def __init__(self) -> None:
        super().__init__()
        self._store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self._store:
            raise keyring.errors.PasswordDeleteError("not found")
        del self._store[(service, username)]


FAKE_KEYRING = InMemoryKeyring()
keyring.set_keyring(FAKE_KEYRING)

# Ensure temporary DATA_DIR before importing app
temp_dir = tempfile.mkdtemp(prefix="moodlearn_test_")
os.environ["DATA_DIR"] = temp_dir
os.environ["AI_PROVIDER"] = "offline"
os.environ.setdefault("AI_ENABLED", "1")

import backend.app.config as config
config.DATA_DIR = Path(temp_dir).resolve()
config.UPLOAD_DIR = config.DATA_DIR / "uploads"
config.DB_PATH = config.DATA_DIR / "moodlearn.db"
config.AI_PROVIDER = "offline"
config.DATA_DIR.mkdir(parents=True, exist_ok=True)
config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

import backend.app.database as database
database.DB_PATH = config.DB_PATH

from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.main import app


@pytest.fixture(scope="session", autouse=True)
def cleanup_temp_dir():
    yield
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture(autouse=True)
def restore_fake_keyring():
    keyring.set_keyring(FAKE_KEYRING)
    yield
    keyring.set_keyring(FAKE_KEYRING)


@pytest.fixture
def fake_keyring() -> InMemoryKeyring:
    return FAKE_KEYRING


def _get_or_create_default_token() -> str:
    database.init_db()
    with database.db_session() as conn:
        user = conn.execute("SELECT id FROM users WHERE id = 'user-0'").fetchone()
        if not user:
            conn.execute(
                """
                INSERT OR IGNORE INTO users (id, username, password_hash, created_at)
                VALUES ('user-0', 'default_test_user', ?, datetime('now'))
                """,
                (hash_password("defaultpassword123"),),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session)
                VALUES ('user-0', ?, ?)
                """,
                (config.DAILY_GEN_LIMIT, config.QUESTIONS_PER_SESSION),
            )

        token = generate_token()
        token_hash_val = hash_token(token)
        token_id = str(uuid.uuid4())
        expires_at = get_token_expiration()

        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, 'user-0', ?, 'Test Fixture Client', datetime('now'), ?, 0)
            """,
            (token_id, token_hash_val, expires_at),
        )
        return token


@pytest.fixture
def auth_token() -> str:
    return _get_or_create_default_token()


@pytest.fixture
def auth_headers(auth_token: str) -> dict:
    return {"Authorization": f"Bearer {auth_token}"}


@pytest.fixture
def client(auth_token: str):
    with database.db_session(mode="immediate") as conn:
        conn.execute("UPDATE ai_config SET provider = 'offline' WHERE user_id = 'user-0'")
    with TestClient(app, headers={"Authorization": f"Bearer {auth_token}"}) as c:
        yield c


@pytest.fixture
def unauth_client():
    with TestClient(app) as c:
        yield c


_AI_ONLY_FILES = {
    "test_ai_chunks.py",
    "test_ai_config.py",
    "test_ai_errors.py",
    "test_ai_token_cap.py",
    "test_b10_prefetch.py",
}

_NON_AI_JOB_RETRY_TESTS = {
    "test_no_threading_lock_in_async_ai_modules",
    "test_post_job_retry_owner_404_source_missing",
    "test_background_worker_wake_from_thread_in_asyncio_debug",
}

_AI_ONLY_NODEID_PREFIXES = (
    "test_daylock.py::test_sessions_start_locks_future_and_prefetched_days_and_missing_day_number",
    "test_daylock.py::test_sync_answers_for_locked_days_do_not_unlock",
    "test_generation_p3b.py::test_session_start_and_jobs_dedupe_against_all_stored_questions_and_store_bloom",
    "test_m5_data_and_quota.py::test_question_quota_concurrency_protection",
    "test_m5_data_and_quota.py::test_question_quota_concurrent_threads_race_last_slot",
    "test_m6_jobs_and_worker.py::test_retry_temporary_error_quota_and_network",
    "test_m6_jobs_and_worker.py::test_retry_bad_output",
    "test_m6_jobs_and_worker.py::test_daily_gen_limit_enforced_in_upload_and_prefetch",
    "test_m6_jobs_and_worker.py::test_prefetch_days_ahead_validation_and_processing",
    "test_m6_jobs_and_worker.py::test_prefetch_endpoint_returns_202",
    "test_question_quality.py::test_prompt_stages_from_progress_page_regen_and_estimate",
    "test_question_quality.py::test_crosscheck_payload_all_3_providers_temp0_no_leaks_and_timeouts",
    "test_question_quality.py::test_crosscheck_counts_for_the_file_of_its_questions",
    "test_question_quality.py::test_crosscheck_filtering_right_diff_minus1_missing_duplicate_conflict",
    "test_question_quality.py::test_no_application_question_makes_no_crosscheck_call",
    "test_question_quality.py::test_crosscheck_failure_modes_with_and_without_other_questions",
    "test_question_quality.py::test_job_with_only_apply_questions_crosscheck_failure_follows_c17",
    "test_question_quality.py::test_check_that_says_more_than_the_answers_stores_nothing",
    "test_question_quality.py::test_check_that_refuses_in_its_second_part_stores_nothing",
    "test_question_quality.py::test_check_written_in_several_parts_is_read_whole",
    "test_question_quality.py::test_check_without_connection_counts_as_an_attempt",
    "test_sync.py::test_sync_prefetch_records_change_log",
    "test_validation_errors.py::test_a_refused_secret_is_not_repeated[PUT-/api/ai-config",
    "test_validation_errors.py::test_a_refused_secret_is_not_repeated[POST-/api/ai-config",
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if config.AI_ENABLED:
        return
    skip_ai = pytest.mark.skip(reason="requires AI_ENABLED=1")
    for item in items:
        filename = item.path.name
        test_name = getattr(item, "originalname", item.name)
        if (
            filename in _AI_ONLY_FILES
            or (filename == "test_job_retry.py" and test_name not in _NON_AI_JOB_RETRY_TESTS)
            or any(prefix in item.nodeid for prefix in _AI_ONLY_NODEID_PREFIXES)
        ):
            item.add_marker(skip_ai)
