"""Single-gate AI guard: per-loop asyncio.Lock, token caps, usage recording, breaker, and TCP probe."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
import weakref
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, Decimal
from typing import TypeVar
from urllib.parse import urlparse

import httpx

from . import clock, config, learning_config
from .database import db_session

T = TypeVar("T")

INTERACTIVE_LOCK_TIMEOUT = 5.0
BREAKER_OPEN_SECONDS = 60.0
TCP_CHECK_TIMEOUT_SECONDS = 2.0

UNSENT_HTTPX_EXCEPTIONS = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.UnsupportedProtocol,
)

_PROXY_ENV_KEYS = (
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)


class TokenBudgetError(Exception):
    """Raised when an AI call would exceed daily or per-file token caps."""

    def __init__(self, detail: str, code: str = "TOKEN_BUDGET") -> None:
        self.code = code
        self.detail = detail
        super().__init__(detail)


class AIBusyError(Exception):
    """Raised when an interactive AI call times out waiting for the single AI lock."""

    def __init__(
        self,
        detail: str = "Hệ thống AI đang bận xử lý yêu cầu khác, vui lòng thử lại sau.",
        code: str = "AI_BUSY",
    ) -> None:
        self.code = code
        self.detail = detail
        super().__init__(detail)


class CircuitOpenError(Exception):
    """Raised when the per-host circuit breaker is open."""

    def __init__(
        self,
        detail: str,
        *,
        remaining_seconds: float,
        host_key: str,
        code: str = "NETWORK",
    ) -> None:
        self.code = code
        self.detail = detail
        self.remaining_seconds = remaining_seconds
        self.host_key = host_key
        super().__init__(detail)


@dataclass(frozen=True)
class TokenUsage:
    """Real token counts reported by an AI provider call."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class CallOutcomeMeta:
    """Internal metadata about the most recent AI generation call."""

    after_send: bool = False
    postponed_host: str | None = None
    postponed_seconds: float | None = None


_LOOP_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)
_BREAKER_UNTIL: dict[str, float] = {}
_OLLAMA_NO_THINK_URLS: set[str] = set()

_LAST_AI_USAGE: ContextVar[TokenUsage | None] = ContextVar("last_ai_usage", default=None)
_CURRENT_JOB_ID: ContextVar[str | None] = ContextVar("current_ai_job_id", default=None)
_LAST_CALL_META: ContextVar[CallOutcomeMeta | None] = ContextVar("last_ai_call_meta", default=None)


def _get_loop_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _LOOP_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _LOOP_LOCKS[loop] = lock
    return lock


async def _acquire_loop_lock(lock: asyncio.Lock, timeout: float | None) -> None:
    if timeout is None:
        await lock.acquire()
        return

    acquired = False

    async def _do_acquire() -> None:
        nonlocal acquired
        await lock.acquire()
        acquired = True

    try:
        await asyncio.wait_for(_do_acquire(), timeout=timeout)
    except TimeoutError as exc:
        if acquired:
            lock.release()
        raise AIBusyError() from exc


def _is_nonneg_int(val: object) -> bool:
    return not isinstance(val, bool) and isinstance(val, int) and val >= 0


def report_usage(
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    total_tokens: int | None = None,
) -> None:
    """Record provider token usage for the current async AI call via ContextVar."""
    inp = input_tokens if _is_nonneg_int(input_tokens) else None
    out = output_tokens if _is_nonneg_int(output_tokens) else None
    tot = total_tokens if _is_nonneg_int(total_tokens) else None
    if inp is None and out is None and tot is None:
        return
    _LAST_AI_USAGE.set(TokenUsage(input_tokens=inp, output_tokens=out, total_tokens=tot))


def reset_usage_context() -> Token[TokenUsage | None]:
    """Reset the current usage ContextVar before a provider call and return its restore token."""
    return _LAST_AI_USAGE.set(None)


def get_reported_usage() -> TokenUsage | None:
    """Return the token usage reported during the current provider call, if any."""
    return _LAST_AI_USAGE.get()


def restore_usage_context(token: Token[TokenUsage | None]) -> None:
    """Restore the usage ContextVar to its prior state."""
    _LAST_AI_USAGE.reset(token)


