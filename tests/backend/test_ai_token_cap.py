"""Tests for le-m3-token-cap: ai_guard, ai_service token budget & ContextVar, and jobs TOKEN_BUDGET handling."""

import asyncio
import copy
import hashlib
import json
import math
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import ai_guard, ai_service, config, database, learning_config
from backend.app.ai_service import AIServiceError
from backend.app.auth import generate_token, get_token_expiration, hash_token
from backend.app.database import db_session
from backend.app.jobs import execute_job
from backend.app.main import app


def _make_valid_ai_payload(chunk_id: int, question: str = "Thuật toán sắp xếp nhanh có độ phức tạp trung bình là gì?") -> str:
    return json.dumps(
        [
            {
                "chunk_id": chunk_id,
                "question": question,
                "options": ["O(1)", "O(n log n)", "O(n^2)", "O(log n)"],
                "correct_index": 1,
                "explanation": "Quicksort có độ phức tạp trung bình O(n log n).",
                "why_wrong": ["Sai A", "", "Sai C", "Sai D"],
                "flashcard_front": "Độ phức tạp trung bình Quicksort",
                "flashcard_back": "O(n log n)",
                "source_excerpt": "độ phức tạp trung bình O(n log n)",
                "bloom": "understand",
            }
        ],
        ensure_ascii=False,
    )


@pytest.fixture
def isolated_guard_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ai_guard.reset_breakers()
    db_path = tmp_path / "token_cap.db"
    backup_dir = tmp_path / "backups"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)
    database.init_db()
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-0', 'alice', 'h0')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-1', 'bob', 'h1')"
        )
    return db_path


def _seed_doc_and_chunks(
    user_id: str,
    subject_id: int,
    filename: str,
    contents: list[str],
) -> tuple[int, list[dict[str, Any]]]:
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO subjects (id, user_id, name) VALUES (?, ?, ?)",
            (subject_id, user_id, f"Subject {subject_id}"),
        )
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, ?, ?, 'txt', ?, ?)
            """,
            (user_id, subject_id, filename, f"/tmp/{filename}", sum(len(c) for c in contents), len(contents)),
        )
        doc_id = int(doc_cur.lastrowid)
        chunks: list[dict[str, Any]] = []
        for idx, text in enumerate(contents):
            c_cur = conn.execute(
                """
                INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, heading, content)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, subject_id, doc_id, idx, f"H{idx}", text),
            )
            chunks.append(
                {
                    "id": int(c_cur.lastrowid),
                    "heading": f"H{idx}",
                    "content": text,
                }
            )
        return doc_id, chunks


def _patch_learning_caps(
    monkeypatch: pytest.MonkeyPatch,
    *,
    token_cap_day: int = 200000,
    token_cap_file: int = 60000,
    ai_max_output_tokens: int | dict[str, int] = 2048,
    ai_chars_per_token: int = 3,
    ai_reserve_safety_factor: float = 1.5,
) -> None:
    base = copy.deepcopy(learning_config.load_learning_config())
    base["token_cap_day"] = token_cap_day
    base["token_cap_file"] = token_cap_file
    if isinstance(ai_max_output_tokens, dict):
        base["ai_max_output_tokens"] = dict(ai_max_output_tokens)
    else:
        base["ai_max_output_tokens"] = {
            "generate_questions": int(ai_max_output_tokens),
            "check_questions": 2048,
            "test_connection": 2,
        }
    base["ai_chars_per_token"] = ai_chars_per_token
    base["ai_reserve_safety_factor"] = ai_reserve_safety_factor
    monkeypatch.setattr(learning_config, "load_learning_config", lambda path=None: copy.deepcopy(base))


def test_learning_config_has_new_ai_token_keys() -> None:
    cfg = learning_config.load_learning_config()
    assert cfg["ai_max_output_tokens"] == {
        "generate_questions": 6144,
        "check_questions": 2048,
        "test_connection": 2,
    }
    assert cfg["ai_chars_per_token"] == 3
    assert cfg["ai_reserve_safety_factor"] == 1.5
    assert cfg["prefetch_failure_cooldown_hours"] == 24


