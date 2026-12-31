import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend.app import ai_guard, ai_service, config, database


@pytest.fixture(autouse=True)
def _isolated_ai_errors_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ai_guard.reset_breakers()
    db_path = tmp_path / "ai_errors.db"
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)
    database.init_db()

FAKE_GEMINI_KEY = "FAKE-GEMINI-KEY-SECRET-987654"
FAKE_OPENAI_KEY = "FAKE-OPENAI-KEY-SECRET-123456"

SAMPLE_CHUNKS = [
    {
        "id": 1,
        "heading": "Giới thiệu",
        "content": "Thuật toán tìm kiếm nhị phân hoạt động trên mảng đã sắp xếp với độ phức tạp O(log n).",
    }
]


def _patch_async_client(monkeypatch: pytest.MonkeyPatch, handler):
    real_async_client = httpx.AsyncClient

    def _factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(ai_service.httpx, "AsyncClient", _factory)


def _assert_no_leak(text: str, forbidden_substrings: list[str]) -> None:
    lowered = text.lower()
    assert "http://" not in lowered, f"URL leaked in detail: {text}"
    assert "https://" not in lowered, f"URL leaked in detail: {text}"
    for secret in forbidden_substrings:
        assert secret not in text, f"Secret/URL host {secret!r} leaked in detail: {text}"


@pytest.mark.anyio
async def test_gemini_generate_uses_header_not_url(monkeypatch: pytest.MonkeyPatch):
    captured: dict[str, Any] = {}
    valid_questions = json.dumps(
        [
            {
                "chunk_id": 1,
                "question": "Độ phức tạp của tìm kiếm nhị phân là gì?",
                "options": ["O(1)", "O(log n)", "O(n)", "O(n^2)"],
                "correct_index": 1,
                "explanation": "Chia đôi không gian tìm kiếm mỗi bước.",
                "why_wrong": ["Sai A", "", "Sai C", "Sai D"],
                "flashcard_front": "Độ phức tạp binary search",
                "flashcard_back": "O(log n)",
                "source_excerpt": "độ phức tạp O(log n)",
                "bloom": "understand",
            }
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": valid_questions}]}}]},
        )

    _patch_async_client(monkeypatch, handler)
    items, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=SAMPLE_CHUNKS,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": FAKE_GEMINI_KEY},
    )

    assert err is None
    assert source == "gemini:gemini-2.5-flash"
    assert len(items) == 1
    assert FAKE_GEMINI_KEY not in captured["url"]
    assert "key=" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == FAKE_GEMINI_KEY


@pytest.mark.anyio
async def test_gemini_test_connection_uses_header_not_url(monkeypatch: pytest.MonkeyPatch):
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        return httpx.Response(200, json={"candidates": []})

    _patch_async_client(monkeypatch, handler)
    res = await ai_service.test_ai_connection(
        provider="gemini",
        model="gemini-2.5-flash",
        api_key=FAKE_GEMINI_KEY,
    )

    assert res["ok"] is True
    assert FAKE_GEMINI_KEY not in captured["url"]
    assert "key=" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == FAKE_GEMINI_KEY


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status_code,expected_code",
    [
        (400, "AUTH"),
        (401, "AUTH"),
        (403, "AUTH"),
        (404, "BAD_OUTPUT"),
        (418, "BAD_OUTPUT"),
        (429, "QUOTA"),
        (500, "NETWORK"),
    ],
)
async def test_gemini_error_statuses_no_leak(
    monkeypatch: pytest.MonkeyPatch, status_code: int, expected_code: str
):
    def handler(request: httpx.Request) -> httpx.Response:
        assert FAKE_GEMINI_KEY not in str(request.url)
        return httpx.Response(
            status_code,
            text=f"upstream error key={FAKE_GEMINI_KEY} https://generativelanguage.googleapis.com",
        )

    _patch_async_client(monkeypatch, handler)

    _, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=SAMPLE_CHUNKS,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": FAKE_GEMINI_KEY},
    )
    assert source == "offline-fallback"
    assert err is not None
    assert err["code"] == expected_code
    assert str(status_code) in err["detail"]
    _assert_no_leak(err["detail"], [FAKE_GEMINI_KEY, "generativelanguage.googleapis.com"])

    conn_res = await ai_service.test_ai_connection(
        provider="gemini",
        model="gemini-2.5-flash",
        api_key=FAKE_GEMINI_KEY,
    )
    assert conn_res["ok"] is False
    assert conn_res["code"] == expected_code
    assert str(status_code) in conn_res["detail"]
    _assert_no_leak(conn_res["detail"], [FAKE_GEMINI_KEY, "generativelanguage.googleapis.com"])


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status_code,expected_code",
    [
        (400, "BAD_OUTPUT"),
        (401, "AUTH"),
        (403, "AUTH"),
        (404, "BAD_OUTPUT"),
        (418, "BAD_OUTPUT"),
        (429, "QUOTA"),
        (500, "NETWORK"),
    ],
)
async def test_openai_error_statuses_no_leak(
    monkeypatch: pytest.MonkeyPatch, status_code: int, expected_code: str
):
    base_url = "https://openai-proxy.invalid/v1"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            text=f"error {FAKE_OPENAI_KEY} {base_url}",
        )

    _patch_async_client(monkeypatch, handler)

    _, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=SAMPLE_CHUNKS,
        count=1,
        ai_config={
            "provider": "openai",
            "model": "gpt-4o-mini",
            "base_url": base_url,
            "api_key": FAKE_OPENAI_KEY,
        },
    )
    assert source == "offline-fallback"
    assert err is not None
    assert err["code"] == expected_code
    assert str(status_code) in err["detail"]
    _assert_no_leak(err["detail"], [FAKE_OPENAI_KEY, "openai-proxy.invalid"])

    conn_res = await ai_service.test_ai_connection(
        provider="openai",
        model="gpt-4o-mini",
        base_url=base_url,
        api_key=FAKE_OPENAI_KEY,
    )
    assert conn_res["ok"] is False
    assert conn_res["code"] == expected_code
    assert str(status_code) in conn_res["detail"]
    _assert_no_leak(conn_res["detail"], [FAKE_OPENAI_KEY, "openai-proxy.invalid"])