@contextmanager
def job_context(job_id: str | None) -> Iterator[None]:
    """Bind the active background job_id into a ContextVar for ai_usage attribution."""
    token = _CURRENT_JOB_ID.set(job_id)
    try:
        yield
    finally:
        _CURRENT_JOB_ID.reset(token)


def get_current_job_id() -> str | None:
    """Return the active background job_id if inside job_context, else None."""
    return _CURRENT_JOB_ID.get()


def set_last_call_meta(meta: CallOutcomeMeta | None) -> None:
    """Store call outcome metadata in the current ContextVar."""
    _LAST_CALL_META.set(meta)


def get_last_call_meta() -> CallOutcomeMeta | None:
    """Return call outcome metadata for the most recent AI call."""
    return _LAST_CALL_META.get()


def reset_last_call_meta() -> None:
    """Clear call outcome metadata in the current ContextVar."""
    _LAST_CALL_META.set(None)


def resolve_host_port(provider: str, base_url: str | None = None) -> tuple[str, int]:
    """Resolve target (host, port) for the given provider and optional base_url."""
    norm = (provider or "offline").strip().lower()
    if norm == "gemini":
        return ("generativelanguage.googleapis.com", 443)
    if norm == "openai":
        raw_url = (base_url or "https://api.openai.com/v1").strip()
        parsed = urlparse(raw_url if "://" in raw_url else f"https://{raw_url}")
        host = (parsed.hostname or "api.openai.com").lower()
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return (host, port)
    raw_url = (base_url or "http://localhost:11434").strip()
    parsed = urlparse(raw_url if "://" in raw_url else f"http://{raw_url}")
    host = (parsed.hostname or "localhost").lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return (host, port)


def resolve_host_key(provider: str, base_url: str | None = None) -> str:
    """Return normalized host:port key for breaker tracking."""
    host, port = resolve_host_port(provider, base_url)
    return f"{host}:{port}"


def is_breaker_open(host_key: str) -> float | None:
    """Return remaining seconds if the breaker for host_key is open, else None."""
    deadline = _BREAKER_UNTIL.get(host_key)
    if deadline is None:
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        _BREAKER_UNTIL.pop(host_key, None)
        return None
    return remaining


def open_breaker(host_key: str, seconds: float = BREAKER_OPEN_SECONDS) -> float:
    """Open the in-memory circuit breaker for host_key for the given duration."""
    duration = max(0.1, float(seconds))
    _BREAKER_UNTIL[host_key] = time.monotonic() + duration
    return duration


def close_breaker(host_key: str) -> bool:
    """Close the in-memory circuit breaker for host_key if open."""
    return _BREAKER_UNTIL.pop(host_key, None) is not None


def reset_breakers() -> None:
    """Clear all in-memory circuit breakers (intended for tests)."""
    _BREAKER_UNTIL.clear()


def _normalize_ollama_url(base_url: str | None) -> str:
    return (base_url or "http://localhost:11434").strip().rstrip("/").lower()


def is_ollama_think_disabled(base_url: str | None) -> bool:
    """Return True if this Ollama base_url previously rejected the 'think' parameter."""
    return _normalize_ollama_url(base_url) in _OLLAMA_NO_THINK_URLS


def mark_ollama_think_disabled(base_url: str | None) -> None:
    """Remember in memory that this Ollama base_url rejects the 'think' parameter."""
    _OLLAMA_NO_THINK_URLS.add(_normalize_ollama_url(base_url))


def reset_ollama_think_cache() -> None:
    """Clear remembered Ollama base_urls that reject 'think' (intended for tests)."""
    _OLLAMA_NO_THINK_URLS.clear()


def has_proxy_config() -> bool:
    """Return True if any standard HTTP(S)/ALL proxy environment variable is configured."""
    return any(bool(os.getenv(k, "").strip()) for k in _PROXY_ENV_KEYS)


async def check_tcp_connectivity(
    host: str,
    port: int,
    timeout: float = TCP_CHECK_TIMEOUT_SECONDS,
) -> bool:
    """Perform one async TCP connectivity check unless proxy env vars are configured."""
    if has_proxy_config():
        return True
    writer: asyncio.StreamWriter | None = None
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout)
        return True
    except (OSError, TimeoutError):
        return False
    finally:
        if writer is not None:
            writer.close()
            with suppress(Exception):
                await writer.wait_closed()