@pytest.mark.anyio
async def test_day_cap_and_boundary_exact_vs_plus_one(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, chunks = _seed_doc_and_chunks(
        "user-0", 1, "algo.txt", ["Quicksort có độ phức tạp trung bình O(n log n)."]
    )
    # Compute exact estimated tokens for this call
    max_out = 500
    chars_per_tok = 3
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=10000,
        token_cap_file=10000,
        ai_max_output_tokens=max_out,
        ai_chars_per_token=chars_per_tok,
    )

    # First call: determine exact prompt chars via a dry reserve check
    call_count = 0

    async def fake_gemini(user_prompt: str, model: str, api_key: str) -> str:
        nonlocal call_count
        call_count += 1
        ai_guard.report_usage(input_tokens=400, output_tokens=100)  # total 500
        return _make_valid_ai_payload(chunks[0]["id"])

    monkeypatch.setattr(ai_service, "_call_gemini", fake_gemini)

    # First call settles at 500 real tokens
    _, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=chunks,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err is None
    assert source == "gemini:gemini-2.5-flash"
    assert call_count == 1

    # Inspect exact estimate with safety factor for the same prompt
    prompt_chars = ai_service.estimate_generation_prompt_chars("DSA", chunks, 1, None)
    est_for_call = math.ceil((ai_guard.estimate_input_tokens(prompt_chars, chars_per_tok) + max_out) * 1.5)

    # Boundary 1: cap == 500 + est_for_call (EXACTLY at cap) -> ALLOWED
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=500 + est_for_call,
        token_cap_file=100000,
        ai_max_output_tokens=max_out,
        ai_chars_per_token=chars_per_tok,
    )
    _, source2, err2 = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=chunks,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err2 is None
    assert source2 == "gemini:gemini-2.5-flash"
    assert call_count == 2  # total used now = 1000

    # Boundary 2: cap == 1000 + est_for_call - 1 (+1 token over cap) -> REFUSED, NO AI CALL
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=1000 + est_for_call - 1,
        token_cap_file=100000,
        ai_max_output_tokens=max_out,
        ai_chars_per_token=chars_per_tok,
    )
    items3, source3, err3 = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=chunks,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert call_count == 2  # Provider NOT called!
    assert source3 == "offline-fallback"
    assert err3 is not None and err3["code"] == "TOKEN_BUDGET"
    assert len(items3) >= 1

    # Different local date ("2026-12-14") -> fresh daily budget -> ALLOWED
    _, source4, err4 = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=chunks,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-14",
    )
    assert err4 is None
    assert source4 == "gemini:gemini-2.5-flash"
    assert call_count == 3


