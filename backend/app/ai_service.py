"""AI question generation, cross-check, and connection test service routed through ai_guard."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlparse

import httpx

from . import ai_guard, database, learning_config, progress_page
from . import config as app_config
from .database import db_session
from .logic import question_mix
from .logic.organize import resolve_chapter
from .logic.qgen import generate_offline_questions
from .logic.question_prompts import CHECK_PROMPT, GENERATE_PROMPT
from .logic.qvalidate import validate_ai_questions

SYSTEM_PROMPT = GENERATE_PROMPT

_GEMINI_THINKING_MINIMAL_MODELS = frozenset(
    {
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
    }
)
_GEMINI_THINKING_LOW_MODELS = frozenset(
    {
        "gemini-3.8-flash",
        "gemini-3.1-pro-preview",
        "gemini-3-pro-preview",
        "gemini-4-carbon",
        "gemini-4-argon",
        "gemini-4-neon",
        "gemini-4-hydrogen",
    }
)
_GEMINI_THINKING_BUDGET_ZERO_MODELS = frozenset({"gemini-2.5-flash-lite"})

_OPENAI_REASONING_NONE_MODELS = frozenset({"gpt-5.5", "gpt-6-sol"})
_OPENAI_REASONING_LOW_MODELS = frozenset({"gpt-6.1-sol", "gpt-6.3-astra"})

_STAGE_LABELS = {
    "new": "chương mới",
    "learning": "chương đang học",
    "known": "chương đã thuộc",
}

_TIMEOUTS_SECONDS: dict[str, dict[str, float]] = {
    "generate_questions": {"gemini": 90.0, "openai": 90.0, "ollama": 180.0},
    "check_questions": {"gemini": 45.0, "openai": 45.0, "ollama": 60.0},
}


@dataclass(frozen=True)
class _AICallOptions:
    system_prompt: str = GENERATE_PROMPT
    temperature: float = 0.4
    task_type: str = "generate_questions"


_LAST_CALL_TRUNCATED: ContextVar[bool] = ContextVar("last_ai_call_truncated", default=False)
_CURRENT_CALL_OPTIONS: ContextVar[_AICallOptions | None] = ContextVar(
    "current_ai_call_options",
    default=None,
)


def _get_call_options() -> _AICallOptions:
    return _CURRENT_CALL_OPTIONS.get() or _AICallOptions()


class AIServiceError(Exception):
    """Structured AI provider error without leaking secrets or URLs."""

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        not_sent: bool = False,
        sent: bool = False,
        open_breaker: bool = False,
    ) -> None:
        self.code = code
        self.detail = detail
        self.not_sent = not_sent
        self.sent = sent
        self.open_breaker = open_breaker
        super().__init__(detail)


def _extract_json_array(raw_text: str) -> list[dict[str, Any]]:
    text = raw_text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("AI không trả về mảng JSON hợp lệ.")
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, list):
        raise TypeError("JSON trả về không phải dạng list.")
    return parsed


def _generate_offline_fallback(
    chunks: list[dict[str, Any]],
    count: int,
    existing_questions: list[str] | None = None,
) -> list[dict[str, Any]]:
    return generate_offline_questions(chunks, count, existing_questions=existing_questions)


def _map_http_status_error(
    provider_label: str,
    status_code: int,
    auth_statuses: tuple[int, ...],
    check_quota: bool = True,
) -> tuple[str, str] | None:
    """Map non-2xx HTTP status codes to fixed Vietnamese error details without exposing URLs or keys."""
    if 200 <= status_code < 300:
        return None
    if status_code in auth_statuses:
        return (
            "AUTH",
            f"API key {provider_label} không hợp lệ hoặc bị từ chối truy cập (HTTP {status_code}).",
        )
    if check_quota and status_code == 429:
        return ("QUOTA", f"Hạn mức {provider_label} API đã hết (HTTP {status_code}).")
    if status_code >= 500:
        return ("NETWORK", f"Máy chủ {provider_label} gặp sự cố (HTTP {status_code}).")
    return ("BAD_OUTPUT", f"{provider_label} trả về lỗi không mong muốn (HTTP {status_code}).")


def _get_max_output_tokens(task_type: str = "generate_questions") -> int:
    cfg = learning_config.load_learning_config()
    return int(cfg["ai_max_output_tokens"][task_type])


def _get_call_timeout(provider: str, task_type: str) -> float:
    by_task = _TIMEOUTS_SECONDS.get(task_type, _TIMEOUTS_SECONDS["generate_questions"])
    return by_task.get(provider, 90.0)


def _is_openai_official_host(base_url: str | None) -> bool:
    raw = (base_url or "https://api.openai.com/v1").strip()
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    return (parsed.hostname or "").lower() == "api.openai.com"


def _apply_gemini_thinking(gen_config: dict[str, Any], model: str) -> None:
    if model in _GEMINI_THINKING_MINIMAL_MODELS:
        gen_config["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
    elif model in _GEMINI_THINKING_LOW_MODELS:
        gen_config["thinkingConfig"] = {"thinkingLevel": "LOW"}
    elif model in _GEMINI_THINKING_BUDGET_ZERO_MODELS:
        gen_config["thinkingConfig"] = {"thinkingBudget": 0}


def _apply_openai_thinking_and_limit(
    payload: dict[str, Any],
    *,
    model: str,
    base_url: str | None,
    max_tokens: int,
    include_thinking: bool,
) -> None:
    if _is_openai_official_host(base_url):
        payload["max_completion_tokens"] = max_tokens
        if include_thinking:
            if model in _OPENAI_REASONING_NONE_MODELS:
                payload["reasoning_effort"] = "none"
            elif model in _OPENAI_REASONING_LOW_MODELS:
                payload["reasoning_effort"] = "low"
    else:
        payload["max_tokens"] = max_tokens


def _parse_json_dict(resp: httpx.Response) -> dict[str, Any] | None:
    try:
        data = resp.json()
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _extract_provider_usage(provider: str, data: dict[str, Any] | None) -> ai_guard.TokenUsage | None:
    if not isinstance(data, dict):
        return None
    if provider == "gemini":
        meta = data.get("usageMetadata")
        if not isinstance(meta, dict):
            return None
        return ai_guard.TokenUsage(
            input_tokens=meta.get("promptTokenCount"),
            output_tokens=meta.get("candidatesTokenCount"),
            total_tokens=meta.get("totalTokenCount"),
        )
    if provider == "openai":
        meta = data.get("usage")
        if not isinstance(meta, dict):
            return None
        return ai_guard.TokenUsage(
            input_tokens=meta.get("prompt_tokens"),
            output_tokens=meta.get("completion_tokens"),
            total_tokens=meta.get("total_tokens"),
        )
    if provider == "ollama":
        return ai_guard.TokenUsage(
            input_tokens=data.get("prompt_eval_count"),
            output_tokens=data.get("eval_count"),
        )
    return None


def _report_provider_usage(provider: str, data: dict[str, Any] | None) -> None:
    usage = _extract_provider_usage(provider, data)
    if usage is not None:
        ai_guard.report_usage(
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            total_tokens=usage.total_tokens,
        )


def _resolve_chunk_stages(
    chunks: Sequence[dict[str, Any]],
    known_chapter_pct: int,
) -> tuple[list[str], dict[int, str], dict[str, str]]:
    """Resolve chapter names and learning stages for chunks via progress_page.chapters_by_subject."""
    chunk_ids = sorted(
        {
            int(c["id"])
            for c in chunks
            if isinstance(c, dict) and isinstance(c.get("id"), int) and not isinstance(c.get("id"), bool)
        }
    )

    db_chunk_rows: dict[int, tuple[str, int, str]] = {}
    stage_maps: dict[tuple[str, int], dict[str, str]] = {}

    if chunk_ids and database.DB_PATH.exists():
        try:
            with db_session() as conn:
                rows = conn.execute(
                    """
                    SELECT id, user_id, subject_id, chapter
                    FROM chunks
                    WHERE id IN (SELECT CAST(value AS INTEGER) FROM json_each(?))
                    """,
                    (json.dumps(chunk_ids),),
                ).fetchall()
                pairs: set[tuple[str, int]] = set()
                for row in rows:
                    uid = str(row["user_id"])
                    sid = int(row["subject_id"])
                    row_cid = int(row["id"])
                    ch_raw = str(row["chapter"] or "")
                    db_chunk_rows[row_cid] = (uid, sid, ch_raw)
                    pairs.add((uid, sid))

                chapters_cache: dict[str, dict[int, list[dict[str, Any]]]] = {}
                for uid, sid in pairs:
                    if uid not in chapters_cache:
                        chapters_cache[uid] = progress_page.chapters_by_subject(conn, uid)
                    subj_chapters = chapters_cache[uid].get(sid, [])
                    stage_maps[(uid, sid)] = question_mix.chapter_stages_from_summary(
                        subj_chapters, known_chapter_pct=known_chapter_pct
                    )
        except (sqlite3.Error, OSError):
            db_chunk_rows.clear()
            stage_maps.clear()

    chunk_chapters: list[str] = []
    chunk_stages: dict[int, str] = {}
    chapter_stages: dict[str, str] = {}

    for chunk in chunks:
        cid = chunk.get("id")
        if isinstance(cid, int) and not isinstance(cid, bool):
            int_cid = int(cid)
            if int_cid in db_chunk_rows:
                uid, sid, db_ch = db_chunk_rows[int_cid]
                ch_name = resolve_chapter(db_ch)
                stage = stage_maps.get((uid, sid), {}).get(ch_name, "new")
            else:
                raw_ch = chunk.get("chapter")
                ch_name = resolve_chapter(raw_ch if isinstance(raw_ch, str) else None)
                stage = "new"
            chunk_stages[int_cid] = stage
        else:
            raw_ch = chunk.get("chapter")
            ch_name = resolve_chapter(raw_ch if isinstance(raw_ch, str) else None)
            stage = "new"

        chunk_chapters.append(ch_name)
        chapter_stages.setdefault(ch_name, stage)

    return chunk_chapters, chunk_stages, chapter_stages


def _format_plan_block(
    chunks: Sequence[dict[str, Any]],
    stage_plan: dict[str, dict[str, int]],
    chunk_stages: dict[int, str],
) -> str:
    if not stage_plan:
        return ""

    lines = ["CÂU CẦN TẠO:"]
    for stage in question_mix.STAGES:
        counts = stage_plan.get(stage)
        if not counts:
            continue
        stage_cids = [
            str(int(c["id"]))
            for c in chunks
            if isinstance(c.get("id"), int)
            and not isinstance(c.get("id"), bool)
            and chunk_stages.get(int(c["id"]), "new") == stage
        ]
        cids_str = ", ".join(stage_cids)
        lines.append(
            f"- CHUNK_ID {cids_str} ({_STAGE_LABELS[stage]}): "
            f"{counts['remember']} câu nhớ, {counts['understand']} câu hiểu, {counts['apply']} câu vận dụng"
        )
    return "\n".join(lines)


def _prepare_generation_plan(
    subject_name: str,
    chunks: list[dict[str, Any]],
    count: int,
    existing_questions: list[str] | None = None,
) -> tuple[str, dict[str, dict[str, int]], dict[int, str]]:
    cfg = learning_config.load_learning_config()
    known_pct = int(cfg["known_chapter_pct"])
    mixes = question_mix.mixes_from_config(cfg)
    chunk_chapters, chunk_stages, chapter_stages = _resolve_chunk_stages(chunks, known_pct)
    stage_plan = question_mix.plan(count, chunk_chapters, chapter_stages, mixes=mixes)
    plan_block = _format_plan_block(chunks, stage_plan, chunk_stages)
    user_prompt = _build_generation_prompt(
        subject_name,
        chunks,
        count,
        existing_questions=existing_questions,
        plan_block=plan_block,
    )
    return user_prompt, stage_plan, chunk_stages


def _build_generation_prompt(
    subject_name: str,
    chunks: list[dict[str, Any]],
    count: int,
    existing_questions: list[str] | None = None,
    plan_block: str = "",
) -> str:
    chunks_text = "\n\n".join(
        f"--- CHUNK_ID: {c['id']} | Mục: {c.get('heading', 'Chung')} ---\n{c['content']}"
        for c in chunks
    )
    avoid_block = ""
    if existing_questions:
        sample_existing = existing_questions[-12:]
        avoid_block = "\nTránh lặp lại các câu hỏi đã có sau:\n- " + "\n- ".join(sample_existing)

    sections = [
        f"Môn học: {subject_name}",
        f"Số lượng câu cần tạo: {count}",
    ]
    if plan_block:
        sections.append(plan_block)
    if avoid_block:
        sections.append(avoid_block.lstrip("\n"))
    sections.append(f"\nTÀI LIỆU NGUỒN:\n{chunks_text}")
    return "\n".join(sections)


def estimate_generation_prompt_chars(
    subject_name: str,
    chunks: list[dict[str, Any]],
    count: int,
    existing_questions: list[str] | None = None,
) -> int:
    """Return total prompt character length sent to AI for the given generation parameters."""
    max_chunks = max(1, int(getattr(app_config, "AI_MAX_CHUNKS", 8)))
    sliced = list(chunks)[:max_chunks]
    user_prompt, _, _ = _prepare_generation_plan(subject_name, sliced, count, existing_questions)
    return len(SYSTEM_PROMPT) + len(user_prompt)


async def _call_gemini(user_prompt: str, model: str, api_key: str) -> str:
    if not api_key:
        raise AIServiceError("AUTH", "Chưa cấu hình Gemini API Key.", not_sent=True)
    opts = _get_call_options()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    gen_config: dict[str, Any] = {
        "temperature": opts.temperature,
        "responseMimeType": "application/json",
        "maxOutputTokens": _get_max_output_tokens(opts.task_type),
    }
    _apply_gemini_thinking(gen_config, model)
    payload = {
        "contents": [{"parts": [{"text": f"{opts.system_prompt}\n\n{user_prompt}"}]}],
        "generationConfig": gen_config,
    }
    try:
        async with httpx.AsyncClient(timeout=_get_call_timeout("gemini", opts.task_type)) as client:
            resp = await client.post(url, headers=headers, json=payload)
            data = _parse_json_dict(resp)
            _report_provider_usage("gemini", data)
            err = _map_http_status_error("Gemini", resp.status_code, (400, 401, 403))
            if err:
                raise AIServiceError(err[0], err[1], sent=True)
            candidates = data.get("candidates", []) if data is not None else []
            if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
                raise AIServiceError("BAD_OUTPUT", "Gemini không trả về nội dung hợp lệ.", sent=True)
            cand0 = candidates[0]
            is_truncated = cand0.get("finishReason") == "MAX_TOKENS"
            _LAST_CALL_TRUNCATED.set(is_truncated)
            content = cand0.get("content")
            parts = content.get("parts") if isinstance(content, dict) else None
            # The answer may come in several parts; a thought is not part of it.
            texts = [
                part["text"]
                for part in (parts if isinstance(parts, list) else [])
                if isinstance(part, dict) and isinstance(part.get("text"), str) and part.get("thought") is not True
            ]
            if not texts:
                if is_truncated:
                    return ""
                raise AIServiceError("BAD_OUTPUT", "Gemini không trả về nội dung hợp lệ.", sent=True)
            return "".join(texts)
    except AIServiceError:
        raise
    except ai_guard.UNSENT_HTTPX_EXCEPTIONS as exc:
        raise AIServiceError(
            "NETWORK",
            "Không thể kết nối đến máy chủ Google Gemini.",
            not_sent=True,
            open_breaker=True,
        ) from exc
    except httpx.HTTPError as exc:
        raise AIServiceError(
            "NETWORK",
            "Kết nối tới Google Gemini bị gián đoạn giữa chừng.",
            sent=True,
        ) from exc
    except Exception as exc:
        raise AIServiceError("BAD_OUTPUT", "Lỗi không xác định khi gọi Gemini.") from exc


async def _call_openai_compat(user_prompt: str, model: str, base_url: str, api_key: str) -> str:
    if not api_key:
        raise AIServiceError("AUTH", "Chưa cấu hình API Key cho OpenAI/OpenRouter.", not_sent=True)
    opts = _get_call_options()
    effective_base = (base_url or "https://api.openai.com/v1").rstrip("/")
    url = f"{effective_base}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload: dict[str, Any] = {
        "model": model,
        "temperature": opts.temperature,
        "messages": [
            {"role": "system", "content": opts.system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    _apply_openai_thinking_and_limit(
        payload,
        model=model,
        base_url=effective_base,
        max_tokens=_get_max_output_tokens(opts.task_type),
        include_thinking=True,
    )
    try:
        async with httpx.AsyncClient(timeout=_get_call_timeout("openai", opts.task_type)) as client:
            resp = await client.post(url, headers=headers, json=payload)
            data = _parse_json_dict(resp)
            _report_provider_usage("openai", data)
            err = _map_http_status_error("OpenAI/OpenRouter", resp.status_code, (401, 403))
            if err:
                raise AIServiceError(err[0], err[1], sent=True)
            choices = data.get("choices") if data is not None else None
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                raise AIServiceError("BAD_OUTPUT", "OpenAI/OpenRouter không trả về nội dung hợp lệ.", sent=True)
            choice0 = choices[0]
            is_truncated = choice0.get("finish_reason") == "length"
            _LAST_CALL_TRUNCATED.set(is_truncated)
            msg = choice0.get("message")
            text = msg.get("content") if isinstance(msg, dict) else None
            if not isinstance(text, str):
                if is_truncated:
                    return ""
                raise AIServiceError("BAD_OUTPUT", "OpenAI/OpenRouter không trả về nội dung hợp lệ.", sent=True)
            return text
    except AIServiceError:
        raise
    except ai_guard.UNSENT_HTTPX_EXCEPTIONS as exc:
        raise AIServiceError(
            "NETWORK",
            "Không thể kết nối đến máy chủ OpenAI/OpenRouter.",
            not_sent=True,
            open_breaker=True,
        ) from exc
    except httpx.HTTPError as exc:
        raise AIServiceError(
            "NETWORK",
            "Kết nối tới OpenAI/OpenRouter bị gián đoạn giữa chừng.",
            sent=True,
        ) from exc
    except Exception as exc:
        raise AIServiceError("BAD_OUTPUT", "Lỗi không xác định khi gọi OpenAI/OpenRouter.") from exc


async def _call_ollama(user_prompt: str, model: str, base_url: str) -> str:
    opts = _get_call_options()
    effective_base = (base_url or "http://localhost:11434").rstrip("/")
    url = f"{effective_base}/api/chat"
    payload: dict[str, Any] = {
        "model": model,
        "stream": False,
        "format": "json",
        "options": {
            "num_predict": _get_max_output_tokens(opts.task_type),
            "temperature": opts.temperature,
        },
        "messages": [
            {"role": "system", "content": opts.system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    sent_think = not ai_guard.is_ollama_think_disabled(effective_base)
    if sent_think:
        payload["think"] = False

    try:
        async with httpx.AsyncClient(timeout=_get_call_timeout("ollama", opts.task_type)) as client:
            resp = await client.post(url, json=payload)
            if sent_think and resp.status_code == 400 and "think" in resp.text.lower():
                ai_guard.mark_ollama_think_disabled(effective_base)
                payload.pop("think", None)
                resp = await client.post(url, json=payload)

            data = _parse_json_dict(resp)
            _report_provider_usage("ollama", data)
            err = _map_http_status_error("Ollama", resp.status_code, (), check_quota=False)
            if err:
                raise AIServiceError(err[0], err[1], sent=True)
            is_truncated = bool(data is not None and data.get("done_reason") == "length")
            _LAST_CALL_TRUNCATED.set(is_truncated)
            msg = data.get("message") if data is not None else None
            text = msg.get("content") if isinstance(msg, dict) else None
            if not isinstance(text, str):
                if is_truncated:
                    return ""
                raise AIServiceError("BAD_OUTPUT", "Ollama không trả về nội dung hợp lệ.", sent=True)
            return text
    except AIServiceError:
        raise
    except ai_guard.UNSENT_HTTPX_EXCEPTIONS as exc:
        raise AIServiceError(
            "NETWORK",
            "Không thể kết nối đến Ollama local (hãy chắc chắn Ollama đang chạy).",
            not_sent=True,
            open_breaker=True,
        ) from exc
    except httpx.HTTPError as exc:
        raise AIServiceError(
            "NETWORK",
            "Kết nối tới Ollama local bị gián đoạn giữa chừng.",
            sent=True,
        ) from exc
    except Exception as exc:
        raise AIServiceError("BAD_OUTPUT", "Lỗi không xác định khi gọi Ollama.") from exc


async def _invoke_guarded_ai_call(
    *,
    provider: str,
    model: str,
    base_url: str,
    api_key: str,
    user_prompt: str,
    prompt_chars: int,
    chunk_ids: list[int],
    today: str | date | None,
    lock_timeout: float | None,
    system_prompt: str = GENERATE_PROMPT,
    temperature: float = 0.4,
    task_type: str = "generate_questions",
) -> tuple[str, bool]:
    async def _do_call() -> str:
        if provider == "gemini":
            return await _call_gemini(user_prompt, model=model, api_key=api_key)
        if provider == "openai":
            return await _call_openai_compat(user_prompt, model=model, base_url=base_url, api_key=api_key)
        return await _call_ollama(user_prompt, model=model, base_url=base_url)

    trunc_tok = _LAST_CALL_TRUNCATED.set(False)
    opts_tok = _CURRENT_CALL_OPTIONS.set(
        _AICallOptions(
            system_prompt=system_prompt,
            temperature=temperature,
            task_type=task_type,
        )
    )
    try:
        raw = await ai_guard.run_ai_call(
            provider=provider,
            model=model,
            base_url=base_url or None,
            task_type=task_type,
            prompt_chars=prompt_chars,
            chunk_ids=chunk_ids,
            today=today,
            lock_timeout=lock_timeout,
            bypass_breaker=False,
            record_usage=True,
            call_fn=_do_call,
        )
        return raw, _LAST_CALL_TRUNCATED.get()
    finally:
        _CURRENT_CALL_OPTIONS.reset(opts_tok)
        _LAST_CALL_TRUNCATED.reset(trunc_tok)


def _handle_guard_exception(exc: Exception) -> dict[str, str]:
    if isinstance(exc, ai_guard.TokenBudgetError):
        ai_guard.set_last_call_meta(ai_guard.CallOutcomeMeta(after_send=False))
        return {"code": exc.code, "detail": exc.detail}
    if isinstance(exc, ai_guard.AIBusyError):
        ai_guard.set_last_call_meta(ai_guard.CallOutcomeMeta(after_send=False))
        return {"code": exc.code, "detail": exc.detail}
    if isinstance(exc, ai_guard.CircuitOpenError):
        ai_guard.set_last_call_meta(
            ai_guard.CallOutcomeMeta(
                after_send=False,
                postponed_host=exc.host_key,
                postponed_seconds=exc.remaining_seconds,
            )
        )
        return {"code": exc.code, "detail": exc.detail}
    if isinstance(exc, AIServiceError):
        return {"code": exc.code, "detail": exc.detail}
    ai_guard.set_last_call_meta(ai_guard.CallOutcomeMeta(after_send=False))
    return {"code": "BAD_OUTPUT", "detail": "Lỗi không xác định khi sinh câu hỏi từ AI."}


def _build_crosscheck_prompt(app_items: Sequence[dict[str, Any]]) -> str:
    payload = [
        {
            "id": idx,
            "question": item["question"],
            "options": {str(opt_i): opt for opt_i, opt in enumerate(item["options"])},
        }
        for idx, item in enumerate(app_items, start=1)
    ]
    return json.dumps(payload, ensure_ascii=False)


def _is_crosscheck_answer(entry: Any) -> bool:
    if not isinstance(entry, dict) or not {"id", "answer"} <= entry.keys() <= {"id", "steps", "answer"}:
        return False
    return type(entry["id"]) is int and type(entry["answer"]) is int and -1 <= entry["answer"] <= 3


def _parse_crosscheck_answers(raw_text: str) -> dict[int, int | None]:
    # Nothing but the answers: a refusal that quotes an example must not pass for a solution.
    text = re.sub(r"^```(?:json)?\s*(.*?)\s*```$", r"\1", raw_text.strip(), flags=re.IGNORECASE | re.DOTALL)
    parsed = json.loads(text)
    if isinstance(parsed, dict) and len(parsed) == 1:  # A JSON mode that only writes objects wraps the list.
        parsed = next((parsed[key] for key in ("answers", "results", "questions", "items", "data") if key in parsed), None)
    if not isinstance(parsed, list):
        raise TypeError("Phản hồi kiểm chéo không phải dạng list.")
    if not all(_is_crosscheck_answer(entry) for entry in parsed):
        raise ValueError("Phản hồi kiểm chéo có phần tử không phải đáp án.")
    answers: dict[int, int | None] = {}
    for entry in parsed:
        # Two different answers to one question are no answer.
        answers[entry["id"]] = entry["answer"] if answers.get(entry["id"], entry["answer"]) == entry["answer"] else None
    return answers


async def _crosscheck_and_finalize(
    *,
    items: list[dict[str, Any]],
    limit: int,
    chunks: list[dict[str, Any]],
    count: int,
    existing_questions: list[str] | None,
    provider: str,
    model: str,
    base_url: str,
    api_key: str,
    today: str | date | None,
    lock_timeout: float | None,
) -> tuple[list[dict[str, Any]], str, dict[str, str] | None]:
    non_app_entries: list[tuple[int, dict[str, Any]]] = []
    app_entries: list[tuple[int, dict[str, Any]]] = []

    for idx, item in enumerate(items):
        if question_mix.level_of(item.get("bloom")) == "apply":
            app_entries.append((idx, item))
        else:
            non_app_entries.append((idx, item))

    if not app_entries:
        return items[:limit], f"{provider}:{model}", None

    check_prompt = _build_crosscheck_prompt([item for _, item in app_entries])
    # The limit per document (C17) counts the check for the document of its questions, not of the whole batch.
    check_chunk_ids = sorted({int(item["chunk_id"]) for _, item in app_entries})
    check_chars = len(CHECK_PROMPT) + len(check_prompt)

    def _fallback_with_non_app_or_error(
        err: dict[str, str]
    ) -> tuple[list[dict[str, Any]], str, dict[str, str] | None]:
        if non_app_entries:
            ai_guard.set_last_call_meta(ai_guard.CallOutcomeMeta(after_send=False))
            return [it for _, it in non_app_entries][:limit], f"{provider}:{model}", None
        # The questions were sent for and paid, even if the check itself never left (C17): this run counts as an attempt.
        ai_guard.set_last_call_meta(ai_guard.CallOutcomeMeta(after_send=True))
        fallback_items = _generate_offline_fallback(chunks, count, existing_questions=existing_questions)
        return fallback_items, "offline-fallback", err

    try:
        raw_check, check_truncated = await _invoke_guarded_ai_call(
            provider=provider,
            model=model,
            base_url=base_url,
            api_key=api_key,
            user_prompt=check_prompt,
            prompt_chars=check_chars,
            chunk_ids=check_chunk_ids,
            today=today,
            lock_timeout=lock_timeout,
            system_prompt=CHECK_PROMPT,
            temperature=0.0,
            task_type="check_questions",
        )
    except (
        ai_guard.TokenBudgetError,
        ai_guard.AIBusyError,
        ai_guard.CircuitOpenError,
        AIServiceError,
        httpx.HTTPError,
        RuntimeError,
        ValueError,
        TypeError,
        KeyError,
        OSError,
    ) as exc:
        check_error = _handle_guard_exception(exc)
        return _fallback_with_non_app_or_error(check_error)

    if check_truncated:
        return _fallback_with_non_app_or_error(
            {
                "code": "TRUNCATED",
                "detail": "Phản hồi kiểm chéo AI bị cắt ngắn do vượt giới hạn độ dài.",
            }
        )

    try:
        answers = _parse_crosscheck_answers(raw_check)
    except (ValueError, TypeError, json.JSONDecodeError):
        return _fallback_with_non_app_or_error(
            {"code": "BAD_OUTPUT", "detail": "AI kiểm chéo trả về định dạng không hợp lệ."}
        )

    kept_entries: list[tuple[int, dict[str, Any]]] = list(non_app_entries)
    for check_id, (orig_idx, app_item) in enumerate(app_entries, start=1):
        ans = answers.get(check_id)
        if ans is not None and ans >= 0 and ans == app_item["correct_index"]:
            kept_entries.append((orig_idx, app_item))

    if not kept_entries:
        ai_guard.set_last_call_meta(ai_guard.CallOutcomeMeta(after_send=True))
        fallback_items = _generate_offline_fallback(chunks, count, existing_questions=existing_questions)
        return (
            fallback_items,
            "offline-fallback",
            {"code": "BAD_OUTPUT", "detail": "Không câu hỏi vận dụng nào vượt qua bước kiểm chéo của AI."},
        )

    kept_entries.sort(key=lambda pair: pair[0])
    return [it for _, it in kept_entries][:limit], f"{provider}:{model}", None


async def generate_questions_from_chunks(
    subject_name: str,
    chunks: list[dict[str, Any]],
    count: int,
    existing_questions: list[str] | None = None,
    ai_config: dict[str, Any] | None = None,
    today: str | date | None = None,
) -> tuple[list[dict[str, Any]], str, dict[str, str] | None]:
    """Generate questions from chunks via ai_guard, returning (items, gen_source, ai_error)."""
    ai_guard.reset_last_call_meta()
    if not chunks or count <= 0:
        return [], "none", None

    max_chunks = max(1, int(getattr(app_config, "AI_MAX_CHUNKS", 8)))
    chunks = list(chunks)[:max_chunks]

    chunk_ids = [
        int(c["id"])
        for c in chunks
        if isinstance(c, dict) and isinstance(c.get("id"), int) and not isinstance(c.get("id"), bool)
    ]

    if not ai_config:
        from .ai_config import get_active_ai_config

        with db_session() as conn:
            ai_config = get_active_ai_config(conn)

    provider = str(ai_config.get("provider") or "gemini").lower()
    model = str(ai_config.get("model") or "default")
    api_key = str(ai_config.get("api_key") or "")
    base_url = str(ai_config.get("base_url") or "")

    if provider == "offline" or provider not in ("gemini", "openai", "ollama"):
        return (
            _generate_offline_fallback(chunks, count, existing_questions=existing_questions),
            "offline-fallback",
            None,
        )

    is_job = ai_guard.get_current_job_id() is not None
    lock_timeout = None if is_job else ai_guard.INTERACTIVE_LOCK_TIMEOUT

    user_prompt, stage_plan, chunk_stages = _prepare_generation_plan(
        subject_name, chunks, count, existing_questions
    )
    prompt_chars = len(SYSTEM_PROMPT) + len(user_prompt)

    try:
        raw, is_truncated = await _invoke_guarded_ai_call(
            provider=provider,
            model=model,
            base_url=base_url,
            api_key=api_key,
            user_prompt=user_prompt,
            prompt_chars=prompt_chars,
            chunk_ids=chunk_ids,
            today=today,
            lock_timeout=lock_timeout,
            system_prompt=SYSTEM_PROMPT,
            temperature=0.4,
            task_type="generate_questions",
        )
    except (
        ai_guard.TokenBudgetError,
        ai_guard.AIBusyError,
        ai_guard.CircuitOpenError,
        AIServiceError,
        httpx.HTTPError,
        RuntimeError,
        ValueError,
        TypeError,
        KeyError,
        OSError,
    ) as exc:
        ai_error = _handle_guard_exception(exc)
        fallback_items = _generate_offline_fallback(chunks, count, existing_questions=existing_questions)
        return fallback_items, "offline-fallback", ai_error

    try:
        items = validate_ai_questions(
            _extract_json_array(raw),
            chunks,
            existing_stems=existing_questions,
            stage_level_caps=stage_plan,
            chunk_stages=chunk_stages,
        )
        if items:
            return await _crosscheck_and_finalize(
                items=items,
                limit=count,
                chunks=chunks,
                count=count,
                existing_questions=existing_questions,
                provider=provider,
                model=model,
                base_url=base_url,
                api_key=api_key,
                today=today,
                lock_timeout=lock_timeout,
            )
    except (ValueError, TypeError, json.JSONDecodeError):
        items = []

    if is_truncated:
        reduced_count = max(1, count // 3)
        regen_prompt, regen_plan, regen_chunk_stages = _prepare_generation_plan(
            subject_name, chunks, reduced_count, existing_questions
        )
        regen_chars = len(SYSTEM_PROMPT) + len(regen_prompt)
        try:
            raw_regen, regen_truncated = await _invoke_guarded_ai_call(
                provider=provider,
                model=model,
                base_url=base_url,
                api_key=api_key,
                user_prompt=regen_prompt,
                prompt_chars=regen_chars,
                chunk_ids=chunk_ids,
                today=today,
                lock_timeout=lock_timeout,
                system_prompt=SYSTEM_PROMPT,
                temperature=0.4,
                task_type="generate_questions",
            )
        except (
            ai_guard.TokenBudgetError,
            ai_guard.AIBusyError,
            ai_guard.CircuitOpenError,
            AIServiceError,
            httpx.HTTPError,
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            OSError,
        ) as exc:
            ai_error = _handle_guard_exception(exc)
            fallback_items = _generate_offline_fallback(chunks, count, existing_questions=existing_questions)
            return fallback_items, "offline-fallback", ai_error

        if regen_truncated:
            ai_guard.set_last_call_meta(ai_guard.CallOutcomeMeta(after_send=True))
            fallback_items = _generate_offline_fallback(chunks, count, existing_questions=existing_questions)
            return (
                fallback_items,
                "offline-fallback",
                {
                    "code": "TRUNCATED",
                    "detail": "Phản hồi AI bị cắt ngắn do vượt giới hạn độ dài ngay cả khi đã giảm số câu hỏi.",
                },
            )

        try:
            regen_items = validate_ai_questions(
                _extract_json_array(raw_regen),
                chunks,
                existing_stems=existing_questions,
                stage_level_caps=regen_plan,
                chunk_stages=regen_chunk_stages,
            )
            if regen_items:
                return await _crosscheck_and_finalize(
                    items=regen_items,
                    limit=reduced_count,
                    chunks=chunks,
                    count=count,
                    existing_questions=existing_questions,
                    provider=provider,
                    model=model,
                    base_url=base_url,
                    api_key=api_key,
                    today=today,
                    lock_timeout=lock_timeout,
                )
        except (ValueError, TypeError, json.JSONDecodeError):
            regen_items = []

    ai_guard.set_last_call_meta(ai_guard.CallOutcomeMeta(after_send=True))
    fallback_items = _generate_offline_fallback(chunks, count, existing_questions=existing_questions)
    return (
        fallback_items,
        "offline-fallback",
        {"code": "BAD_OUTPUT", "detail": "AI sinh phản hồi định dạng không hợp lệ."},
    )


def _on_test_connection_success(provider: str, base_url: str | None) -> None:
    host_key = ai_guard.resolve_host_key(provider, base_url)
    ai_guard.close_breaker(host_key)
    from .jobs import resume_breaker_postponed_jobs

    resume_breaker_postponed_jobs(host_key)


async def test_ai_connection(
    provider: str,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    today: str | date | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Test AI provider connectivity via ai_guard (offline skipped; bypasses breaker)."""
    provider = (provider or "offline").lower()
    start_time = time.time()

    if provider == "offline":
        return {"ok": True, "latency_ms": 1, "model": "offline"}

    if provider not in ("gemini", "openai", "ollama"):
        return {"ok": False, "code": "BAD_OUTPUT", "detail": f"Provider {provider} không được hỗ trợ."}

    if provider == "gemini":
        resolved_model = model or "gemini-3.5-flash-lite"
        resolved_base: str | None = None
    elif provider == "openai":
        resolved_model = model or "gpt-4o-mini"
        resolved_base = (base_url or "https://api.openai.com/v1").rstrip("/")
    else:
        resolved_model = model or "qwen2.5:7b"
        resolved_base = (base_url or "http://localhost:11434").rstrip("/")

    async def _probe() -> dict[str, Any]:
        max_out = _get_max_output_tokens("test_connection")

        if provider == "gemini":
            if not api_key:
                raise AIServiceError("AUTH", "Chưa có API key Gemini.", not_sent=True)
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{resolved_model}:generateContent"
            headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
            payload: dict[str, Any] = {
                "contents": [{"parts": [{"text": "ping"}]}],
                "generationConfig": {"maxOutputTokens": max_out},
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                latency_ms = int((time.time() - start_time) * 1000)
                data = _parse_json_dict(resp)
                _report_provider_usage("gemini", data)
                err = _map_http_status_error("Gemini", resp.status_code, (400, 401, 403))
                if err:
                    raise AIServiceError(err[0], err[1], sent=True)
                return {"ok": True, "latency_ms": latency_ms, "model": resolved_model}

        if provider == "openai":
            if not api_key:
                raise AIServiceError("AUTH", "Chưa có API key OpenAI/OpenRouter.", not_sent=True)
            url = f"{resolved_base}/chat/completions"
            headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
            payload = {
                "model": resolved_model,
                "messages": [{"role": "user", "content": "ping"}],
            }
            _apply_openai_thinking_and_limit(
                payload,
                model=resolved_model,
                base_url=resolved_base,
                max_tokens=max_out,
                include_thinking=False,
            )
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                latency_ms = int((time.time() - start_time) * 1000)
                data = _parse_json_dict(resp)
                _report_provider_usage("openai", data)
                err = _map_http_status_error("OpenAI/OpenRouter", resp.status_code, (401, 403))
                if err:
                    raise AIServiceError(err[0], err[1], sent=True)
                return {"ok": True, "latency_ms": latency_ms, "model": resolved_model}

        url = f"{resolved_base}/api/tags"
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url)
            latency_ms = int((time.time() - start_time) * 1000)
            if resp.status_code == 200:
                return {"ok": True, "latency_ms": latency_ms, "model": resolved_model}
            return {
                "ok": False,
                "code": "NETWORK",
                "detail": f"Ollama trả về mã lỗi (HTTP {resp.status_code}).",
            }

    try:
        result = await ai_guard.run_ai_call(
            provider=provider,
            model=resolved_model,
            base_url=resolved_base,
            task_type="test_connection",
            prompt_chars=4,
            chunk_ids=None,
            today=today,
            user_id=user_id,
            lock_timeout=ai_guard.INTERACTIVE_LOCK_TIMEOUT,
            bypass_breaker=True,
            record_usage=(provider != "ollama"),
            call_fn=_probe,
        )
    except ai_guard.AIBusyError as exc:
        return {"ok": False, "code": exc.code, "detail": exc.detail}
    except ai_guard.TokenBudgetError as exc:
        return {"ok": False, "code": exc.code, "detail": exc.detail}
    except AIServiceError as exc:
        return {"ok": False, "code": exc.code, "detail": exc.detail}
    except ai_guard.UNSENT_HTTPX_EXCEPTIONS:
        label = "Gemini" if provider == "gemini" else ("OpenAI/OpenRouter" if provider == "openai" else "Ollama local (11434)")
        return {"ok": False, "code": "NETWORK", "detail": f"Không thể kết nối đến máy chủ {label}."}
    except httpx.HTTPError:
        label = "Gemini" if provider == "gemini" else ("OpenAI/OpenRouter" if provider == "openai" else "Ollama local (11434)")
        return {"ok": False, "code": "NETWORK", "detail": f"Kết nối tới {label} bị gián đoạn."}
    except (ValueError, TypeError, KeyError, RuntimeError, OSError):
        label = "Gemini" if provider == "gemini" else ("OpenAI/OpenRouter" if provider == "openai" else "Ollama")
        return {"ok": False, "code": "BAD_OUTPUT", "detail": f"Lỗi không xác định khi kiểm tra kết nối {label}."}

    if result.get("ok") is True:
        _on_test_connection_success(provider, resolved_base)
    return result