def estimate_input_tokens(char_count: int, chars_per_token: int) -> int:
    """Conservatively estimate input tokens from character count (rounding up)."""
    if char_count <= 0:
        return 0
    step = max(1, int(chars_per_token))
    return (int(char_count) + step - 1) // step


def resolve_usage_date(today: str | date | None = None) -> str:
    """Return local YYYY-MM-DD date string or the explicit test date."""
    if today is None:
        return clock.today_str()
    if isinstance(today, date):
        return today.strftime("%Y-%m-%d")
    return str(today)


def _resolve_chunk_context(
    conn: sqlite3.Connection,
    chunk_ids: list[int] | None,
    explicit_user_id: str | None,
) -> tuple[str, int | None]:
    default_uid = explicit_user_id if explicit_user_id is not None else config.DEFAULT_USER_ID
    clean_ids = sorted(
        {cid for cid in (chunk_ids or []) if isinstance(cid, int) and not isinstance(cid, bool)}
    )
    if not clean_ids:
        return default_uid, None

    rows = conn.execute(
        """
        SELECT id, user_id, document_id
        FROM chunks
        WHERE id IN (SELECT CAST(value AS INTEGER) FROM json_each(?))
        """,
        (json.dumps(clean_ids),),
    ).fetchall()
    if not rows:
        return default_uid, None

    if explicit_user_id is not None:
        user_id = explicit_user_id
    else:
        user_ids = {str(r["user_id"]) for r in rows if r["user_id"]}
        user_id = next(iter(user_ids)) if len(user_ids) == 1 else config.DEFAULT_USER_ID

    doc_ids = {r["document_id"] for r in rows}
    if len(rows) == len(clean_ids) and len(doc_ids) == 1:
        only_doc = next(iter(doc_ids))
        document_id = int(only_doc) if only_doc is not None else None
    else:
        document_id = None

    return user_id, document_id


def _normalize_usage(usage: TokenUsage) -> tuple[int, int] | None:
    inp = usage.input_tokens if _is_nonneg_int(usage.input_tokens) else None
    out = usage.output_tokens if _is_nonneg_int(usage.output_tokens) else None
    tot = usage.total_tokens if _is_nonneg_int(usage.total_tokens) else None

    if inp is not None and out is not None:
        if tot is not None and tot > inp + out:
            return inp, tot - inp
        return inp, out
    if tot is not None:
        if inp is not None and tot >= inp:
            return inp, tot - inp
        if out is not None and tot >= out:
            return tot - out, out
        return tot, 0
    if inp is not None or out is not None:
        return inp or 0, out or 0
    return None


def _check_caps_and_compute_estimate(
    *,
    task_type: str,
    prompt_chars: int,
    chunk_ids: list[int] | None,
    today: str | date | None,
    user_id: str | None,
) -> tuple[str, str, int | None, int, int]:
    """Check daily & per-file caps and return (user_id, usage_date, doc_id, est_in, est_out)."""
    try:
        cfg = learning_config.load_learning_config()
        day_cap = int(cfg["token_cap_day"])
        file_cap = int(cfg["token_cap_file"])
        chars_per_token = int(cfg["ai_chars_per_token"])
        safety_factor = Decimal(str(cfg["ai_reserve_safety_factor"]))
        output_limits = cfg["ai_max_output_tokens"]
        if task_type not in output_limits:
            raise ValueError(f"Unknown ai_max_output_tokens task_type: {task_type}")
        est_output = int(output_limits[task_type])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise TokenBudgetError("Không thể kiểm tra hạn mức token AI.") from exc

    est_input = estimate_input_tokens(prompt_chars, chars_per_token)
    est_total = int(
        (Decimal(est_input + est_output) * safety_factor).to_integral_value(rounding=ROUND_CEILING)
    )
    est_in_scaled = int(
        (Decimal(est_input) * safety_factor).to_integral_value(rounding=ROUND_CEILING)
    )
    est_out_scaled = est_total - est_in_scaled
    usage_date = resolve_usage_date(today)

    try:
        with db_session() as conn:
            resolved_user_id, resolved_doc_id = _resolve_chunk_context(conn, chunk_ids, user_id)

            day_row = conn.execute(
                """
                SELECT COALESCE(SUM(input_tokens + output_tokens), 0) AS used
                FROM ai_usage
                WHERE user_id = ? AND usage_date = ?
                """,
                (resolved_user_id, usage_date),
            ).fetchone()
            day_used = int(day_row["used"]) if day_row else 0
            if day_used + est_total > day_cap:
                raise TokenBudgetError(
                    f"Đã vượt trần token AI theo ngày ({day_used}/{day_cap} token). "
                    "Ứng dụng chuyển sang câu hỏi offline."
                )

            if resolved_doc_id is not None:
                file_row = conn.execute(
                    """
                    SELECT COALESCE(SUM(input_tokens + output_tokens), 0) AS used
                    FROM ai_usage
                    WHERE user_id = ? AND document_id = ? AND usage_date = ?
                    """,
                    (resolved_user_id, resolved_doc_id, usage_date),
                ).fetchone()
                file_used = int(file_row["used"]) if file_row else 0
                if file_used + est_total > file_cap:
                    raise TokenBudgetError(
                        f"Đã vượt trần token AI cho tài liệu này hôm nay ({file_used}/{file_cap} token). "
                        "Ứng dụng chuyển sang câu hỏi offline."
                    )
    except TokenBudgetError:
        raise
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError) as exc:
        raise TokenBudgetError("Không thể kiểm tra hạn mức token AI.") from exc

    return resolved_user_id, usage_date, resolved_doc_id, est_in_scaled, est_out_scaled