@pytest.mark.anyio
async def test_file_cap_and_mixed_files_bypass_file_cap(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, chunks_a = _seed_doc_and_chunks(
        "user-0", 1, "file_a.txt", ["Quicksort có độ phức tạp trung bình O(n log n)."]
    )
    _, chunks_b = _seed_doc_and_chunks(
        "user-0", 1, "file_b.txt", ["Mergesort luôn đạt O(n log n) trong mọi trường hợp."]
    )
    prompt_chars_a = ai_service.estimate_generation_prompt_chars("DSA", chunks_a, 1, None)
    max_out = 500
    est_a = math.ceil((ai_guard.estimate_input_tokens(prompt_chars_a, 3) + max_out) * 1.5)

    # Large day cap, tight file cap (allows 1 call with 600 real tokens, blocks 2nd on same file)
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=200000,
        token_cap_file=600 + est_a - 1,
        ai_max_output_tokens=max_out,
        ai_chars_per_token=3,
    )

    call_count = 0

    async def fake_gemini(user_prompt: str, model: str, api_key: str) -> str:
        nonlocal call_count
        call_count += 1
        ai_guard.report_usage(input_tokens=450, output_tokens=150)  # 600 tokens
        cid = chunks_a[0]["id"] if "Quicksort" in user_prompt else chunks_b[0]["id"]
        excerpt = "độ phức tạp trung bình O(n log n)" if cid == chunks_a[0]["id"] else "O(n log n) trong mọi trường hợp"
        return json.dumps(
            [
                {
                    "chunk_id": cid,
                    "question": f"Câu hỏi {call_count}?",
                    "options": ["A", "B", "C", "D"],
                    "correct_index": 0,
                    "explanation": "Giải thích",
                    "why_wrong": ["", "Sai B", "Sai C", "Sai D"],
                    "flashcard_front": "F",
                    "flashcard_back": "B",
                    "source_excerpt": excerpt,
                    "bloom": "understand",
                }
            ]
        )

    monkeypatch.setattr(ai_service, "_call_gemini", fake_gemini)

    # File A first call -> OK (uses 600 tokens on doc A)
    _, src1, err1 = await ai_service.generate_questions_from_chunks(
        "DSA", chunks_a, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err1 is None and src1 == "gemini:gemini-2.5-flash"
    assert call_count == 1

    # File A second call -> exceeds file cap -> REFUSED
    _, src2, err2 = await ai_service.generate_questions_from_chunks(
        "DSA", chunks_a, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err2 is not None and err2["code"] == "TOKEN_BUDGET"
    assert src2 == "offline-fallback"
    assert call_count == 1

    # File B call -> different document_id -> ALLOWED
    _, src3, err3 = await ai_service.generate_questions_from_chunks(
        "DSA", chunks_b, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err3 is None and src3 == "gemini:gemini-2.5-flash"
    assert call_count == 2

    # Mixed chunks from File A and File B -> only day cap applies (document_id is None) -> ALLOWED
    mixed_chunks = [chunks_a[0], chunks_b[0]]
    _, src4, err4 = await ai_service.generate_questions_from_chunks(
        "DSA", mixed_chunks, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err4 is None and src4 == "gemini:gemini-2.5-flash"
    assert call_count == 3


@pytest.mark.anyio
async def test_interactive_no_retry_and_budget_stops_second_call(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, chunks = _seed_doc_and_chunks(
        "user-0", 1, "retry.txt", ["Cây nhị phân tìm kiếm có nút trái nhỏ hơn nút gốc."]
    )
    prompt_chars = ai_service.estimate_generation_prompt_chars("DSA", chunks, 1, None)
    max_out = 500
    est = math.ceil((ai_guard.estimate_input_tokens(prompt_chars, 3) + max_out) * 1.5)

    # Allow 1 call (settles at 400 tokens), block 2nd call
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=400 + est - 1,
        token_cap_file=100000,
        ai_max_output_tokens=max_out,
        ai_chars_per_token=3,
    )

    call_count = 0

    async def fake_bad_json(user_prompt: str, model: str, api_key: str) -> str:
        nonlocal call_count
        call_count += 1
        ai_guard.report_usage(input_tokens=300, output_tokens=100)  # 400 tokens each attempt
        return "not valid json"

    monkeypatch.setattr(ai_service, "_call_gemini", fake_bad_json)

    # Interactive call does NOT retry BAD_OUTPUT
    items, source, err = await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert call_count == 1
    assert source == "offline-fallback"
    assert err is not None and err["code"] == "BAD_OUTPUT"
    assert len(items) >= 1

    # Next call hits TOKEN_BUDGET without calling provider
    _, source2, err2 = await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert call_count == 1
    assert source2 == "offline-fallback"
    assert err2 is not None and err2["code"] == "TOKEN_BUDGET"

    with db_session() as conn:
        rows = conn.execute(
            "SELECT input_tokens, output_tokens, estimated FROM ai_usage WHERE user_id = 'user-0' ORDER BY id"
        ).fetchall()
    assert len(rows) == 1
    assert [(r["input_tokens"], r["output_tokens"], r["estimated"]) for r in rows] == [
        (300, 100, 0),
    ]


@pytest.mark.anyio
async def test_release_on_auth_and_quota_errors(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, chunks = _seed_doc_and_chunks(
        "user-0", 1, "auth.txt", ["Đồ thị vô hướng gồm tập đỉnh và tập cạnh."]
    )
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=10000,
        token_cap_file=10000,
        ai_max_output_tokens=500,
        ai_chars_per_token=3,
    )

    for code in ("AUTH", "QUOTA"):
        call_count = 0

        async def fake_fail(user_prompt: str, model: str, api_key: str, _c: str = code) -> str:
            nonlocal call_count
            call_count += 1
            raise AIServiceError(_c, f"Err {_c}")

        monkeypatch.setattr(ai_service, "_call_gemini", fake_fail)
        _, source, err = await ai_service.generate_questions_from_chunks(
            "DSA", chunks, 1,
            ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
            today="2026-12-13",
        )
        assert call_count == 1
        assert source == "offline-fallback"
        assert err is not None and err["code"] == code

        with db_session() as conn:
            total = conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0]
        assert total == 0


@pytest.mark.anyio
async def test_two_users_isolated_budgets(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, chunks_u0 = _seed_doc_and_chunks(
        "user-0", 10, "u0.txt", ["Quicksort có độ phức tạp trung bình O(n log n)."]
    )
    _, chunks_u1 = _seed_doc_and_chunks(
        "user-1", 20, "u1.txt", ["Quicksort có độ phức tạp trung bình O(n log n)."]
    )
    prompt_chars = ai_service.estimate_generation_prompt_chars("DSA", chunks_u0, 1, None)
    max_out = 500
    est = math.ceil((ai_guard.estimate_input_tokens(prompt_chars, 3) + max_out) * 1.5)

    _patch_learning_caps(
        monkeypatch,
        token_cap_day=est + 500,  # Enough for 1 call (settles at 600), not 2nd for same user
        token_cap_file=100000,
        ai_max_output_tokens=max_out,
        ai_chars_per_token=3,
    )

    call_count = 0

    async def fake_gemini(user_prompt: str, model: str, api_key: str) -> str:
        nonlocal call_count
        call_count += 1
        ai_guard.report_usage(input_tokens=400, output_tokens=200)
        cid = chunks_u0[0]["id"] if call_count == 1 else chunks_u1[0]["id"]
        return _make_valid_ai_payload(cid)

    monkeypatch.setattr(ai_service, "_call_gemini", fake_gemini)

    # User 0 first call -> OK
    _, src0, err0 = await ai_service.generate_questions_from_chunks(
        "DSA", chunks_u0, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err0 is None and src0 == "gemini:gemini-2.5-flash"

    # User 0 second call -> REFUSED
    _, src0_b, err0_b = await ai_service.generate_questions_from_chunks(
        "DSA", chunks_u0, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err0_b is not None and err0_b["code"] == "TOKEN_BUDGET"
    assert src0_b == "offline-fallback"
    assert call_count == 1

    # User 1 first call -> ALLOWED (isolated from user 0)
    _, src1, err1 = await ai_service.generate_questions_from_chunks(
        "DSA", chunks_u1, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
        today="2026-12-13",
    )
    assert err1 is None and src1 == "gemini:gemini-2.5-flash"
    assert call_count == 2


@pytest.mark.anyio
async def test_concurrent_ai_calls_cannot_both_pass_cap(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, chunks = _seed_doc_and_chunks(
        "user-0", 1, "conc.txt", ["Quicksort có độ phức tạp trung bình O(n log n)."]
    )
    prompt_chars = ai_service.estimate_generation_prompt_chars("DSA", chunks, 1, None)
    max_out = 500
    est = math.ceil((ai_guard.estimate_input_tokens(prompt_chars, 3) + max_out) * 1.5)

    # Budget allows exactly 1 call (est); two concurrent calls must NOT both pass!
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=est,
        token_cap_file=est,
        ai_max_output_tokens=max_out,
        ai_chars_per_token=3,
    )

    provider_calls = 0
    valid_json = _make_valid_ai_payload(chunks[0]["id"])

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        await asyncio.sleep(0.05)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": valid_json}]}}],
                "usageMetadata": {"promptTokenCount": 400, "candidatesTokenCount": 100, "totalTokenCount": 500},
            },
        )

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(slow_handler), **kw),
    )

    cfg = {"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"}
    res1, res2 = await asyncio.gather(
        ai_service.generate_questions_from_chunks("DSA", chunks, 1, ai_config=cfg, today="2026-12-13"),
        ai_service.generate_questions_from_chunks("DSA", chunks, 1, ai_config=cfg, today="2026-12-13"),
    )
    assert provider_calls == 1
    errors = [r[2] for r in (res1, res2)]
    assert errors.count(None) == 1
    budget_errs = [e for e in errors if e is not None]
    assert len(budget_errs) == 1
    assert budget_errs[0]["code"] == "TOKEN_BUDGET"


@pytest.mark.anyio
async def test_providers_send_max_output_and_report_usage_via_contextvar(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, chunks = _seed_doc_and_chunks(
        "user-0", 1, "prov.txt", ["Quicksort có độ phức tạp trung bình O(n log n)."]
    )
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=200000,
        token_cap_file=100000,
        ai_max_output_tokens=4096,
        ai_chars_per_token=3,
    )
    valid_json = _make_valid_ai_payload(chunks[0]["id"])
    captured_payloads: dict[str, dict[str, Any]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        url = str(request.url)
        if "generativelanguage" in url:
            captured_payloads["gemini"] = body
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": valid_json}]}}],
                    "usageMetadata": {"totalTokenCount": 321},
                },
            )
        if "/chat/completions" in url:
            captured_payloads["openai"] = body
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": valid_json}}],
                    "usage": {"total_tokens": 456},
                },
            )
        captured_payloads["ollama"] = body
        return httpx.Response(
            200,
            json={
                "message": {"content": valid_json},
                "prompt_eval_count": 111,
                "eval_count": 89,
            },
        )

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(handler), **kw),
    )

    await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "k"},
        today="2026-12-13",
    )
    await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 1,
        ai_config={"provider": "openai", "model": "gpt-4o-mini", "base_url": "https://api.openai.com/v1", "api_key": "k"},
        today="2026-12-13",
    )
    await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 1,
        ai_config={"provider": "ollama", "model": "qwen2.5:7b", "base_url": "http://localhost:11434"},
        today="2026-12-13",
    )

    assert captured_payloads["gemini"]["generationConfig"]["maxOutputTokens"] == 4096
    assert captured_payloads["openai"]["max_completion_tokens"] == 4096
    assert "max_tokens" not in captured_payloads["openai"]
    assert captured_payloads["ollama"]["options"]["num_predict"] == 4096

    with db_session() as conn:
        rows = conn.execute(
            "SELECT provider, input_tokens + output_tokens AS total, estimated FROM ai_usage ORDER BY id"
        ).fetchall()
    assert [(r["provider"], r["total"], r["estimated"]) for r in rows] == [
        ("gemini", 321, 0),
        ("openai", 456, 0),
        ("ollama", 200, 0),
    ]