@pytest.mark.anyio
@pytest.mark.parametrize(
    "status_code,expected_gen_code",
    [
        (400, "BAD_OUTPUT"),
        (401, "BAD_OUTPUT"),
        (403, "BAD_OUTPUT"),
        (404, "BAD_OUTPUT"),
        (418, "BAD_OUTPUT"),
        (429, "BAD_OUTPUT"),
        (500, "NETWORK"),
    ],
)
async def test_ollama_error_statuses_no_leak(
    monkeypatch: pytest.MonkeyPatch, status_code: int, expected_gen_code: str
):
    base_url = "http://ollama-host.invalid:11434"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=f"ollama fail {base_url}")

    _patch_async_client(monkeypatch, handler)

    _, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=SAMPLE_CHUNKS,
        count=1,
        ai_config={"provider": "ollama", "model": "qwen2.5:7b", "base_url": base_url},
    )
    assert source == "offline-fallback"
    assert err is not None
    assert err["code"] == expected_gen_code
    assert str(status_code) in err["detail"]
    _assert_no_leak(err["detail"], ["ollama-host.invalid"])

    conn_res = await ai_service.test_ai_connection(
        provider="ollama",
        model="qwen2.5:7b",
        base_url=base_url,
    )
    assert conn_res["ok"] is False
    assert conn_res["code"] == "NETWORK"
    assert str(status_code) in conn_res["detail"]
    _assert_no_leak(conn_res["detail"], ["ollama-host.invalid"])


@pytest.mark.anyio
@pytest.mark.parametrize("provider", ["gemini", "openai", "ollama"])
@pytest.mark.parametrize(
    "body_bytes",
    [
        f"not json {FAKE_GEMINI_KEY} {FAKE_OPENAI_KEY} https://leak.invalid".encode(),
        json.dumps({"unexpected": FAKE_GEMINI_KEY}).encode(),
    ],
)
async def test_malformed_200_body_no_leak(
    monkeypatch: pytest.MonkeyPatch, provider: str, body_bytes: bytes
):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body_bytes, headers={"Content-Type": "application/json"})

    _patch_async_client(monkeypatch, handler)

    ai_config = {
        "provider": provider,
        "model": "test-model",
        "base_url": "https://provider-host.invalid/v1",
        "api_key": FAKE_GEMINI_KEY if provider == "gemini" else FAKE_OPENAI_KEY,
    }
    _, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=SAMPLE_CHUNKS,
        count=1,
        ai_config=ai_config,
    )
    assert source == "offline-fallback"
    assert err is not None
    assert err["code"] == "BAD_OUTPUT"
    _assert_no_leak(
        err["detail"],
        [FAKE_GEMINI_KEY, FAKE_OPENAI_KEY, "provider-host.invalid", "leak.invalid", "Expecting value"],
    )