def _insert_ai_usage_row(
    *,
    user_id: str,
    usage_date: str,
    job_id: str | None,
    document_id: int | None,
    provider: str,
    model: str | None,
    input_tokens: int,
    output_tokens: int,
    estimated: int,
    task_type: str | None = None,
) -> None:
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO ai_usage (
                user_id, usage_date, job_id, document_id, provider, model,
                input_tokens, output_tokens, estimated, task_type
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                usage_date,
                job_id,
                document_id,
                provider,
                model,
                input_tokens,
                output_tokens,
                estimated,
                task_type,
            ),
        )


def _record_outcome_usage(
    *,
    resolved_user_id: str,
    usage_date: str,
    effective_job_id: str | None,
    resolved_doc_id: int | None,
    norm_provider: str,
    model: str | None,
    task_type: str,
    est_in_scaled: int,
    est_out_scaled: int,
    reported_usage: TokenUsage | None,
    record_usage: bool,
    exc: BaseException | None,
    host_key: str,
) -> None:
    if exc is None:
        if not record_usage:
            return
        normalized = _normalize_usage(reported_usage) if reported_usage is not None else None
        if normalized is not None:
            inp, out = normalized
            _insert_ai_usage_row(
                user_id=resolved_user_id,
                usage_date=usage_date,
                job_id=effective_job_id,
                document_id=resolved_doc_id,
                provider=norm_provider,
                model=model,
                input_tokens=inp,
                output_tokens=out,
                estimated=0,
                task_type=task_type,
            )
        else:
            _insert_ai_usage_row(
                user_id=resolved_user_id,
                usage_date=usage_date,
                job_id=effective_job_id,
                document_id=resolved_doc_id,
                provider=norm_provider,
                model=model,
                input_tokens=est_in_scaled,
                output_tokens=est_out_scaled,
                estimated=1,
                task_type=task_type,
            )
        set_last_call_meta(CallOutcomeMeta(after_send=False))
        return

    err_code = getattr(exc, "code", None)
    if err_code in ("AUTH", "QUOTA"):
        set_last_call_meta(CallOutcomeMeta(after_send=False))
        return

    is_unsent = isinstance(exc, UNSENT_HTTPX_EXCEPTIONS) or bool(getattr(exc, "not_sent", False))
    if is_unsent:
        should_open_breaker = isinstance(exc, UNSENT_HTTPX_EXCEPTIONS) or bool(
            getattr(exc, "open_breaker", False)
        )
        if should_open_breaker:
            remaining = open_breaker(host_key, BREAKER_OPEN_SECONDS)
            set_last_call_meta(
                CallOutcomeMeta(
                    after_send=False,
                    postponed_host=host_key,
                    postponed_seconds=remaining,
                )
            )
        else:
            set_last_call_meta(CallOutcomeMeta(after_send=False))
        return

    is_sent = isinstance(exc, httpx.HTTPError) or bool(getattr(exc, "sent", False))
    if is_sent:
        set_last_call_meta(CallOutcomeMeta(after_send=True))
        if not record_usage:
            return
        normalized = _normalize_usage(reported_usage) if reported_usage is not None else None
        if normalized is not None:
            inp, out = normalized
            _insert_ai_usage_row(
                user_id=resolved_user_id,
                usage_date=usage_date,
                job_id=effective_job_id,
                document_id=resolved_doc_id,
                provider=norm_provider,
                model=model,
                input_tokens=inp,
                output_tokens=out,
                estimated=0,
                task_type=task_type,
            )
        else:
            _insert_ai_usage_row(
                user_id=resolved_user_id,
                usage_date=usage_date,
                job_id=effective_job_id,
                document_id=resolved_doc_id,
                provider=norm_provider,
                model=model,
                input_tokens=est_in_scaled,
                output_tokens=est_out_scaled,
                estimated=1,
                task_type=task_type,
            )
        return

    # Non-HTTP internal exception before response (e.g. mocked test exception)
    set_last_call_meta(CallOutcomeMeta(after_send=False))