@pytest.mark.anyio
async def test_test_ai_connection_respects_token_budget_and_offline_exempt(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_learning_caps(monkeypatch, token_cap_day=0, token_cap_file=0)

    http_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        http_calls += 1
        return httpx.Response(200, json={"candidates": []})

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(handler), **kw),
    )

    res = await ai_service.test_ai_connection(provider="gemini", model="gemini-2.5-flash", api_key="k")
    assert res["ok"] is False
    assert res["code"] == "TOKEN_BUDGET"
    assert http_calls == 0

    offline_res = await ai_service.test_ai_connection(provider="offline")
    assert offline_res["ok"] is True


def test_upload_job_ends_ready_with_offline_questions_and_warning_when_over_budget(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    subj_res = client.post("/api/subjects", json={"name": "Hệ điều hành", "icon": "🖥️", "color": "#0ea5e9"})
    assert subj_res.status_code == 200
    subj_id = subj_res.json()["id"]

    # Configure gemini provider and zero token cap so upload hits TOKEN_BUDGET
    client.put("/api/ai-config", json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake-key"})
    _patch_learning_caps(monkeypatch, token_cap_day=0, token_cap_file=0)

    ai_calls = 0

    async def fake_gemini(*args, **kwargs) -> str:
        nonlocal ai_calls
        ai_calls += 1
        return "[]"

    monkeypatch.setattr(ai_service, "_call_gemini", fake_gemini)

    async def fake_tcp_ok(*args, **kwargs) -> bool:
        return True

    monkeypatch.setattr(ai_guard, "check_tcp_connectivity", fake_tcp_ok)

    content = (
        "# Tiến trình và Luồng\n"
        "Tiến trình là một chương trình đang thực thi có không gian địa chỉ riêng biệt.\n\n"
        "Luồng chia sẻ chung không gian địa chỉ với các luồng khác trong cùng tiến trình.\n\n"
        "Bộ lập lịch CPU chuyển đổi giữa các tiến trình để tối ưu hóa thời gian phản hồi.\n"
    ).encode()
    sha256_hash = hashlib.sha256(content).hexdigest()
    upload_id = str(uuid.uuid4())

    try:
        res = client.post(
            "/api/uploads",
            files={"file": ("os.md", content, "text/markdown")},
            data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
        )
        assert res.status_code == 202
        job_id = res.json()["job_id"]

        handled = asyncio.run(execute_job(job_id))
        assert handled is True
        assert ai_calls == 0

        job_data = client.get(f"/api/jobs/{job_id}").json()
        assert job_data["status"] == "ready"
        assert job_data["error"] is None
        assert job_data["result"]["questions_count"] >= 1
        assert len(job_data["result"]["warnings"]) >= 1

        with db_session() as conn:
            q_rows = conn.execute(
                "SELECT gen_source FROM questions WHERE subject_id = ?", (subj_id,)
            ).fetchall()
        assert len(q_rows) >= 1
        assert all(r["gen_source"] == "offline-fallback" for r in q_rows)
    finally:
        client.put("/api/ai-config", json={"provider": "offline"})


def test_prefetch_job_ends_ready_with_offline_questions_and_warning_when_over_budget(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    subj_res = client.post("/api/subjects", json={"name": "Mạng máy tính", "icon": "🌐", "color": "#14b8a6"})
    assert subj_res.status_code == 200
    subj_id = subj_res.json()["id"]

    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES ('user-0', ?, 'net.txt', '/tmp/net.txt', 'txt', 300, 2)
            """,
            (subj_id,),
        )
        doc_id = doc_cur.lastrowid
        conn.execute(
            """
            INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, heading, content)
            VALUES
                ('user-0', ?, ?, 0, 'TCP', 'Giao thức TCP đảm bảo truyền dữ liệu tin cậy theo thứ tự.'),
                ('user-0', ?, ?, 1, 'UDP', 'Giao thức UDP truyền gói tin nhanh không cần thiết lập kết nối.')
            """,
            (subj_id, doc_id, subj_id, doc_id),
        )

    client.put("/api/ai-config", json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake-key"})
    _patch_learning_caps(monkeypatch, token_cap_day=0, token_cap_file=0)

    ai_calls = 0

    async def fake_gemini(*args, **kwargs) -> str:
        nonlocal ai_calls
        ai_calls += 1
        return "[]"

    monkeypatch.setattr(ai_service, "_call_gemini", fake_gemini)

    async def fake_tcp_ok(*args, **kwargs) -> bool:
        return True

    monkeypatch.setattr(ai_guard, "check_tcp_connectivity", fake_tcp_ok)

    try:
        pf_res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 1})
        assert pf_res.status_code == 202
        job_id = pf_res.json()["job_id"]

        handled = asyncio.run(execute_job(job_id))
        assert handled is True
        assert ai_calls == 0

        job_data = client.get(f"/api/jobs/{job_id}").json()
        assert job_data["status"] == "ready"
        assert job_data["error"] is None
        assert job_data["result"]["sessions_created"] == 1
        assert job_data["result"]["questions_count"] >= 1
        assert len(job_data["result"]["warnings"]) >= 1
    finally:
        client.put("/api/ai-config", json={"provider": "offline"})


@pytest.mark.anyio
async def test_guard_db_failure_makes_zero_ai_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad_db = tmp_path / "missing_schema.db"
    monkeypatch.setattr(config, "DB_PATH", bad_db)
    monkeypatch.setattr(database, "DB_PATH", bad_db)

    ai_calls = 0

    async def fake_gemini(*args, **kwargs) -> str:
        nonlocal ai_calls
        ai_calls += 1
        return "[]"

    monkeypatch.setattr(ai_service, "_call_gemini", fake_gemini)

    chunks = [{"id": 1, "heading": "H", "content": "Nội dung mẫu đủ dài để sinh câu hỏi offline."}]
    items, source, err = await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake"},
    )
    assert ai_calls == 0
    assert source == "offline-fallback"
    assert err is not None and err["code"] == "TOKEN_BUDGET"
    assert len(items) >= 1


def _create_user_headers(user_id: str, username: str) -> dict[str, str]:
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, username, password_hash, created_at)
            VALUES (?, ?, 'hash', datetime('now'))
            """,
            (user_id, username),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session)
            VALUES (?, 50, 10)
            """,
            (user_id,),
        )
        token = generate_token()
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'TokenCapTest', datetime('now'), ?, 0)
            """,
            (f"tok_{user_id}_{token[:8]}", user_id, hash_token(token), get_token_expiration()),
        )
    return {"Authorization": f"Bearer {token}"}


