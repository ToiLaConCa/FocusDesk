"""Tests for le-m3b-guard-lock (CONTRACT C17): lock, recording table, retries, truncation, thinking, job retry & prefetch block, breaker & TCP check."""

import asyncio
import hashlib
import inspect
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend.app import ai_guard, ai_service, config, database, jobs
from backend.app.auth import generate_token, get_token_expiration, hash_token
from backend.app.database import db_session
from backend.app.main import app


@pytest.fixture
def isolated_c17_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ai_guard.reset_breakers()
    ai_guard.reset_ollama_think_cache()
    db_path = tmp_path / "c17.db"
    backup_dir = tmp_path / "backups"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(jobs, "UPLOAD_DIR", upload_dir)
    database.init_db()
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-0', 'alice', 'h0')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-1', 'bob', 'h1')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-0', 50, 10)"
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-1', 50, 10)"
        )
    return db_path


def _auth_header_for(user_id: str) -> dict[str, str]:
    token = generate_token()
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'C17Test', datetime('now'), ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
    return {"Authorization": f"Bearer {token}"}


def _seed_subject_with_chunks(
    user_id: str = "user-0",
    name: str = "Mạng máy tính",
    chunk_count: int = 2,
    doc_name: str = "net.txt",
) -> tuple[int, int, list[dict[str, Any]]]:
    with db_session(mode="immediate") as conn:
        subj_cur = conn.execute(
            "INSERT INTO subjects (user_id, name) VALUES (?, ?)",
            (user_id, name),
        )
        subj_id = int(subj_cur.lastrowid)
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, ?, ?, 'txt', 1000, ?)
            """,
            (user_id, subj_id, doc_name, f"/tmp/{doc_name}", chunk_count),
        )
        doc_id = int(doc_cur.lastrowid)
        chunks: list[dict[str, Any]] = []
        for idx in range(chunk_count):
            text = (
                f"Đoạn kiến thức số {idx}: Giao thức TCP và UDP truyền gói tin qua tầng giao vận mạng máy tính."
            )
            c_cur = conn.execute(
                """
                INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
                VALUES (?, ?, ?, ?, 'Chương 1', ?, ?)
                """,
                (user_id, subj_id, doc_id, idx, f"Mục {idx}", text),
            )
            chunks.append(
                {
                    "id": int(c_cur.lastrowid),
                    "chapter": "Chương 1",
                    "heading": f"Mục {idx}",
                    "content": text,
                }
            )
        return subj_id, doc_id, chunks


def _valid_questions_json(chunk_id: int, count: int = 1, prefix: str = "Câu") -> str:
    items = []
    for i in range(count):
        items.append(
            {
                "chunk_id": chunk_id,
                "question": f"{prefix} hỏi số {i + 1} về giao thức mạng là gì?",
                "options": ["TCP", "UDP", "IP", "ICMP"],
                "correct_index": i % 4,
                "explanation": "Giải thích theo tài liệu nguồn.",
                "why_wrong": [
                    "" if opt_i == (i % 4) else f"Lý do sai {opt_i}."
                    for opt_i in range(4)
                ],
                "flashcard_front": f"Mặt trước {i + 1}",
                "flashcard_back": f"Mặt sau {i + 1}",
                "source_excerpt": "Giao thức TCP và UDP truyền gói tin qua tầng giao vận",
                "bloom": "understand" if i % 2 == 0 else "remember",
            }
        )
    return json.dumps(items, ensure_ascii=False)


def _patch_mock_transport(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    real_async_client = httpx.AsyncClient

    def _factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        if "transport" not in kwargs:
            kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(ai_service.httpx, "AsyncClient", _factory)


def _patch_tcp_ok(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    calls: list[tuple[str, int]] = []

    async def fake_tcp(host: str, port: int, timeout: float = 2.0) -> bool:
        calls.append((host, port))
        return True

    monkeypatch.setattr(ai_guard, "check_tcp_connectivity", fake_tcp)
    return calls


# ---------------------------------------------------------------------------
# 1. Single asyncio.Lock, non-blocking /api/health, 5s AI_BUSY, jobs wait
# ---------------------------------------------------------------------------


def test_no_threading_lock_in_async_ai_modules() -> None:
    for mod in (ai_guard, ai_service, jobs):
        src = inspect.getsource(mod)
        assert "threading.Lock" not in src
        assert "threading.RLock" not in src


@pytest.mark.anyio
async def test_hanging_ai_call_allows_health_within_1s_and_ai_busy_vs_job_waits(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ai_guard.INTERACTIVE_LOCK_TIMEOUT == 5.0
    monkeypatch.setattr(ai_guard, "INTERACTIVE_LOCK_TIMEOUT", 0.08)
    _patch_tcp_ok(monkeypatch)

    headers = _auth_header_for("user-0")
    subj_id, _, chunks = _seed_subject_with_chunks("user-0", "Hệ điều hành", 2)
    subj2_id, _, _ = _seed_subject_with_chunks("user-0", "Cấu trúc dữ liệu", 2, doc_name="dsa.txt")
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO ai_config (user_id, provider, model, encrypted_key) VALUES ('user-0', 'gemini', 'gemini-3.5-flash-lite', '')",
        )
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")

    started = asyncio.Event()
    release = asyncio.Event()
    call_seq = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_seq
        call_seq += 1
        if call_seq == 1:
            started.set()
            await release.wait()
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": _valid_questions_json(chunks[0]["id"], 1, f"C{call_seq}")}]}}],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 20, "totalTokenCount": 70},
            },
        )

    _patch_mock_transport(monkeypatch, handler)

    # Create a prefetch job that will wait for the lock (not fail with AI_BUSY)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
        pf_res = await async_client.post(
            f"/api/subjects/{subj_id}/prefetch",
            headers=headers,
            json={"days_ahead": 1},
        )
        assert pf_res.status_code == 202
        job_id = pf_res.json()["job_id"]

        # Patch get_active_ai_config to return fake key cleanly
        monkeypatch.setattr(
            "backend.app.main.get_active_ai_config",
            lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key", "base_url": None},
        )
        monkeypatch.setattr(
            "backend.app.ai_config.get_active_ai_config",
            lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key", "base_url": None},
        )

        # 1. Start hanging AI call on this event loop
        session_task = asyncio.create_task(
            async_client.post(f"/api/subjects/{subj_id}/sessions/start", headers=headers, json={"count": 1})
        )
        await asyncio.wait_for(started.wait(), timeout=2.0)

        # 2. GET /api/health answers within 1s on the same event loop
        t0 = time.monotonic()
        health_res = await async_client.get("/api/health")
        elapsed = time.monotonic() - t0
        assert health_res.status_code == 200
        assert health_res.json()["ok"] is True
        assert elapsed < 1.0

        # 3. Second interactive test_connection times out with AI_BUSY
        busy_test_res = await async_client.post(
            "/api/ai-config/test",
            headers=headers,
            json={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key"},
        )
        assert busy_test_res.status_code == 200
        assert busy_test_res.json()["ok"] is False
        assert busy_test_res.json()["code"] == "AI_BUSY"

        # 4. Second interactive session start on another subject also gets AI_BUSY + offline fallback
        busy_sess_res = await async_client.post(
            f"/api/subjects/{subj2_id}/sessions/start",
            headers=headers,
            json={"count": 1},
        )
        assert busy_sess_res.status_code == 200
        assert busy_sess_res.json()["ai_error"]["code"] == "AI_BUSY"
        assert busy_sess_res.json()["ai_source"] == "offline-fallback"

        # Launch job waiting for the lock before releasing the hanging call
        job_task = asyncio.create_task(jobs.execute_job(job_id))
        await asyncio.sleep(0.05)
        assert not job_task.done()

        # Release the hanging call -> both hanging session and waiting job complete!
        release.set()
        sess_res = await session_task
        assert sess_res.status_code == 200
        job_ok = await job_task
        assert job_ok is True
        job_detail = (await async_client.get(f"/api/jobs/{job_id}", headers=headers)).json()
        assert job_detail["status"] == "ready"
        assert call_seq == 2


# ---------------------------------------------------------------------------
# 2. C17 Recording table (one test per row)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("case_name", "status_code", "body", "exc_factory", "provider", "is_test_conn", "expected_rows", "expected_estimated", "expected_code"),
    [
        (
            "response_with_usage_valid",
            200,
            {"candidates": [{"content": {"parts": [{"text": "PLACEHOLDER"}]}}], "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 10, "totalTokenCount": 50}},
            None,
            "gemini",
            False,
            1,
            0,
            None,
        ),
        (
            "response_with_usage_corrupt_reply",
            200,
            {"candidates": [{"content": {"parts": [{"text": "not json"}]}}], "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 10, "totalTokenCount": 50}},
            None,
            "gemini",
            False,
            1,
            0,
            "BAD_OUTPUT",
        ),
        (
            "connect_error_not_recorded",
            None,
            None,
            lambda req: httpx.ConnectError("refused", request=req),
            "gemini",
            False,
            0,
            None,
            "NETWORK",
        ),
        (
            "connect_timeout_not_recorded",
            None,
            None,
            lambda req: httpx.ConnectTimeout("timeout", request=req),
            "gemini",
            False,
            0,
            None,
            "NETWORK",
        ),
        (
            "pool_timeout_not_recorded",
            None,
            None,
            lambda req: httpx.PoolTimeout("pool", request=req),
            "gemini",
            False,
            0,
            None,
            "NETWORK",
        ),
        (
            "unsupported_protocol_not_recorded",
            None,
            None,
            lambda req: httpx.UnsupportedProtocol("proto", request=req),
            "gemini",
            False,
            0,
            None,
            "NETWORK",
        ),
        (
            "auth_401_not_recorded",
            401,
            {"usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15}},
            None,
            "gemini",
            False,
            0,
            None,
            "AUTH",
        ),
        (
            "quota_429_not_recorded",
            429,
            {"usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15}},
            None,
            "gemini",
            False,
            0,
            None,
            "QUOTA",
        ),
        (
            "ollama_test_connection_not_recorded",
            200,
            {"models": []},
            None,
            "ollama",
            True,
            0,
            None,
            None,
        ),
        (
            "read_timeout_estimated",
            None,
            None,
            lambda req: httpx.ReadTimeout("read timeout", request=req),
            "gemini",
            False,
            1,
            1,
            "NETWORK",
        ),
        (
            "write_timeout_estimated",
            None,
            None,
            lambda req: httpx.WriteTimeout("write timeout", request=req),
            "gemini",
            False,
            1,
            1,
            "NETWORK",
        ),
        (
            "read_error_estimated",
            None,
            None,
            lambda req: httpx.ReadError("read err", request=req),
            "gemini",
            False,
            1,
            1,
            "NETWORK",
        ),
        (
            "write_error_estimated",
            None,
            None,
            lambda req: httpx.WriteError("write err", request=req),
            "gemini",
            False,
            1,
            1,
            "NETWORK",
        ),
        (
            "remote_protocol_error_estimated",
            None,
            None,
            lambda req: httpx.RemoteProtocolError("remote proto", request=req),
            "gemini",
            False,
            1,
            1,
            "NETWORK",
        ),
        (
            "response_missing_usage_estimated",
            200,
            {"candidates": [{"content": {"parts": [{"text": "PLACEHOLDER"}]}}]},
            None,
            "gemini",
            False,
            1,
            1,
            None,
        ),
    ],
)
async def test_c17_recording_table_rows(
    isolated_c17_db: Path,
    monkeypatch: pytest.MonkeyPatch,
    case_name: str,
    status_code: int | None,
    body: dict[str, Any] | None,
    exc_factory: Any,
    provider: str,
    is_test_conn: bool,
    expected_rows: int,
    expected_estimated: int | None,
    expected_code: str | None,
) -> None:
    _, _, chunks = _seed_subject_with_chunks("user-0", f"Subj-{case_name}", 1)
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if exc_factory is not None:
            raise exc_factory(request)
        payload = json.loads(json.dumps(body))
        if (
            isinstance(payload, dict)
            and "candidates" in payload
            and payload["candidates"]
            and payload["candidates"][0]["content"]["parts"][0]["text"] == "PLACEHOLDER"
        ):
            payload["candidates"][0]["content"]["parts"][0]["text"] = _valid_questions_json(chunks[0]["id"], 1)
        return httpx.Response(status_code or 200, json=payload)

    _patch_mock_transport(monkeypatch, handler)

    if is_test_conn:
        res = await ai_service.test_ai_connection(
            provider=provider,
            model="qwen2.5:7b",
            base_url="http://localhost:11434",
            today="2026-12-15",
        )
        assert res["ok"] is True
        err_code = None
    else:
        _, _, err = await ai_service.generate_questions_from_chunks(
            subject_name="DSA",
            chunks=chunks,
            count=1,
            ai_config={"provider": provider, "model": "gemini-3.5-flash-lite", "api_key": "fake"},
            today="2026-12-15",
        )
        err_code = err["code"] if err else None

    assert call_count == 1
    assert err_code == expected_code

    with db_session() as conn:
        rows = conn.execute("SELECT input_tokens, output_tokens, estimated FROM ai_usage").fetchall()
    assert len(rows) == expected_rows
    if expected_rows == 1:
        assert rows[0]["estimated"] == expected_estimated
        if expected_estimated == 0:
            assert (rows[0]["input_tokens"], rows[0]["output_tokens"]) == (40, 10)
        else:
            assert rows[0]["input_tokens"] + rows[0]["output_tokens"] > 0


# ---------------------------------------------------------------------------
# 3. After-send errors: at most 1 retry per job
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_after_send_error_at_most_one_retry_per_job(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_tcp_ok(monkeypatch)
    subj_id, _, _chunks = _seed_subject_with_chunks("user-0", "AfterSend", 2)
    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key", "base_url": None},
    )

    provider_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        raise httpx.ReadTimeout("slow upstream", request=request)

    _patch_mock_transport(monkeypatch, handler)

    job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_1",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )

    # Initial attempt -> schedules 1 retry
    await jobs.execute_job(job_id)
    assert provider_calls == 1
    job1 = jobs.get_job_by_id(job_id, "user-0")
    assert job1 is not None and job1["status"] == "received"
    assert job1["error"]["code"] == "NETWORK"

    # Make it due now and run retry -> fails permanently (max 1 retry per job = 2 total calls)
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = datetime('now', '-5 seconds') WHERE id = ?", (job_id,))
    ran = await jobs.process_next_job()
    assert ran is True
    assert provider_calls == 2

    job2 = jobs.get_job_by_id(job_id, "user-0")
    assert job2 is not None and job2["status"] == "failed"
    assert job2["error"]["code"] == "NETWORK"

    # No more automatic retries
    assert await jobs.process_next_job() is False
    assert provider_calls == 2

    # Both sent calls recorded in ai_usage
    with db_session() as conn:
        usage_rows = conn.execute("SELECT estimated FROM ai_usage WHERE job_id = ?", (job_id,)).fetchall()
    assert len(usage_rows) == 2
    assert all(r["estimated"] == 1 for r in usage_rows)


# ---------------------------------------------------------------------------
# 4. Truncated reply: 1 regeneration with max(1, n//3), still truncated -> TRUNCATED
# ---------------------------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("provider", "model", "base_url", "trunc_payload_fn"),
    [
        (
            "gemini",
            "gemini-3.5-flash-lite",
            None,
            lambda text, tok_in, tok_out: {
                "candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": text}]}}],
                "usageMetadata": {"promptTokenCount": tok_in, "candidatesTokenCount": tok_out, "totalTokenCount": tok_in + tok_out},
            },
        ),
        (
            "openai",
            "gpt-4o-mini",
            "https://api.openai.com/v1",
            lambda text, tok_in, tok_out: {
                "choices": [{"finish_reason": "length", "message": {"content": text}}],
                "usage": {"prompt_tokens": tok_in, "completion_tokens": tok_out, "total_tokens": tok_in + tok_out},
            },
        ),
        (
            "ollama",
            "qwen2.5:7b",
            "http://localhost:11434",
            lambda text, tok_in, tok_out: {
                "done_reason": "length",
                "message": {"content": text},
                "prompt_eval_count": tok_in,
                "eval_count": tok_out,
            },
        ),
    ],
)
async def test_truncated_reply_regenerates_once_with_third_and_fails_truncated(
    isolated_c17_db: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    model: str,
    base_url: str | None,
    trunc_payload_fn: Any,
) -> None:
    _patch_tcp_ok(monkeypatch)
    subj_id, _, chunks = _seed_subject_with_chunks("user-0", f"Trunc-{provider}", 2)
    ai_cfg = {"provider": provider, "model": model, "base_url": base_url or "", "api_key": "fake-key"}
    monkeypatch.setattr("backend.app.ai_config.get_active_ai_config", lambda conn, uid="user-0": ai_cfg)

    prompts_seen: list[str] = []
    mode = "recover"

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if provider == "gemini":
            prompts_seen.append(body["contents"][0]["parts"][0]["text"])
        else:
            prompts_seen.append(body["messages"][-1]["content"])

        if mode == "recover" and len(prompts_seen) == 2:
            valid = _valid_questions_json(chunks[0]["id"], 2)
            if provider == "gemini":
                return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": valid}]}}], "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10, "totalTokenCount": 30}})
            if provider == "openai":
                return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": valid}}], "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}})
            return httpx.Response(200, json={"done_reason": "stop", "message": {"content": valid}, "prompt_eval_count": 20, "eval_count": 10})

        return httpx.Response(200, json=trunc_payload_fn('[{"chunk_id": 1, "question": "cut...', 30, 15))

    _patch_mock_transport(monkeypatch, handler)

    # Case A: truncated on call 1 (n=6), succeeds on regen call 2 (count=2 = max(1, 6//3))
    items, source, err = await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 6, ai_config=ai_cfg, today="2026-12-15"
    )
    assert err is None
    assert source == f"{provider}:{model}"
    assert len(items) == 2
    assert len(prompts_seen) == 2
    assert "Số lượng câu cần tạo: 6" in prompts_seen[0]
    assert "Số lượng câu cần tạo: 2" in prompts_seen[1]

    # Case B: still truncated on regen -> session gets ai_error TRUNCATED
    prompts_seen.clear()
    mode = "still_truncated"
    items_s, source_s, err_s = await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 3, ai_config=ai_cfg, today="2026-12-15"
    )
    assert len(prompts_seen) == 2
    assert "Số lượng câu cần tạo: 1" in prompts_seen[1]  # max(1, 3 // 3) == 1
    assert source_s == "offline-fallback"
    assert err_s is not None and err_s["code"] == "TRUNCATED"
    assert len(items_s) >= 1

    # Case C: job gets failed TRUNCATED with NO automatic retry
    prompts_seen.clear()
    job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_1",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )
    await jobs.execute_job(job_id)
    assert len(prompts_seen) == 2
    job_data = jobs.get_job_by_id(job_id, "user-0")
    assert job_data is not None
    assert job_data["status"] == "failed"
    assert job_data["error"]["code"] == "TRUNCATED"
    assert job_data["error"]["detail"]
    assert await jobs.process_next_job() is False


# ---------------------------------------------------------------------------
# 5. Thinking and output-limit params exact C17 table + Ollama think rejection
# ---------------------------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("provider", "model", "base_url", "expected_check"),
    [
        ("gemini", "gemini-3.6-flash", None, ("gemini_level", "MINIMAL")),
        ("gemini", "gemini-3.5-flash-lite", None, ("gemini_level", "MINIMAL")),
        ("gemini", "gemini-3.1-flash-lite", None, ("gemini_level", "MINIMAL")),
        ("gemini", "gemini-3-flash-preview", None, ("gemini_level", "MINIMAL")),
        ("gemini", "gemini-3.8-flash", None, ("gemini_level", "LOW")),
        ("gemini", "gemini-3.1-pro-preview", None, ("gemini_level", "LOW")),
        ("gemini", "gemini-3-pro-preview", None, ("gemini_level", "LOW")),
        ("gemini", "gemini-4-carbon", None, ("gemini_level", "LOW")),
        ("gemini", "gemini-4-argon", None, ("gemini_level", "LOW")),
        ("gemini", "gemini-4-neon", None, ("gemini_level", "LOW")),
        ("gemini", "gemini-4-hydrogen", None, ("gemini_level", "LOW")),
        ("gemini", "gemini-2.5-flash-lite", None, ("gemini_budget", 0)),
        ("gemini", "gemini-2.5-flash", None, ("gemini_none", None)),
        ("openai", "gpt-5.5", "https://api.openai.com/v1", ("openai_official", "none")),
        ("openai", "gpt-6-sol", "https://api.openai.com/v1", ("openai_official", "none")),
        ("openai", "gpt-6.1-sol", "https://api.openai.com/v1", ("openai_official", "low")),
        ("openai", "gpt-6.3-astra", "https://api.openai.com/v1", ("openai_official", "low")),
        ("openai", "gpt-4o-mini", "https://api.openai.com/v1", ("openai_official", None)),
        ("openai", "gpt-6.3-astra", "https://openrouter.ai/api/v1", ("openai_compat", None)),
        ("openai", "gpt-5.5", "https://openrouter.ai/api/v1", ("openai_compat", None)),
        ("ollama", "qwen2.5:7b", "http://localhost:11434", ("ollama", False)),
        ("ollama", "llama3.2:3b", "http://localhost:11434", ("ollama", False)),
    ],
)
async def test_c17_thinking_and_output_limit_params_per_row(
    isolated_c17_db: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    model: str,
    base_url: str | None,
    expected_check: tuple[str, Any],
) -> None:
    _, _, chunks = _seed_subject_with_chunks("user-0", f"Think-{model}", 1)
    captured: dict[str, Any] = {}
    valid_json = _valid_questions_json(chunks[0]["id"], 1)

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content.decode("utf-8")))
        if provider == "gemini":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": valid_json}]}}]})
        if provider == "openai":
            return httpx.Response(200, json={"choices": [{"message": {"content": valid_json}}]})
        return httpx.Response(200, json={"message": {"content": valid_json}})

    _patch_mock_transport(monkeypatch, handler)

    _, _, err = await ai_service.generate_questions_from_chunks(
        "DSA",
        chunks,
        1,
        ai_config={"provider": provider, "model": model, "base_url": base_url or "", "api_key": "fake"},
        today="2026-12-15",
    )
    assert err is None

    kind, val = expected_check
    if kind == "gemini_level":
        assert captured["generationConfig"]["maxOutputTokens"] == 6144
        assert captured["generationConfig"]["thinkingConfig"] == {"thinkingLevel": val}
    elif kind == "gemini_budget":
        assert captured["generationConfig"]["maxOutputTokens"] == 6144
        assert captured["generationConfig"]["thinkingConfig"] == {"thinkingBudget": val}
    elif kind == "gemini_none":
        assert captured["generationConfig"]["maxOutputTokens"] == 6144
        assert "thinkingConfig" not in captured["generationConfig"]
    elif kind == "openai_official":
        assert captured["max_completion_tokens"] == 6144
        assert "max_tokens" not in captured
        if val is None:
            assert "reasoning_effort" not in captured
        else:
            assert captured["reasoning_effort"] == val
    elif kind == "openai_compat":
        assert captured["max_tokens"] == 6144
        assert "max_completion_tokens" not in captured
        assert "reasoning_effort" not in captured
    else:
        assert captured["think"] is False
        assert captured["options"]["num_predict"] == 6144


@pytest.mark.anyio
async def test_ollama_rejects_think_resends_and_remembers_per_base_url(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, chunks = _seed_subject_with_chunks("user-0", "OllamaThink", 1)
    valid_json = _valid_questions_json(chunks[0]["id"], 1)
    requests_seen: list[tuple[str, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        url = str(request.url)
        requests_seen.append((url, body))
        if "ollama-a" in url and "think" in body:
            return httpx.Response(400, json={"error": "unknown field 'think' for this model"})
        return httpx.Response(
            200,
            json={"message": {"content": valid_json}, "prompt_eval_count": 30, "eval_count": 15},
        )

    _patch_mock_transport(monkeypatch, handler)

    # First call to ollama-a: sends think=false, gets 400 mentioning think, resends immediately without think
    items1, src1, err1 = await ai_service.generate_questions_from_chunks(
        "DSA",
        chunks,
        1,
        ai_config={"provider": "ollama", "model": "qwen2.5:7b", "base_url": "http://ollama-a.invalid:11434"},
        today="2026-12-15",
    )
    assert err1 is None and src1 == "ollama:qwen2.5:7b" and len(items1) == 1
    assert len(requests_seen) == 2
    assert requests_seen[0][1]["think"] is False
    assert "think" not in requests_seen[1][1]
    assert ai_guard.is_breaker_open(ai_guard.resolve_host_key("ollama", "http://ollama-a.invalid:11434")) is None

    # Second call to ollama-a: remembers base_url, sends NO think at all (1 request)
    items2, _, err2 = await ai_service.generate_questions_from_chunks(
        "DSA",
        chunks,
        1,
        ai_config={"provider": "ollama", "model": "qwen2.5:7b", "base_url": "http://ollama-a.invalid:11434"},
        today="2026-12-15",
    )
    assert err2 is None and len(items2) == 1
    assert len(requests_seen) == 3
    assert "think" not in requests_seen[2][1]

    # Call to different base_url ollama-b: still sends think=false
    items3, _, err3 = await ai_service.generate_questions_from_chunks(
        "DSA",
        chunks,
        1,
        ai_config={"provider": "ollama", "model": "qwen2.5:7b", "base_url": "http://ollama-b.invalid:11434"},
        today="2026-12-15",
    )
    assert err3 is None and len(items3) == 1
    assert len(requests_seen) == 4
    assert requests_seen[3][1]["think"] is False

    # Rejected 400 did NOT record an ai_usage row: 3 successful calls -> 3 rows
    with db_session() as conn:
        usage_rows = conn.execute("SELECT input_tokens, output_tokens FROM ai_usage").fetchall()
    assert len(usage_rows) == 3


# ---------------------------------------------------------------------------
# 6. POST /api/jobs/{id}/retry, idempotency, worker claim, token accounting
# ---------------------------------------------------------------------------


def test_post_job_retry_owner_404_source_missing(
    isolated_c17_db: Path, tmp_path: Path
) -> None:
    headers_a = _auth_header_for("user-0")
    headers_b = _auth_header_for("user-1")
    subj_id, _, _ = _seed_subject_with_chunks("user-0", "RetryAPI", 1)

    src_file = tmp_path / "doc.txt"
    src_file.write_text("Nội dung hợp lệ để thử lại job upload.", encoding="utf-8")

    # Failed upload with existing file -> 200 resets to received, attempts=0, clears error
    upload_job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="upload",
        filename="doc.txt",
        stored_path=str(src_file),
        upload_id=str(uuid.uuid4()),
        sha256_hash=hashlib.sha256(b"x").hexdigest(),
    )
    with db_session(mode="immediate") as conn:
        conn.execute(
            "UPDATE jobs SET status = 'failed', attempts = 2, error_code = 'NETWORK', error_detail = 'Err' WHERE id = ?",
            (upload_job_id,),
        )

    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        # Other user -> 404
        res_other = client.post(f"/api/jobs/{upload_job_id}/retry", headers=headers_b)
        assert res_other.status_code == 404

        # Nonexistent job -> 404
        res_missing = client.post("/api/jobs/nonexistent-id/retry", headers=headers_a)
        assert res_missing.status_code == 404

        # Owner retries -> 200
        res_ok = client.post(f"/api/jobs/{upload_job_id}/retry", headers=headers_a)
        assert res_ok.status_code == 200
        body = res_ok.json()
        assert body["id"] == upload_job_id
        assert body["status"] == "received"
        assert body["error"] is None
        with db_session() as conn:
            row = conn.execute("SELECT attempts, error_code, error_detail FROM jobs WHERE id = ?", (upload_job_id,)).fetchone()
        assert row["attempts"] == 0
        assert row["error_code"] is None
        assert row["error_detail"] is None

        # The worker of the app has taken the job: it must have let go before the job is called failed again.
        deadline = time.monotonic() + 10
        while client.get(f"/api/jobs/{upload_job_id}", headers=headers_a).json()["status"] not in ("ready", "failed"):
            assert time.monotonic() < deadline
            time.sleep(0.02)

        # Failed upload with missing source file -> 409 SOURCE_MISSING
        src_file.unlink(missing_ok=True)
        with db_session(mode="immediate") as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', error_code = 'NETWORK' WHERE id = ?",
                (upload_job_id,),
            )
        res_src_missing = client.post(f"/api/jobs/{upload_job_id}/retry", headers=headers_a)
        assert res_src_missing.status_code == 409
        assert res_src_missing.json()["code"] == "SOURCE_MISSING"

        # Failed prefetch (no source file) -> 200
        pf_job_id, _, _ = jobs.create_job_record(
            user_id="user-0",
            subject_id=subj_id,
            job_type="prefetch",
            filename="prefetch_1",
            stored_path="1",
            upload_id=str(uuid.uuid4()),
        )
        with db_session(mode="immediate") as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', attempts = 3, error_code = 'BAD_OUTPUT', error_detail = 'Bad' WHERE id = ?",
                (pf_job_id,),
            )
        res_pf = client.post(f"/api/jobs/{pf_job_id}/retry", headers=headers_a)
        assert res_pf.status_code == 200
        assert res_pf.json()["status"] == "received"
        assert res_pf.json()["error"] is None


@pytest.mark.anyio
async def test_job_retry_idempotency_worker_claim_and_un_deduped_tokens(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_tcp_ok(monkeypatch)
    headers = _auth_header_for("user-0")
    subj_id, _, chunks = _seed_subject_with_chunks("user-0", "Idemp", 2)
    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key", "base_url": None},
    )

    provider_calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        await asyncio.sleep(0.02)
        if provider_calls <= 2:
            return httpx.Response(
                500,
                json={"usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15}},
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": _valid_questions_json(chunks[0]["id"], 1)}]}}],
                "usageMetadata": {"promptTokenCount": 25, "candidatesTokenCount": 15, "totalTokenCount": 40},
            },
        )

    _patch_mock_transport(monkeypatch, handler)

    pf_job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_1",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )

    # First run + automatic retry both fail 500 -> failed with 2 ai_usage rows
    await jobs.execute_job(pf_job_id)
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = datetime('now', '-5 seconds') WHERE id = ?", (pf_job_id,))
    await jobs.process_next_job()
    assert provider_calls == 2
    assert jobs.get_job_by_id(pf_job_id, "user-0")["status"] == "failed"

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        # Press while running/received -> 200 unchanged, no AI call
        with db_session(mode="immediate") as conn:
            conn.execute("UPDATE jobs SET status = 'generating' WHERE id = ?", (pf_job_id,))
        r_running = await ac.post(f"/api/jobs/{pf_job_id}/retry", headers=headers)
        assert r_running.status_code == 200
        assert r_running.json()["status"] == "generating"
        assert provider_calls == 2

        # Restore failed and fire 2 concurrent retry presses -> both 200, same job, runs once
        with db_session(mode="immediate") as conn:
            conn.execute("UPDATE jobs SET status = 'failed' WHERE id = ?", (pf_job_id,))
        r1, r2 = await asyncio.gather(
            ac.post(f"/api/jobs/{pf_job_id}/retry", headers=headers),
            ac.post(f"/api/jobs/{pf_job_id}/retry", headers=headers),
        )
        assert r1.status_code == 200 and r2.status_code == 200
        assert r1.json()["id"] == pf_job_id and r2.json()["id"] == pf_job_id

        # Concurrent worker claims on the same job -> conditional UPDATE lets only 1 run
        run1, run2 = await asyncio.gather(jobs.execute_job(pf_job_id), jobs.execute_job(pf_job_id))
        assert [run1, run2].count(True) == 1
        assert [run1, run2].count(False) == 1
        assert provider_calls == 3

        # Press while finished (ready) -> 200 unchanged, no AI call
        r_ready = await ac.post(f"/api/jobs/{pf_job_id}/retry", headers=headers)
        assert r_ready.status_code == 200
        assert r_ready.json()["status"] == "ready"
        assert provider_calls == 3

    # Token accounting NOT deduplicated: 1 initial + 1 auto-retry + 1 manual retry = 3 ai_usage rows
    with db_session() as conn:
        rows = conn.execute("SELECT input_tokens, output_tokens FROM ai_usage WHERE job_id = ? ORDER BY id", (pf_job_id,)).fetchall()
    assert len(rows) == 3
    assert [(r["input_tokens"], r["output_tokens"]) for r in rows] == [(10, 5), (10, 5), (25, 15)]


# ---------------------------------------------------------------------------
# 7. Prefetch failure block (C17 M3b)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_prefetch_block_after_failed_job_and_lift_on_retry_or_cooldown(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_tcp_ok(monkeypatch)
    headers = _auth_header_for("user-0")
    # 16 chunks (> AI_MAX_CHUNKS=8)
    subj_id, _, chunks = _seed_subject_with_chunks("user-0", "BlockTest", 16)
    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key", "base_url": None},
    )

    provider_calls = 0
    mode = "fail_truncated"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        if mode == "fail_truncated":
            return httpx.Response(
                200,
                json={"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "[{"}]}}]},
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": _valid_questions_json(chunks[0]["id"], 1)}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10, "totalTokenCount": 30},
            },
        )

    _patch_mock_transport(monkeypatch, handler)

    # Create a failing prefetch job (fails with TRUNCATED after 2 calls on first 8 chunks)
    failed_job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_1",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )
    await jobs.execute_job(failed_job_id)
    assert provider_calls == 2

    with db_session() as conn:
        usage_before = conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0]
        failed_row = conn.execute("SELECT status, result_json FROM jobs WHERE id = ?", (failed_job_id,)).fetchone()
    assert failed_row["status"] == "failed"
    assert len(json.loads(failed_row["result_json"])["failed_chunk_ids"]) == 8

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        # 5 sync prefetch calls -> 0 new jobs, 0 AI calls, 0 new ai_usage rows, returns failed job
        for _ in range(5):
            pf = await ac.post(f"/api/subjects/{subj_id}/prefetch", headers=headers, json={"days_ahead": 1})
            assert pf.status_code == 202
            data = pf.json()
            assert data["job_id"] == failed_job_id
            assert data["status"] == "failed"

        assert provider_calls == 2
        with db_session() as conn:
            assert conn.execute("SELECT COUNT(*) FROM jobs WHERE subject_id = ?", (subj_id,)).fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == usage_before

        # Lift 1: cooldown expiry (> 24h)
        with db_session(mode="immediate") as conn:
            conn.execute(
                "UPDATE jobs SET updated_at = datetime('now', '-25 hours') WHERE id = ?",
                (failed_job_id,),
            )
        mode = "succeed"
        pf_after_cd = await ac.post(f"/api/subjects/{subj_id}/prefetch", headers=headers, json={"days_ahead": 1})
        assert pf_after_cd.status_code == 202
        new_job_id = pf_after_cd.json()["job_id"]
        assert new_job_id != failed_job_id
        assert pf_after_cd.json()["status"] == "received"

        # Reset cooldown on failed_job_id and test Lift 2: manual retry on failed upload job
        src_file = tmp_path / "fail_upload.txt"
        src_file.write_text("Nội dung đủ dài để parse thành một chunk kiểm thử block upload.", encoding="utf-8")
        up_job_id, _, _ = jobs.create_job_record(
            user_id="user-0",
            subject_id=subj_id,
            job_type="upload",
            filename="fail_upload.txt",
            stored_path=str(src_file),
            upload_id=str(uuid.uuid4()),
            sha256_hash=hashlib.sha256(src_file.read_bytes()).hexdigest(),
        )
        # Fail upload job via SYSTEM_ERROR after failed_chunk_ids saved
        with db_session(mode="immediate") as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', error_code = 'SYSTEM_ERROR', result_json = ?, updated_at = datetime('now') WHERE id = ?",
                (json.dumps({"failed_chunk_ids": [chunks[0]["id"]]}), up_job_id),
            )
            conn.execute("DELETE FROM jobs WHERE id = ?", (new_job_id,))

        pf_blocked = await ac.post(f"/api/subjects/{subj_id}/prefetch", headers=headers, json={"days_ahead": 1})
        assert pf_blocked.json()["job_id"] == up_job_id
        assert pf_blocked.json()["status"] == "failed"

        # Retry lifts block
        retry_res = await ac.post(f"/api/jobs/{up_job_id}/retry", headers=headers)
        assert retry_res.status_code == 200
        pf_unblocked = await ac.post(f"/api/subjects/{subj_id}/prefetch", headers=headers, json={"days_ahead": 1})
        assert pf_unblocked.json()["job_id"] != up_job_id
        assert pf_unblocked.json()["status"] == "received"


# ---------------------------------------------------------------------------
# 8. Breaker + one TCP check per job batch (skipped with proxy, no real socket)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_breaker_and_tcp_check_per_batch_and_proxy_skip(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_proxy_env(monkeypatch)
    subj_id, _, chunks = _seed_subject_with_chunks("user-0", "BreakerTCP", 2)
    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key", "base_url": None},
    )

    tcp_attempts: list[tuple[str, int]] = []
    tcp_succeeds = False

    class _FakeWriter:
        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open_connection(host: str, port: int):
        tcp_attempts.append((host, port))
        if not tcp_succeeds:
            raise OSError("network unreachable")
        return None, _FakeWriter()

    monkeypatch.setattr(ai_guard.asyncio, "open_connection", fake_open_connection)

    http_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        http_calls += 1
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": _valid_questions_json(chunks[0]["id"], 1, f"Q{http_calls}")}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10, "totalTokenCount": 30},
            },
        )

    _patch_mock_transport(monkeypatch, handler)

    job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_3",
        stored_path="3",
        upload_id=str(uuid.uuid4()),
    )

    # 1. TCP check fails -> opens breaker, postpones job WITHOUT using an attempt, 0 HTTP calls
    await jobs.execute_job(job_id)
    assert len(tcp_attempts) == 1
    assert http_calls == 0
    host_key = ai_guard.resolve_host_key("gemini", None)
    assert ai_guard.is_breaker_open(host_key) is not None
    with db_session() as conn:
        row = conn.execute("SELECT status, attempts, next_run_at, error_code FROM jobs WHERE id = ?", (job_id,)).fetchone()
    assert row["status"] == "received"
    assert row["attempts"] == 0
    assert row["next_run_at"] is not None
    assert row["error_code"] == "NETWORK"

    # 2. While breaker is open: another job makes 0 TCP checks and 0 HTTP calls and postpones without attempt
    job2_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_1",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )
    await jobs.execute_job(job2_id)
    assert len(tcp_attempts) == 1
    assert http_calls == 0

    # 3. Successful test-connection bypasses & closes breaker, clears next_run_at, job runs at once!
    tcp_succeeds = True
    test_res = await ai_service.test_ai_connection(
        provider="gemini", model="gemini-3.5-flash-lite", api_key="fake-key", today="2026-12-15"
    )
    assert test_res["ok"] is True
    assert ai_guard.is_breaker_open(host_key) is None
    with db_session() as conn:
        row_after = conn.execute("SELECT next_run_at FROM jobs WHERE id = ?", (job_id,)).fetchone()
    assert row_after["next_run_at"] is None

    # process_next_job runs the 3-day prefetch immediately and performs ONLY 1 TCP check for the entire 3-day batch!
    tcp_attempts.clear()
    http_calls = 0
    ran = await jobs.process_next_job()
    assert ran is True
    assert len(tcp_attempts) == 1
    assert http_calls == 3
    assert jobs.get_job_by_id(job_id, "user-0")["status"] == "ready"

    # 4. Proxy configured -> TCP check is skipped completely
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:8888")
    tcp_attempts.clear()
    http_calls = 0
    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = NULL WHERE id = ?", (job2_id,))
    ran2 = await jobs.process_next_job()
    assert ran2 is True
    assert len(tcp_attempts) == 0
    assert http_calls == 1


# ---------------------------------------------------------------------------
# 9. Round-2 regression tests (4 blocking findings)
# ---------------------------------------------------------------------------


def _clear_proxy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.anyio
async def test_breaker_postponement_preserves_after_send_retries(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_proxy_env(monkeypatch)
    subj_id, _, _chunks = _seed_subject_with_chunks("user-0", "PostponeRetry", 2)
    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key", "base_url": None},
    )

    tcp_succeeds = True

    class _FakeWriter:
        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open_connection(host: str, port: int):
        if not tcp_succeeds:
            raise OSError("connection refused")
        return None, _FakeWriter()

    monkeypatch.setattr(ai_guard.asyncio, "open_connection", fake_open_connection)

    provider_calls = 0
    send_connect_error = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        body = json.loads(request.content.decode("utf-8"))
        if body.get("contents", [{}])[0].get("parts", [{}])[0].get("text") == "ping":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
        if send_connect_error:
            raise httpx.ConnectError("dial failed", request=request)
        provider_calls += 1
        raise httpx.ReadTimeout("slow upstream", request=request)

    _patch_mock_transport(monkeypatch, handler)

    # Case A: Prefetch job with 1 after-send retry, then TCP failure/postpone, then resumed -> at most 1 retry
    pf_job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_1",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )

    await jobs.execute_job(pf_job_id)
    assert provider_calls == 1

    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = datetime('now', '-5 seconds') WHERE id = ?", (pf_job_id,))
    tcp_succeeds = False
    assert await jobs.process_next_job() is True
    assert provider_calls == 1

    tcp_succeeds = True
    test_res = await ai_service.test_ai_connection(
        provider="gemini", model="gemini-3.5-flash-lite", api_key="fake-key", today="2026-12-15"
    )
    assert test_res["ok"] is True

    assert await jobs.process_next_job() is True
    assert provider_calls == 2
    pf_job = jobs.get_job_by_id(pf_job_id, "user-0")
    assert pf_job is not None and pf_job["status"] == "failed"
    assert await jobs.process_next_job() is False
    assert provider_calls == 2

    with db_session() as conn:
        pf_usage = conn.execute("SELECT COUNT(*) FROM ai_usage WHERE job_id = ?", (pf_job_id,)).fetchone()[0]
    assert pf_usage == 2

    # Case B: Upload job with 1 after-send retry, then ConnectError postponement, then resumed -> at most 1 retry
    ai_guard.reset_breakers()
    provider_calls = 0
    src_file = tmp_path / "postpone_upload.txt"
    src_file.write_text("Nội dung kiểm thử hoãn cầu dao không làm mất số lần thử lại sau khi gửi.", encoding="utf-8")
    up_job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="upload",
        filename="postpone_upload.txt",
        stored_path=str(src_file),
        upload_id=str(uuid.uuid4()),
        sha256_hash=hashlib.sha256(src_file.read_bytes()).hexdigest(),
    )

    await jobs.execute_job(up_job_id)
    assert provider_calls == 1

    with db_session(mode="immediate") as conn:
        conn.execute("UPDATE jobs SET next_run_at = datetime('now', '-5 seconds') WHERE id = ?", (up_job_id,))
    send_connect_error = True
    assert await jobs.process_next_job() is True
    assert provider_calls == 1

    send_connect_error = False
    test_res2 = await ai_service.test_ai_connection(
        provider="gemini", model="gemini-3.5-flash-lite", api_key="fake-key", today="2026-12-15"
    )
    assert test_res2["ok"] is True

    assert await jobs.process_next_job() is True
    assert provider_calls == 2
    up_job = jobs.get_job_by_id(up_job_id, "user-0")
    assert up_job is not None and up_job["status"] == "failed"
    assert await jobs.process_next_job() is False
    assert provider_calls == 2

    with db_session() as conn:
        up_usage = conn.execute("SELECT COUNT(*) FROM ai_usage WHERE job_id = ?", (up_job_id,)).fetchone()[0]
    assert up_usage == 2


@pytest.mark.anyio
async def test_queued_prefetch_checks_failure_cooldown_on_run(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_proxy_env(monkeypatch)
    _patch_tcp_ok(monkeypatch)
    subj_id, _, chunks = _seed_subject_with_chunks("user-0", "QueuedCooldown", 4)
    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key", "base_url": None},
    )

    provider_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": _valid_questions_json(chunks[0]["id"], 1)}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10, "totalTokenCount": 30},
            },
        )

    _patch_mock_transport(monkeypatch, handler)

    # Enqueue prefetch BEFORE any failure exists
    queued_job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_1",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )

    # Another job fails and blocks chunk[0] inside cooldown window
    failed_job_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=subj_id,
        job_type="upload",
        filename="bad.txt",
        stored_path="/tmp/bad.txt",
        upload_id=str(uuid.uuid4()),
    )
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            UPDATE jobs
            SET status = 'failed', error_code = 'TRUNCATED', error_detail = 'Bị cắt',
                result_json = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (json.dumps({"failed_chunk_ids": [chunks[0]["id"]]}), failed_job_id),
        )
        usage_before = conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0]

    ran = await jobs.execute_job(queued_job_id)
    assert ran is True
    assert provider_calls == 0

    with db_session() as conn:
        usage_after = conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0]
        sess_count = conn.execute("SELECT COUNT(*) FROM daily_sessions WHERE subject_id = ?", (subj_id,)).fetchone()[0]
        q_count = conn.execute("SELECT COUNT(*) FROM questions WHERE subject_id = ?", (subj_id,)).fetchone()[0]
        queued_row = conn.execute("SELECT status FROM jobs WHERE id = ?", (queued_job_id,)).fetchone()
    assert usage_after == usage_before
    assert sess_count == 0
    assert q_count == 0
    assert queued_row["status"] != "received"


@pytest.mark.anyio
async def test_job_tcp_check_and_generation_use_same_owner_ai_config(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_proxy_env(monkeypatch)
    # Default user (user-0) has provider Y (default-y.invalid)
    # Owner A (user-1) has provider X (owner-a.invalid)
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_config (user_id, provider, model, base_url, encrypted_key)
            VALUES ('user-0', 'ollama', 'qwen2.5:7b', 'http://default-y.invalid:11434', '')
            """
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_config (user_id, provider, model, base_url, encrypted_key)
            VALUES ('user-1', 'ollama', 'qwen2.5:7b', 'http://owner-a.invalid:11434', '')
            """
        )

    subj_id, _, chunks = _seed_subject_with_chunks("user-1", "OwnerAConfig", 2)

    tcp_hosts: list[tuple[str, int]] = []

    class _FakeWriter:
        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open_connection(host: str, port: int):
        tcp_hosts.append((host, port))
        return None, _FakeWriter()

    monkeypatch.setattr(ai_guard.asyncio, "open_connection", fake_open_connection)

    http_hosts: list[tuple[str, int | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        http_hosts.append((request.url.host, request.url.port))
        body = json.loads(request.content.decode("utf-8"))
        prompt_text = body["messages"][-1]["content"]
        chunk_id = chunks[0]["id"]
        for line in prompt_text.splitlines():
            if "CHUNK_ID:" in line:
                chunk_id = int(line.split("CHUNK_ID:")[1].split("|")[0].strip())
                break
        valid = json.dumps(
            [
                {
                    "chunk_id": chunk_id,
                    "question": f"Câu hỏi cho chunk {chunk_id}: giao thức TCP truyền gói tin qua tầng nào?",
                    "options": ["Tầng giao vận", "Tầng vật lý", "Tầng liên kết", "Tầng ứng dụng"],
                    "correct_index": 0,
                    "explanation": "Giải thích theo tài liệu nguồn.",
                    "why_wrong": ["", "Lý do sai B.", "Lý do sai C.", "Lý do sai D."],
                    "flashcard_front": "Mặt trước",
                    "flashcard_back": "Mặt sau",
                    "source_excerpt": "Giao thức TCP và UDP truyền gói tin qua tầng giao vận",
                    "bloom": "understand",
                }
            ],
            ensure_ascii=False,
        )
        return httpx.Response(
            200,
            json={"message": {"content": valid}, "prompt_eval_count": 20, "eval_count": 10},
        )

    _patch_mock_transport(monkeypatch, handler)

    pf_job_id, _, _ = jobs.create_job_record(
        user_id="user-1",
        subject_id=subj_id,
        job_type="prefetch",
        filename="prefetch_1",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )
    await jobs.execute_job(pf_job_id)

    assert tcp_hosts == [("owner-a.invalid", 11434)]
    assert http_hosts == [("owner-a.invalid", 11434)]
    assert jobs.get_job_by_id(pf_job_id, "user-1")["status"] == "ready"

    # Also verify upload job uses owner A's config for both TCP check and generation
    tcp_hosts.clear()
    http_hosts.clear()
    src_file = tmp_path / "owner_a.txt"
    src_file.write_text(
        "Giao thức TCP và UDP truyền gói tin qua tầng giao vận mạng máy tính cho người dùng A.",
        encoding="utf-8",
    )
    up_job_id, _, _ = jobs.create_job_record(
        user_id="user-1",
        subject_id=subj_id,
        job_type="upload",
        filename="owner_a.txt",
        stored_path=str(src_file),
        upload_id=str(uuid.uuid4()),
        sha256_hash=hashlib.sha256(src_file.read_bytes()).hexdigest(),
    )
    await jobs.execute_job(up_job_id)

    assert tcp_hosts == [("owner-a.invalid", 11434)]
    assert http_hosts == [("owner-a.invalid", 11434)]
    assert jobs.get_job_by_id(up_job_id, "user-1")["status"] == "ready"


@pytest.mark.anyio
async def test_truncated_second_reply_always_fails_truncated_even_with_valid_json(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_tcp_ok(monkeypatch)
    _, _, chunks = _seed_subject_with_chunks("user-0", "TruncValidSecond", 2)
    ai_cfg = {"provider": "gemini", "model": "gemini-3.5-flash-lite", "base_url": "", "api_key": "fake-key"}

    prompts_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        prompts_seen.append(body["contents"][0]["parts"][0]["text"])
        if len(prompts_seen) == 1:
            text = '[{"chunk_id": 1, "question": "cut...'
        else:
            # Second reply has valid JSON array BUT finishReason is STILL MAX_TOKENS
            text = _valid_questions_json(chunks[0]["id"], 1)
        return httpx.Response(
            200,
            json={
                "candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": text}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10, "totalTokenCount": 30},
            },
        )

    _patch_mock_transport(monkeypatch, handler)

    items, source, err = await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 3, ai_config=ai_cfg, today="2026-12-15"
    )
    assert len(prompts_seen) == 2
    assert source == "offline-fallback"
    assert err is not None
    assert err["code"] == "TRUNCATED"
    assert len(items) >= 1


def test_background_worker_wake_from_thread_in_asyncio_debug(
    isolated_c17_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subj_id, _, _ = _seed_subject_with_chunks("user-0", "WakeThread", 2)
    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "offline", "model": "offline", "api_key": "", "base_url": None},
    )

    w = jobs.BackgroundWorker()
    # Calling wake() before start() must be a safe no-op.
    w.wake()

    async def _exercise() -> None:
        first_poll_done = asyncio.Event()
        job_processed = asyncio.Event()
        orig_process_next_job = jobs.process_next_job
        target_job_id: str | None = None

        async def tracked_process_next_job() -> bool:
            handled = await orig_process_next_job()
            if not first_poll_done.is_set():
                first_poll_done.set()
            if target_job_id is not None:
                job_row = jobs.get_job_by_id(target_job_id, "user-0")
                if job_row is not None and job_row["status"] == "ready":
                    job_processed.set()
            return handled

        monkeypatch.setattr(jobs, "process_next_job", tracked_process_next_job)

        w.start()
        try:
            await asyncio.wait_for(first_poll_done.wait(), timeout=1.0)
            # Let _worker_loop enter asyncio.wait_for(self._wake_event.wait(), timeout=0.5).
            await asyncio.sleep(0.03)

            target_job_id, _, _ = jobs.create_job_record(
                user_id="user-0",
                subject_id=subj_id,
                job_type="prefetch",
                filename="prefetch_1",
                stored_path="1",
                upload_id=str(uuid.uuid4()),
            )

            thread_errors: list[BaseException] = []

            def _caller() -> None:
                try:
                    w.wake()
                except BaseException as exc:  # pragma: no cover - captured for assertion
                    thread_errors.append(exc)

            t0 = time.monotonic()
            t = threading.Thread(target=_caller)
            t.start()
            t.join(timeout=2.0)
            assert not t.is_alive()
            assert not thread_errors, f"wake() from thread raised: {thread_errors!r}"

            await asyncio.wait_for(job_processed.wait(), timeout=0.3)
            elapsed = time.monotonic() - t0
            assert elapsed < 0.3

            done_job = jobs.get_job_by_id(target_job_id, "user-0")
            assert done_job is not None and done_job["status"] == "ready"
        finally:
            await w.stop()

    asyncio.run(_exercise(), debug=True)
    # Calling wake() after stop() must be a safe no-op.
    w.wake()

    # Calling wake() when the stored loop is closed without stop() must be a safe no-op.
    w_closed = jobs.BackgroundWorker()
    closed_loop = asyncio.new_event_loop()
    try:
        async def _start_only() -> None:
            w_closed.start()
            await asyncio.sleep(0)

        closed_loop.run_until_complete(_start_only())
        for pending in asyncio.all_tasks(closed_loop):
            pending.cancel()
        closed_loop.run_until_complete(asyncio.sleep(0))
    finally:
        closed_loop.close()
    w_closed.wake()