@pytest.mark.anyio
@pytest.mark.parametrize("provider", ["gemini", "openai", "ollama"])
async def test_200_invalid_question_json_text_no_exc_leak(
    monkeypatch: pytest.MonkeyPatch, provider: str
):
    bad_text = f"not a json array {FAKE_GEMINI_KEY} {FAKE_OPENAI_KEY}"

    def handler(request: httpx.Request) -> httpx.Response:
        payload: dict[str, Any]
        if provider == "gemini":
            payload = {"candidates": [{"content": {"parts": [{"text": bad_text}]}}]}
        elif provider == "openai":
            payload = {"choices": [{"message": {"content": bad_text}}]}
        else:
            payload = {"message": {"content": bad_text}}
        return httpx.Response(200, json=payload)

    _patch_async_client(monkeypatch, handler)

    ai_config = {
        "provider": provider,
        "model": "test-model",
        "base_url": "https://provider-host.invalid/v1",
        "api_key": FAKE_GEMINI_KEY if provider == "gemini" else FAKE_OPENAI_KEY,
    }
    _, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=SAMPLE_CHUNKS,
        count=1,
        ai_config=ai_config,
    )
    assert source == "offline-fallback"
    assert err is not None
    assert err["code"] == "BAD_OUTPUT"
    _assert_no_leak(
        err["detail"],
        [FAKE_GEMINI_KEY, FAKE_OPENAI_KEY, "provider-host.invalid", "AI không trả về mảng JSON hợp lệ"],
    )


@pytest.mark.anyio
async def test_unexpected_exception_does_not_leak_str_exc(monkeypatch: pytest.MonkeyPatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise RuntimeError(f"boom https://secret-host.invalid?key={FAKE_GEMINI_KEY}")

    _patch_async_client(monkeypatch, handler)

    _, _, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=SAMPLE_CHUNKS,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": FAKE_GEMINI_KEY},
    )
    assert err is not None
    assert err["code"] == "BAD_OUTPUT"
    _assert_no_leak(err["detail"], [FAKE_GEMINI_KEY, "secret-host.invalid", "boom"])

    conn_res = await ai_service.test_ai_connection(
        provider="gemini",
        model="gemini-2.5-flash",
        api_key=FAKE_GEMINI_KEY,
    )
    assert conn_res["ok"] is False
    assert conn_res["code"] == "BAD_OUTPUT"
    _assert_no_leak(conn_res["detail"], [FAKE_GEMINI_KEY, "secret-host.invalid", "boom"])

    conn_openai = await ai_service.test_ai_connection(
        provider="openai",
        model="gpt-4o-mini",
        base_url="https://secret-host.invalid/v1",
        api_key=FAKE_OPENAI_KEY,
    )
    assert conn_openai["ok"] is False
    assert conn_openai["code"] == "BAD_OUTPUT"
    _assert_no_leak(conn_openai["detail"], [FAKE_OPENAI_KEY, "secret-host.invalid", "boom"])


@pytest.mark.anyio
@pytest.mark.parametrize(
    "exc_factory",
    [
        lambda req: httpx.ConnectError("connect fail https://secret.invalid", request=req),
        lambda req: httpx.ConnectTimeout("connect timeout https://secret.invalid", request=req),
        lambda req: httpx.PoolTimeout("pool timeout https://secret.invalid", request=req),
        lambda req: httpx.UnsupportedProtocol("bad proto https://secret.invalid", request=req),
        lambda req: httpx.ReadTimeout("read timeout https://secret.invalid", request=req),
        lambda req: httpx.WriteTimeout("write timeout https://secret.invalid", request=req),
        lambda req: httpx.ReadError("read error https://secret.invalid", request=req),
        lambda req: httpx.WriteError("write error https://secret.invalid", request=req),
        lambda req: httpx.RemoteProtocolError("proto error https://secret.invalid", request=req),
    ],
)
async def test_all_network_exceptions_map_to_network_without_leak(
    monkeypatch: pytest.MonkeyPatch, exc_factory
):
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc_factory(request)

    _patch_async_client(monkeypatch, handler)
    _, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=SAMPLE_CHUNKS,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": FAKE_GEMINI_KEY},
    )
    assert source == "offline-fallback"
    assert err is not None
    assert err["code"] == "NETWORK"
    _assert_no_leak(err["detail"], [FAKE_GEMINI_KEY, "secret.invalid"])