def test_ai_config_test_charges_calling_user_and_isolates_day_cap(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers_a = _create_user_headers("user-cap-a", "cap_user_a")
    headers_b = _create_user_headers("user-cap-b", "cap_user_b")

    _patch_learning_caps(monkeypatch, token_cap_day=12, token_cap_file=12)

    http_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        http_calls += 1
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "pong"}]}}],
                "usageMetadata": {
                    "promptTokenCount": 6,
                    "candidatesTokenCount": 4,
                    "totalTokenCount": 10,
                },
            },
        )

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(handler), **kw),
    )

    with db_session() as conn:
        default_before = conn.execute(
            "SELECT COUNT(*) AS cnt FROM ai_usage WHERE user_id = ?",
            (config.DEFAULT_USER_ID,),
        ).fetchone()["cnt"]

    with TestClient(app) as raw_client:
        res_a1 = raw_client.post(
            "/api/ai-config/test",
            headers=headers_a,
            json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake-key-a"},
        )
        assert res_a1.status_code == 200
        assert res_a1.json()["ok"] is True
        assert http_calls == 1

        with db_session() as conn:
            default_after = conn.execute(
                "SELECT COUNT(*) AS cnt FROM ai_usage WHERE user_id = ?",
                (config.DEFAULT_USER_ID,),
            ).fetchone()["cnt"]
            a_rows = conn.execute(
                "SELECT input_tokens, output_tokens, estimated FROM ai_usage WHERE user_id = ?",
                ("user-cap-a",),
            ).fetchall()
        assert default_after == default_before
        assert [(r["input_tokens"], r["output_tokens"], r["estimated"]) for r in a_rows] == [(6, 4, 0)]

        # A now has 10 used out of day cap 12; next test reserves ceil((2 + 2) * 1.5) = 6 tokens (10 + 6 > 12) -> TOKEN_BUDGET, no HTTP call
        res_a2 = raw_client.post(
            "/api/ai-config/test",
            headers=headers_a,
            json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake-key-a"},
        )
        assert res_a2.status_code == 200
        assert res_a2.json()["ok"] is False
        assert res_a2.json()["code"] == "TOKEN_BUDGET"
        assert http_calls == 1

        # B has 0 used out of day cap 12 -> B still works and is charged to B
        res_b = raw_client.post(
            "/api/ai-config/test",
            headers=headers_b,
            json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "fake-key-b"},
        )
        assert res_b.status_code == 200
        assert res_b.json()["ok"] is True
        assert http_calls == 2

        with db_session() as conn:
            b_rows = conn.execute(
                "SELECT input_tokens, output_tokens, estimated FROM ai_usage WHERE user_id = ?",
                ("user-cap-b",),
            ).fetchall()
        assert [(r["input_tokens"], r["output_tokens"], r["estimated"]) for r in b_rows] == [(6, 4, 0)]