async def run_ai_call(
    *,
    provider: str,
    model: str | None = None,
    base_url: str | None = None,
    task_type: str = "generate_questions",
    prompt_chars: int = 0,
    chunk_ids: list[int] | None = None,
    today: str | date | None = None,
    job_id: str | None = None,
    user_id: str | None = None,
    lock_timeout: float | None = INTERACTIVE_LOCK_TIMEOUT,
    bypass_breaker: bool = False,
    record_usage: bool = True,
    call_fn: Callable[[], Awaitable[T]],
) -> T:
    """Run one AI call under the per-event-loop asyncio.Lock: check caps -> call -> record."""
    norm_provider = (provider or "offline").strip().lower()
    if norm_provider == "offline":
        return await call_fn()

    host_key = resolve_host_key(norm_provider, base_url)
    if not bypass_breaker:
        remaining = is_breaker_open(host_key)
        if remaining is not None:
            set_last_call_meta(
                CallOutcomeMeta(
                    after_send=False,
                    postponed_host=host_key,
                    postponed_seconds=remaining,
                )
            )
            raise CircuitOpenError(
                "Kết nối AI tạm thời gián đoạn, vui lòng thử lại sau.",
                remaining_seconds=remaining,
                host_key=host_key,
            )

    lock = _get_loop_lock()
    await _acquire_loop_lock(lock, lock_timeout)
    try:
        if not bypass_breaker:
            remaining = is_breaker_open(host_key)
            if remaining is not None:
                set_last_call_meta(
                    CallOutcomeMeta(
                        after_send=False,
                        postponed_host=host_key,
                        postponed_seconds=remaining,
                    )
                )
                raise CircuitOpenError(
                    "Kết nối AI tạm thời gián đoạn, vui lòng thử lại sau.",
                    remaining_seconds=remaining,
                    host_key=host_key,
                )

        (
            resolved_user_id,
            usage_date,
            resolved_doc_id,
            est_in_scaled,
            est_out_scaled,
        ) = _check_caps_and_compute_estimate(
            task_type=task_type,
            prompt_chars=prompt_chars,
            chunk_ids=chunk_ids,
            today=today,
            user_id=user_id,
        )
        effective_job_id = job_id if job_id is not None else _CURRENT_JOB_ID.get()

        usage_tok = reset_usage_context()
        caught_exc: BaseException | None = None
        try:
            return await call_fn()
        except BaseException as exc:
            caught_exc = exc
            raise
        finally:
            reported_usage = get_reported_usage()
            restore_usage_context(usage_tok)
            _record_outcome_usage(
                resolved_user_id=resolved_user_id,
                usage_date=usage_date,
                effective_job_id=effective_job_id,
                resolved_doc_id=resolved_doc_id,
                norm_provider=norm_provider,
                model=model,
                task_type=task_type,
                est_in_scaled=est_in_scaled,
                est_out_scaled=est_out_scaled,
                reported_usage=reported_usage,
                record_usage=record_usage,
                exc=caught_exc,
                host_key=host_key,
            )
    finally:
        lock.release()