@pytest.mark.anyio
async def test_safety_factor_ceil_and_no_reserve_release(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not hasattr(ai_guard, "reserve")
    assert not hasattr(ai_guard, "release")
    assert not hasattr(ai_guard, "settle")

    _patch_learning_caps(
        monkeypatch,
        token_cap_day=5,
        token_cap_file=100,
        ai_max_output_tokens={"generate_questions": 2048, "test_connection": 2},
        ai_chars_per_token=3,
        ai_reserve_safety_factor=1.5,
    )

    # est_input=1 (3 chars / 3), est_output=2 -> ceil((1 + 2) * 1.5) = ceil(4.5) = 5
    async def ok_call() -> str:
        return "ok"

    res = await ai_guard.run_ai_call(
        provider="gemini",
        model="gemini-2.5-flash",
        task_type="test_connection",
        prompt_chars=3,
        chunk_ids=[],
        today="2026-12-13",
        call_fn=ok_call,
    )
    assert res == "ok"

    with db_session() as conn:
        row = conn.execute(
            "SELECT input_tokens, output_tokens, estimated FROM ai_usage ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row is not None
    assert row["input_tokens"] + row["output_tokens"] == 5
    assert row["estimated"] == 1

    # Cap = 9: 5 used + 5 needed = 10 > 9 -> refused
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=9,
        token_cap_file=100,
        ai_max_output_tokens={"generate_questions": 2048, "test_connection": 2},
        ai_chars_per_token=3,
        ai_reserve_safety_factor=1.5,
    )
    with pytest.raises(ai_guard.TokenBudgetError):
        await ai_guard.run_ai_call(
            provider="gemini",
            model="gemini-2.5-flash",
            task_type="test_connection",
            prompt_chars=3,
            chunk_ids=[],
            today="2026-12-13",
            call_fn=ok_call,
        )


@pytest.mark.anyio
async def test_ollama_test_connection_releases_reservation_on_every_outcome(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_learning_caps(monkeypatch, token_cap_day=1000, token_cap_file=1000)

    outcomes: list[httpx.Response | Exception] = [
        httpx.Response(200, json={"models": []}),
        httpx.Response(500, text="server error"),
        httpx.ConnectError("connection refused"),
    ]
    called_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_urls.append(str(request.url))
        item = outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(handler), **kw),
    )

    res_ok = await ai_service.test_ai_connection(
        provider="ollama", model="qwen2.5:7b", base_url="http://localhost:11434", today="2026-12-13"
    )
    assert res_ok["ok"] is True

    res_500 = await ai_service.test_ai_connection(
        provider="ollama", model="qwen2.5:7b", base_url="http://localhost:11434", today="2026-12-13"
    )
    assert res_500["ok"] is False and res_500["code"] == "NETWORK"

    res_exc = await ai_service.test_ai_connection(
        provider="ollama", model="qwen2.5:7b", base_url="http://localhost:11434", today="2026-12-13"
    )
    assert res_exc["ok"] is False and res_exc["code"] == "NETWORK"

    assert all(url.endswith("/api/tags") for url in called_urls)
    assert len(called_urls) == 3

    with db_session() as conn:
        count = conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0]
    assert count == 0

    # Zero cap still blocks before hitting /api/tags
    _patch_learning_caps(monkeypatch, token_cap_day=0, token_cap_file=0)
    res_budget = await ai_service.test_ai_connection(
        provider="ollama", model="qwen2.5:7b", base_url="http://localhost:11434", today="2026-12-13"
    )
    assert res_budget["ok"] is False and res_budget["code"] == "TOKEN_BUDGET"
    assert len(called_urls) == 3


def _usage_payload_for(provider: str, *, include_text: bool, text: str = "", include_usage: bool = True) -> dict[str, Any]:
    if provider == "gemini":
        body: dict[str, Any] = {"candidates": [{"content": {"parts": [{"text": text}]}}] if include_text else []}
        if include_usage:
            body["usageMetadata"] = {"promptTokenCount": 70, "candidatesTokenCount": 30, "totalTokenCount": 100}
        return body
    if provider == "openai":
        body = {"choices": [{"message": {"content": text}}] if include_text else []}
        if include_usage:
            body["usage"] = {"prompt_tokens": 70, "completion_tokens": 30, "total_tokens": 100}
        return body
    body = {"message": {"content": text} if include_text else {}}
    if include_usage:
        body["prompt_eval_count"] = 70
        body["eval_count"] = 30
    return body


@pytest.mark.anyio
@pytest.mark.parametrize("provider", ["gemini", "openai", "ollama"])
async def test_settle_after_unusable_reply_and_error_with_usage_in_generate(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    _, chunks = _seed_doc_and_chunks(
        "user-0", 1, f"{provider}_unusable.txt", ["Thuật toán tìm kiếm nhị phân có độ phức tạp O(log n)."]
    )
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=200000,
        token_cap_file=200000,
        ai_max_output_tokens=200,
        ai_chars_per_token=3,
        ai_reserve_safety_factor=1.5,
    )
    ai_cfg = {
        "provider": provider,
        "model": "test-model",
        "base_url": "https://provider.invalid/v1" if provider == "openai" else "http://ollama.invalid:11434",
        "api_key": "fake-key",
    }

    mode = "no_text_200"

    def handler(request: httpx.Request) -> httpx.Response:
        if mode == "no_text_200":
            return httpx.Response(200, json=_usage_payload_for(provider, include_text=False, include_usage=True))
        if mode == "error_500_with_usage":
            return httpx.Response(500, json=_usage_payload_for(provider, include_text=False, include_usage=True))
        if mode == "error_500_no_usage":
            return httpx.Response(500, json=_usage_payload_for(provider, include_text=False, include_usage=False))
        return httpx.Response(401, json=_usage_payload_for(provider, include_text=False, include_usage=True))

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(handler), **kw),
    )

    # 1. 200 with usage and no text -> settles at (70, 30), estimated=0
    mode = "no_text_200"
    _, src, err = await ai_service.generate_questions_from_chunks("DSA", chunks, 1, ai_config=ai_cfg, today="2026-12-13")
    assert src == "offline-fallback" and err is not None and err["code"] == "BAD_OUTPUT"

    # 2. 500 with usage -> settles at (70, 30), estimated=0
    mode = "error_500_with_usage"
    _, src2, err2 = await ai_service.generate_questions_from_chunks("DSA", chunks, 1, ai_config=ai_cfg, today="2026-12-13")
    assert src2 == "offline-fallback" and err2 is not None and err2["code"] == "NETWORK"

    # 3. 500 without usage -> keeps estimate (estimated=1)
    mode = "error_500_no_usage"
    _, src3, err3 = await ai_service.generate_questions_from_chunks("DSA", chunks, 1, ai_config=ai_cfg, today="2026-12-13")
    assert src3 == "offline-fallback" and err3 is not None and err3["code"] == "NETWORK"

    prompt_chars = ai_service.estimate_generation_prompt_chars("DSA", chunks, 1, None)
    expected_est = math.ceil((ai_guard.estimate_input_tokens(prompt_chars, 3) + 200) * 1.5)

    with db_session() as conn:
        rows = conn.execute(
            "SELECT input_tokens, output_tokens, estimated FROM ai_usage ORDER BY id"
        ).fetchall()
    assert [(r["input_tokens"], r["output_tokens"], r["estimated"]) for r in rows[:2]] == [
        (70, 30, 0),
        (70, 30, 0),
    ]
    assert rows[2]["estimated"] == 1
    assert rows[2]["input_tokens"] + rows[2]["output_tokens"] == expected_est

    # 4. AUTH (for gemini/openai) releases even if usage was returned
    if provider in ("gemini", "openai"):
        mode = "auth_with_usage"
        _, _, err4 = await ai_service.generate_questions_from_chunks("DSA", chunks, 1, ai_config=ai_cfg, today="2026-12-13")
        assert err4 is not None and err4["code"] == "AUTH"
        with db_session() as conn:
            total_rows = conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0]
        assert total_rows == 3


@pytest.mark.anyio
@pytest.mark.parametrize("provider", ["gemini", "openai"])
async def test_settle_after_error_or_unusable_reply_in_test_connection(
    isolated_guard_db: Path, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    _patch_learning_caps(
        monkeypatch,
        token_cap_day=200000,
        token_cap_file=200000,
        ai_chars_per_token=3,
        ai_reserve_safety_factor=1.5,
    )
    base_url = "https://provider.invalid/v1" if provider == "openai" else None
    mode = "ok_with_usage_no_text"

    def handler(request: httpx.Request) -> httpx.Response:
        if mode == "ok_with_usage_no_text":
            return httpx.Response(200, json=_usage_payload_for(provider, include_text=False, include_usage=True))
        if mode == "err_500_with_usage":
            return httpx.Response(500, json=_usage_payload_for(provider, include_text=False, include_usage=True))
        if mode == "err_500_no_usage":
            return httpx.Response(500, json=_usage_payload_for(provider, include_text=False, include_usage=False))
        return httpx.Response(429, json=_usage_payload_for(provider, include_text=False, include_usage=True))

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        ai_service.httpx,
        "AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(handler), **kw),
    )

    mode = "ok_with_usage_no_text"
    r1 = await ai_service.test_ai_connection(
        provider=provider, model="m", base_url=base_url, api_key="k", today="2026-12-13"
    )
    assert r1["ok"] is True

    mode = "err_500_with_usage"
    r2 = await ai_service.test_ai_connection(
        provider=provider, model="m", base_url=base_url, api_key="k", today="2026-12-13"
    )
    assert r2["ok"] is False and r2["code"] == "NETWORK"

    mode = "err_500_no_usage"
    r3 = await ai_service.test_ai_connection(
        provider=provider, model="m", base_url=base_url, api_key="k", today="2026-12-13"
    )
    assert r3["ok"] is False and r3["code"] == "NETWORK"

    # QUOTA releases even if usage was returned
    mode = "quota_with_usage"
    r4 = await ai_service.test_ai_connection(
        provider=provider, model="m", base_url=base_url, api_key="k", today="2026-12-13"
    )
    assert r4["ok"] is False and r4["code"] == "QUOTA"

    # test_ai_connection reserves ceil((2 + 2) * 1.5) = 6
    with db_session() as conn:
        rows = conn.execute(
            "SELECT input_tokens, output_tokens, estimated FROM ai_usage ORDER BY id"
        ).fetchall()
    assert len(rows) == 3
    assert (rows[0]["input_tokens"], rows[0]["output_tokens"], rows[0]["estimated"]) == (70, 30, 0)
    assert (rows[1]["input_tokens"], rows[1]["output_tokens"], rows[1]["estimated"]) == (70, 30, 0)
    assert rows[2]["estimated"] == 1
    assert rows[2]["input_tokens"] + rows[2]["output_tokens"] == 6
