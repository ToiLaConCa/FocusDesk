"""Module quản lý hàng đợi và worker nền xử lý Jobs theo CONTRACT C10:
- Bảng jobs quản lý hàng đợi upload và sinh AI
- Trạng thái: received -> parsing -> generating -> ready | failed
- Worker chạy trong tiến trình FastAPI (lifespan)
- Tối đa 1 job sinh AI tại một thời điểm (asyncio.Lock)
- Idempotency theo upload_id / sha256 trong cùng môn học (kể cả sau khi job cũ đã bị cleanup)
- Tự động khôi phục job dở dang sau khi khởi động lại server
- Cơ chế retry tự động theo lịch (QUOTA/NETWORK: 1m -> 5m -> 15m, tối đa 3 lần; BAD_OUTPUT <= 2 lần)
- Tôn trọng next_run_at: job chưa đến hạn sẽ không bị chạy trước
- Giới hạn daily_gen_limit được thực thi chặt chẽ trong worker; quota chỉ trừ khi sinh thành công
- Nhận và xử lý prefetch days_ahead 1..7 theo hạn mức ngày
- Tích hợp run_cleanup() chạy định kỳ mỗi 24 giờ
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta
import hashlib
import json
import logging
import math
from pathlib import Path
import re
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple
import uuid

from . import clock, config, learning_config
if config.AI_ENABLED:
    from . import ai_config, ai_guard
    from .ai_service import generate_questions_from_chunks
if TYPE_CHECKING:
    from . import ai_guard
from .cleanup import run_cleanup
from .config import (
    DAILY_GEN_LIMIT,
    MAX_QUESTIONS_PER_USER,
    UPLOAD_DIR,
)
from .database import db_session, question_origin
from .logic.qgen import generate_offline_questions
from .logic import rule_questions
from .logic.doc_parts import Part
from .logic.question_kinds import BY_RULES
from .logic.rule_questions import DocumentText
from .logic.qvalidate import dedupe_questions
from .parser import ParserError, TextChunk, chunk_text, parse_document

logger = logging.getLogger(__name__)

# Lịch thử lại cho lỗi tạm thời (QUOTA/NETWORK) theo CONTRACT C10: 1m -> 5m -> 15m
DEFAULT_RETRY_DELAYS = [60, 300, 900]
_current_retry_delays = list(DEFAULT_RETRY_DELAYS)

CLEANUP_INTERVAL_SECONDS = 86400  # 24 giờ


def set_retry_delays_for_test(delays: List[int]) -> None:
    """Cho phép ghi đè khoảng thời gian retry trong test để kiểm thử nhanh."""
    global _current_retry_delays
    _current_retry_delays = list(delays)


def reset_retry_delays() -> None:
    """Khôi phục khoảng thời gian retry mặc định."""
    global _current_retry_delays
    _current_retry_delays = list(DEFAULT_RETRY_DELAYS)


def _select_spread_chunks(chunks: List[Dict[str, Any]], max_chunks: int) -> List[Dict[str, Any]]:
    """Chọn tối đa max_chunks đoạn trải đều từ đầu đến cuối tài liệu."""
    if max_chunks <= 0:
        return []
    total = len(chunks)
    if total <= max_chunks:
        return chunks
    if max_chunks == 1:
        return [chunks[0]]
    indices = [round(i * (total - 1) / (max_chunks - 1)) for i in range(max_chunks)]
    return [chunks[idx] for idx in indices]


def recover_unfinished_jobs() -> int:
    """Khôi phục các job đang dở dang (parsing / generating) sau khi server khởi động lại.
    Đưa trạng thái về 'received' để worker tiếp tục xử lý, tránh mất việc.
    """
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            UPDATE jobs
            SET status = 'received', next_run_at = NULL, updated_at = datetime('now')
            WHERE status IN ('parsing', 'generating')
            """
        )
        recovered_count = cur.rowcount
        if not config.AI_ENABLED:
            cur_postponed = conn.execute(
                """
                UPDATE jobs
                SET next_run_at = NULL, updated_at = datetime('now')
                WHERE status = 'received' AND next_run_at IS NOT NULL
                """
            )
            recovered_count += cur_postponed.rowcount
        if recovered_count > 0:
            logger.info("Đã khôi phục %d job dở dang sau khi restart server.", recovered_count)
        return recovered_count


def get_job_by_id(job_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    """Lấy thông tin job của người dùng hiện tại theo CONTRACT C10."""
    with db_session() as conn:
        if job_id.startswith("doc-job-"):
            try:
                doc_id = int(job_id.replace("doc-job-", ""))
                doc = conn.execute(
                    "SELECT * FROM documents WHERE id = ? AND user_id = ?",
                    (doc_id, user_id),
                ).fetchone()
                if doc:
                    return {
                        "id": job_id,
                        "type": "upload",
                        "status": "ready",
                        "progress": 1.0,
                        "error": None,
                        "result": {
                            "document_id": doc["id"],
                            "filename": doc["filename"],
                            "char_count": doc["char_count"],
                            "chunk_count": doc["chunk_count"],
                            "questions_count": 0,
                            "warnings": [],
                            "deduped_from_document": True,
                        },
                    }
            except Exception:
                pass

        row = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND user_id = ?",
            (job_id, user_id),
        ).fetchone()
        if not row:
            return None
        return _format_job_dict(dict(row))


def get_jobs(user_id: str, ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Lấy danh sách jobs của người dùng, lọc theo danh sách ID nếu có."""
    with db_session() as conn:
        doc_jobs = []
        if ids:
            doc_ids = []
            job_ids = []
            for item in ids:
                if item.startswith("doc-job-"):
                    sub = item.replace("doc-job-", "")
                    if sub.isdigit():
                        doc_ids.append(int(sub))
                else:
                    job_ids.append(item)

            if doc_ids:
                doc_placeholders = ",".join("?" for _ in doc_ids)
                doc_rows = conn.execute(
                    f"SELECT * FROM documents WHERE user_id = ? AND id IN ({doc_placeholders})",
                    [user_id, *doc_ids],
                ).fetchall()
                for d in doc_rows:
                    doc_jobs.append({
                        "id": f"doc-job-{d['id']}",
                        "type": "upload",
                        "status": "ready",
                        "progress": 1.0,
                        "error": None,
                        "result": {
                            "document_id": d["id"],
                            "filename": d["filename"],
                            "char_count": d["char_count"],
                            "chunk_count": d["chunk_count"],
                            "questions_count": 0,
                            "warnings": [],
                            "deduped_from_document": True,
                        },
                    })

            if job_ids:
                placeholders = ",".join("?" for _ in job_ids)
                rows = conn.execute(
                    f"""
                    SELECT * FROM jobs
                    WHERE user_id = ? AND id IN ({placeholders})
                    ORDER BY created_at DESC
                    """,
                    [user_id, *job_ids],
                ).fetchall()
            else:
                rows = []
        else:
            rows = conn.execute(
                """
                SELECT * FROM jobs
                WHERE user_id = ?
                ORDER BY created_at DESC
                """,
                (user_id,),
            ).fetchall()

        formatted = [_format_job_dict(dict(r)) for r in rows]
        return formatted + doc_jobs


def _format_job_dict(job_raw: Dict[str, Any]) -> Dict[str, Any]:
    """Định dạng bản ghi job theo chuẩn CONTRACT C10."""
    res: Dict[str, Any] = {
        "id": job_raw["id"],
        "type": job_raw["type"],
        "status": job_raw["status"],
        "progress": float(job_raw["progress"] or 0.0),
    }

    if job_raw["error_code"]:
        res["error"] = {
            "code": job_raw["error_code"],
            "detail": job_raw["error_detail"] or "",
        }
    else:
        res["error"] = None

    if job_raw["result_json"]:
        try:
            res["result"] = json.loads(job_raw["result_json"])
        except Exception:
            res["result"] = {"raw": job_raw["result_json"]}
    else:
        res["result"] = None

    return res


def _same_upload(conn: Any, user_id: str, subject_id: int, upload_id: str | None, sha256_hash: str | None) -> dict[str, Any] | None:
    """The job this upload repeats (CONTRACT C10): the same request, or the same content still being read or still there.

    A failed job and a document deleted since are not repeated: the file is read again.
    """
    row = conn.execute(
        """
        SELECT * FROM jobs
        WHERE user_id = ? AND subject_id = ?
          AND (upload_id = ?
               OR (sha256 = ? AND status != 'failed'
                   AND (status != 'ready' OR EXISTS (
                       SELECT 1 FROM documents d WHERE d.user_id = jobs.user_id AND d.stored_path = jobs.stored_path))))
        ORDER BY upload_id IS ? DESC, created_at DESC LIMIT 1
        """,
        (user_id, subject_id, upload_id or None, sha256_hash or None, upload_id or None),
    ).fetchone()
    return dict(row) if row else None


def _restart_failed_job(user_id: str, subject_id: int, sha256_hash: str | None) -> str | None:
    """A job that failed after its document was stored goes on with that document: a new job would store it twice."""
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT jobs.id FROM jobs JOIN documents d ON d.user_id = jobs.user_id AND d.stored_path = jobs.stored_path
            WHERE jobs.user_id = ? AND jobs.subject_id = ? AND jobs.sha256 = ? AND jobs.status = 'failed'
            ORDER BY jobs.created_at DESC LIMIT 1
            """,
            (user_id, subject_id, sha256_hash),
        ).fetchone()
    return row["id"] if row and retry_job_by_id(row["id"], user_id)[0] == "ok" else None


def find_existing_job_or_doc(
    user_id: str,
    subject_id: int,
    upload_id: Optional[str],
    sha256_hash: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Kiểm tra tính idempotent trong cùng môn: cùng upload_id hoặc sha256 (kể cả khi job cũ đã bị cleanup)."""
    with db_session() as conn:
        same = _same_upload(conn, user_id, subject_id, upload_id, sha256_hash)
    if same:
        return same
    restarted = _restart_failed_job(user_id, subject_id, sha256_hash)

    with db_session() as conn:
        if restarted:
            return dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (restarted,)).fetchone())

        # 2. Nếu job cũ đã bị cleanup sau 30 ngày, dedupe trực tiếp với bảng documents
        if sha256_hash:
            doc_row = conn.execute(
                """
                SELECT id, filename, char_count, chunk_count, stored_path
                FROM documents
                WHERE user_id = ? AND subject_id = ? AND sha256 = ?
                ORDER BY id DESC LIMIT 1
                """,
                (user_id, subject_id, sha256_hash),
            ).fetchone()
            if doc_row:
                return {
                    "id": f"doc-job-{doc_row['id']}",
                    "user_id": user_id,
                    "subject_id": subject_id,
                    "type": "upload",
                    "status": "ready",
                    "progress": 1.0,
                    "upload_id": upload_id,
                    "sha256": sha256_hash,
                    "filename": doc_row["filename"],
                    "stored_path": doc_row["stored_path"],
                    "attempts": 1,
                    "max_attempts": 3,
                    "next_run_at": None,
                    "error_code": None,
                    "error_detail": None,
                    "result_json": json.dumps({
                        "document_id": doc_row["id"],
                        "filename": doc_row["filename"],
                        "char_count": doc_row["char_count"],
                        "chunk_count": doc_row["chunk_count"],
                        "questions_count": 0,
                        "warnings": [],
                        "deduped_from_document": True,
                    }),
                }

    return None


def create_job_record(
    user_id: str,
    subject_id: int,
    job_type: str,
    filename: str,
    stored_path: str,
    upload_id: Optional[str] = None,
    sha256_hash: Optional[str] = None,
) -> Tuple[str, str, bool]:
    """Tạo hoặc lấy lại job idempotent. Trả về (job_id, status, is_new)."""
    with db_session(mode="immediate") as conn:
        same = _same_upload(conn, user_id, subject_id, upload_id, sha256_hash)
        if same:
            return same["id"], same["status"], False

        # Kiểm tra idempotent trong documents (trường hợp job cũ đã bị cleanup sau 30 ngày)
        if sha256_hash:
            doc_row = conn.execute(
                "SELECT id FROM documents WHERE user_id = ? AND subject_id = ? AND sha256 = ?",
                (user_id, subject_id, sha256_hash),
            ).fetchone()
            if doc_row:
                return f"doc-job-{doc_row['id']}", "ready", False

        job_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO jobs (
                id, user_id, subject_id, type, status, progress,
                upload_id, sha256, filename, stored_path, attempts,
                max_attempts, created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, 'received', 0.0,
                ?, ?, ?, ?, 0,
                3, datetime('now'), datetime('now')
            )
            """,
            (
                job_id,
                user_id,
                subject_id,
                job_type,
                upload_id,
                sha256_hash,
                filename,
                stored_path,
            ),
        )
        conn.execute(
            "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'job', ?, 'create')",
            (user_id, job_id),
        )
        return job_id, "received", True


def _parse_result_json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _save_job_failed_chunk_ids(job_id: str, chunk_ids: list[int]) -> dict[str, Any]:
    """Persist failed_chunk_ids into jobs.result_json before calling AI (C17)."""
    with db_session(mode="immediate") as conn:
        row = conn.execute("SELECT result_json FROM jobs WHERE id = ?", (job_id,)).fetchone()
        rj = _parse_result_json(row["result_json"] if row else None)
        rj["failed_chunk_ids"] = chunk_ids
        conn.execute(
            "UPDATE jobs SET result_json = ?, updated_at = datetime('now') WHERE id = ?",
            (json.dumps(rj, ensure_ascii=False), job_id),
        )
        return rj


async def _precheck_batch_breaker_and_tcp(
    user_id: str,
    ai_cfg: dict[str, Any] | None = None,
) -> tuple[bool, str | None, float | None, str | None]:
    """Check host breaker and perform one async TCP check per job batch (C17)."""
    if ai_cfg is None:
        with db_session() as conn:
            ai_cfg = ai_config.get_active_ai_config(conn, user_id)
    provider = str(ai_cfg.get("provider") or "offline").strip().lower()
    if provider not in ("gemini", "openai", "ollama"):
        return True, None, None, None

    base_url = ai_cfg.get("base_url")
    host_key = ai_guard.resolve_host_key(provider, base_url)
    remaining = ai_guard.is_breaker_open(host_key)
    if remaining is not None:
        return (
            False,
            host_key,
            remaining,
            "Kết nối AI tạm thời gián đoạn, job được hoãn lại.",
        )

    host, port = ai_guard.resolve_host_port(provider, base_url)
    tcp_ok = await ai_guard.check_tcp_connectivity(
        host,
        port,
        timeout=ai_guard.TCP_CHECK_TIMEOUT_SECONDS,
    )
    if not tcp_ok:
        opened_sec = ai_guard.open_breaker(host_key, ai_guard.BREAKER_OPEN_SECONDS)
        return (
            False,
            host_key,
            opened_sec,
            "Không thể mở kết nối TCP tới máy chủ AI.",
        )

    return True, None, None, None


def _postpone_job_for_breaker(
    *,
    job_id: str,
    host_key: str,
    delay_seconds: float,
    detail: str,
    result_payload: dict[str, Any],
    stored_path_override: str | None = None,
) -> None:
    delay_int = max(1, math.ceil(delay_seconds))
    with db_session(mode="immediate") as conn:
        existing_row = conn.execute("SELECT result_json FROM jobs WHERE id = ?", (job_id,)).fetchone()
        existing_rj = _parse_result_json(existing_row["result_json"] if existing_row else None)
        payload = dict(result_payload)
        if "after_send_retries" in existing_rj and "after_send_retries" not in payload:
            payload["after_send_retries"] = existing_rj["after_send_retries"]
        payload["breaker_postponed"] = True
        payload["postponed_host"] = host_key
        payload_json = json.dumps(payload, ensure_ascii=False)
        if stored_path_override is not None:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'received',
                    next_run_at = datetime('now', ?),
                    error_code = 'NETWORK',
                    error_detail = ?,
                    stored_path = ?,
                    result_json = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (f"+{delay_int} seconds", detail, stored_path_override, payload_json, job_id),
            )
        else:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'received',
                    next_run_at = datetime('now', ?),
                    error_code = 'NETWORK',
                    error_detail = ?,
                    result_json = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (f"+{delay_int} seconds", detail, payload_json, job_id),
            )


def _update_job_retry_or_fail(
    *,
    job: dict[str, Any],
    err_code: str,
    err_detail: str,
    call_meta: ai_guard.CallOutcomeMeta | None,
    prev_result: dict[str, Any],
    result_payload: dict[str, Any],
    stored_path_override: str | None = None,
) -> None:
    job_id = job["id"]
    payload = dict(result_payload)
    if "after_send_retries" in prev_result and "after_send_retries" not in payload:
        payload["after_send_retries"] = prev_result["after_send_retries"]

    if call_meta is not None and call_meta.postponed_host is not None:
        _postpone_job_for_breaker(
            job_id=job_id,
            host_key=call_meta.postponed_host,
            delay_seconds=call_meta.postponed_seconds or ai_guard.BREAKER_OPEN_SECONDS,
            detail=err_detail,
            result_payload=payload,
            stored_path_override=stored_path_override,
        )
        return

    new_attempts = int(job["attempts"]) + 1

    if err_code == "TRUNCATED":
        _write_job_status_row(
            job_id=job_id,
            attempts=new_attempts,
            status="failed",
            next_run_offset=None,
            error_code="TRUNCATED",
            error_detail=err_detail,
            result_json=json.dumps(payload, ensure_ascii=False),
            stored_path_override=stored_path_override,
        )
        return

    if call_meta is not None and call_meta.after_send:
        after_send_retries = int(prev_result.get("after_send_retries", 0))
        if after_send_retries < 1:
            payload["after_send_retries"] = after_send_retries + 1
            delay_sec = (
                5
                if err_code == "BAD_OUTPUT"
                else _current_retry_delays[min(new_attempts - 1, len(_current_retry_delays) - 1)]
            )
            _write_job_status_row(
                job_id=job_id,
                attempts=new_attempts,
                status="received",
                next_run_offset=f"+{delay_sec} seconds",
                error_code=err_code,
                error_detail=err_detail,
                result_json=json.dumps(payload, ensure_ascii=False),
                stored_path_override=stored_path_override,
            )
        else:
            _write_job_status_row(
                job_id=job_id,
                attempts=new_attempts,
                status="failed",
                next_run_offset=None,
                error_code=err_code,
                error_detail=err_detail,
                result_json=json.dumps(payload, ensure_ascii=False),
                stored_path_override=stored_path_override,
            )
        return

    if err_code in ("QUOTA", "NETWORK", "QUOTA_EXCEEDED", "NETWORK_ERROR", "RATE_LIMIT"):
        if new_attempts <= int(job["max_attempts"]):
            delay_idx = min(new_attempts - 1, len(_current_retry_delays) - 1)
            delay_sec = _current_retry_delays[delay_idx]
            _write_job_status_row(
                job_id=job_id,
                attempts=new_attempts,
                status="received",
                next_run_offset=f"+{delay_sec} seconds",
                error_code=err_code,
                error_detail=err_detail,
                result_json=json.dumps(payload, ensure_ascii=False),
                stored_path_override=stored_path_override,
            )
        else:
            _write_job_status_row(
                job_id=job_id,
                attempts=new_attempts,
                status="failed",
                next_run_offset=None,
                error_code=err_code,
                error_detail=err_detail,
                result_json=json.dumps(payload, ensure_ascii=False),
                stored_path_override=stored_path_override,
            )
        return

    if err_code == "BAD_OUTPUT":
        if new_attempts <= 2:
            _write_job_status_row(
                job_id=job_id,
                attempts=new_attempts,
                status="received",
                next_run_offset="+5 seconds",
                error_code="BAD_OUTPUT",
                error_detail=err_detail,
                result_json=json.dumps(payload, ensure_ascii=False),
                stored_path_override=stored_path_override,
            )
        else:
            _write_job_status_row(
                job_id=job_id,
                attempts=new_attempts,
                status="failed",
                next_run_offset=None,
                error_code="BAD_OUTPUT",
                error_detail=err_detail,
                result_json=json.dumps(payload, ensure_ascii=False),
                stored_path_override=stored_path_override,
            )
        return

    _write_job_status_row(
        job_id=job_id,
        attempts=new_attempts,
        status="failed",
        next_run_offset=None,
        error_code=err_code,
        error_detail=err_detail,
        result_json=json.dumps(payload, ensure_ascii=False),
        stored_path_override=stored_path_override,
    )


def _write_job_status_row(
    *,
    job_id: str,
    attempts: int,
    status: str,
    next_run_offset: str | None,
    error_code: str | None,
    error_detail: str | None,
    result_json: str,
    stored_path_override: str | None = None,
) -> None:
    with db_session(mode="immediate") as conn:
        if next_run_offset is not None:
            if stored_path_override is not None:
                conn.execute(
                    """
                    UPDATE jobs
                    SET attempts = ?, next_run_at = datetime('now', ?),
                        status = ?, error_code = ?, error_detail = ?,
                        stored_path = ?, result_json = ?, updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (attempts, next_run_offset, status, error_code, error_detail, stored_path_override, result_json, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE jobs
                    SET attempts = ?, next_run_at = datetime('now', ?),
                        status = ?, error_code = ?, error_detail = ?,
                        result_json = ?, updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (attempts, next_run_offset, status, error_code, error_detail, result_json, job_id),
                )
        else:
            if stored_path_override is not None:
                conn.execute(
                    """
                    UPDATE jobs
                    SET attempts = ?, next_run_at = NULL,
                        status = ?, error_code = ?, error_detail = ?,
                        stored_path = ?, result_json = ?, updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (attempts, status, error_code, error_detail, stored_path_override, result_json, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE jobs
                    SET attempts = ?, next_run_at = NULL,
                        status = ?, error_code = ?, error_detail = ?,
                        result_json = ?, updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (attempts, status, error_code, error_detail, result_json, job_id),
                )


def find_prefetch_blocking_failed_job(
    conn: Any,
    user_id: str,
    subject_id: int,
) -> dict[str, Any] | None:
    """Return failed job payload if any chunk prefetch would pick is in failure cooldown (C17)."""
    cfg = learning_config.load_learning_config()
    cooldown_hours = float(cfg["prefetch_failure_cooldown_hours"])
    if cooldown_hours <= 0:
        return None

    max_chunks = max(1, int(getattr(config, "AI_MAX_CHUNKS", 8)))
    chunk_rows = conn.execute(
        """
        SELECT id FROM chunks
        WHERE subject_id = ? AND user_id = ?
        ORDER BY times_used ASC, id ASC
        LIMIT ?
        """,
        (subject_id, user_id, max_chunks),
    ).fetchall()
    candidate_ids = {int(r["id"]) for r in chunk_rows}
    if not candidate_ids:
        return None

    cooldown_seconds = round(cooldown_hours * 3600)
    failed_rows = conn.execute(
        """
        SELECT * FROM jobs
        WHERE user_id = ? AND subject_id = ? AND status = 'failed'
          AND updated_at > datetime('now', ?)
        ORDER BY updated_at DESC, rowid DESC
        """,
        (user_id, subject_id, f"-{cooldown_seconds} seconds"),
    ).fetchall()
    for row in failed_rows:
        rj = _parse_result_json(row["result_json"])
        raw_failed = rj.get("failed_chunk_ids")
        if not isinstance(raw_failed, list):
            continue
        failed_ids = {
            int(cid) for cid in raw_failed if isinstance(cid, int) and not isinstance(cid, bool)
        }
        if candidate_ids & failed_ids:
            formatted = _format_job_dict(dict(row))
            formatted["job_id"] = row["id"]
            return formatted
    return None


def retry_job_by_id(job_id: str, user_id: str) -> tuple[str, dict[str, Any] | None]:
    """Idempotently retry a failed job via conditional UPDATE (C17)."""
    if job_id.startswith("doc-job-"):
        doc_job = get_job_by_id(job_id, user_id)
        if doc_job is None:
            return "not_found", None
        return "ok", doc_job

    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND user_id = ?",
            (job_id, user_id),
        ).fetchone()
    if not row:
        return "not_found", None

    job_dict = dict(row)
    if job_dict["status"] != "failed":
        return "ok", _format_job_dict(job_dict)

    if job_dict["type"] in ("upload", "document", "phan"):
        stored_path = job_dict.get("stored_path")
        if not stored_path or not Path(stored_path).exists():
            return "source_missing", None

    rj = _parse_result_json(job_dict.get("result_json"))
    for transient_key in ("failed_chunk_ids", "after_send_retries", "breaker_postponed", "postponed_host"):
        rj.pop(transient_key, None)
    clean_result_json = json.dumps(rj, ensure_ascii=False) if rj else None

    updated = False
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            UPDATE jobs
            SET status = 'received',
                attempts = 0,
                next_run_at = NULL,
                error_code = NULL,
                error_detail = NULL,
                progress = 0.0,
                result_json = ?,
                updated_at = datetime('now')
            WHERE id = ? AND user_id = ? AND status = 'failed'
            """,
            (clean_result_json, job_id, user_id),
        )
        updated = cur.rowcount == 1
        if updated:
            conn.execute(
                "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'job', ?, 'update')",
                (user_id, job_id),
            )
        refreshed = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND user_id = ?",
            (job_id, user_id),
        ).fetchone()

    if updated:
        worker.wake()

    if not refreshed:
        return "not_found", None
    return "ok", _format_job_dict(dict(refreshed))


def resume_breaker_postponed_jobs(host_key: str) -> int:
    """Clear next_run_at on jobs postponed by the breaker for host_key and wake worker."""
    resumed = 0
    with db_session(mode="immediate") as conn:
        rows = conn.execute(
            """
            SELECT id, result_json FROM jobs
            WHERE status = 'received' AND next_run_at IS NOT NULL
            """
        ).fetchall()
        for row in rows:
            rj = _parse_result_json(row["result_json"])
            if rj.get("breaker_postponed") and rj.get("postponed_host") == host_key:
                rj.pop("breaker_postponed", None)
                rj.pop("postponed_host", None)
                clean_json = json.dumps(rj, ensure_ascii=False) if rj else None
                cur = conn.execute(
                    """
                    UPDATE jobs
                    SET next_run_at = NULL, result_json = ?, updated_at = datetime('now')
                    WHERE id = ? AND status = 'received'
                    """,
                    (clean_json, row["id"]),
                )
                if cur.rowcount == 1:
                    resumed += 1
    if resumed > 0:
        worker.wake()
    return resumed


async def execute_job(job_id: str) -> bool:
    """Xử lý một job theo quy trình C10/C17 với conditional claim UPDATE."""
    if job_id.startswith("doc-job-"):
        return False

    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            UPDATE jobs
            SET status = CASE WHEN type IN ('upload', 'document') THEN 'parsing' ELSE 'generating' END,
                progress = CASE WHEN type IN ('upload', 'document') THEN 0.25 ELSE 0.5 END,
                updated_at = datetime('now')
            WHERE id = ? AND status = 'received'
            """,
            (job_id,),
        )
        if cur.rowcount == 0:
            return False
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not job:
            return False
        job_data = dict(job)

    job_type = job_data["type"]
    try:
        if job_type in ("upload", "document"):
            await _process_upload_job(job_data, generate_questions=(job_type == "upload"))
        elif job_type == "prefetch":
            await _process_prefetch_job(job_data)
        elif job_type == "phan":
            await _process_parts_job(job_data)
        else:
            with db_session(mode="immediate") as conn:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'failed', error_code = 'UNKNOWN_TYPE',
                        error_detail = 'Loại job không được hỗ trợ', updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (job_id,),
                )
        return True
    except Exception as exc:
        logger.exception("Lỗi không mong muốn khi thực thi job %s: %s", job_id, exc)
        with db_session(mode="immediate") as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed', error_code = 'SYSTEM_ERROR',
                    error_detail = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (str(exc), job_id),
            )
        return True
    finally:
        with db_session(mode="immediate") as conn:
            conn.execute(
                "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'job', ?, 'update')",
                (job_data["user_id"], job_id),
            )


def _read_upload(path: Path, content: bytes, ext: str, filename: str, for_rules: bool) -> tuple[DocumentText | None, str, list[str], list[TextChunk]]:
    """(what the rule generator reads, text, warnings, chunks) of a stored file."""
    document = rule_questions.read_document(path, content, ext) if for_rules else None
    if document and document.marked:
        extracted, warnings = document.marked, []
    else:
        if document and ext in ("txt", "md"):  # Any encoding a text editor saves, not only UTF-8.
            content = document.text.encode("utf-8")
        extracted, warnings = parse_document(content, ext)
    return document, extracted, warnings, chunk_text(extracted, filename=filename)


def store_parts(conn: Any, user_id: str, doc_id: int, parts: list[Part]) -> None:
    """Only for a document that has none yet."""
    if conn.execute("SELECT 1 FROM phan WHERE document_id = ?", (doc_id,)).fetchone():
        return
    conn.executemany(
        """
        INSERT INTO phan (user_id, document_id, thu_tu, tieu_de, trang_dau, trang_cuoi, vi_tri_dau, vi_tri_cuoi, so_tu)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (user_id, doc_id, number, part.title, part.first_page, part.last_page, part.start, part.end, part.words)
            for number, part in enumerate(parts, 1)
        ],
    )


NO_QUESTION = "Phần này không có câu nêu định nghĩa hay sự kiện rõ ràng, nên chưa tạo được câu hỏi."


async def _generate_parts(job: dict[str, Any], doc_id: int, text: str, wanted: set[int] | None) -> tuple[int, str, list[str]]:
    """Questions for the parts of a document that have none yet (`wanted`: only these). (made now, message, warnings).

    Each window is made outside the event loop and stored in one transaction with the state of its parts, so a server
    that stops leaves whole parts only, and the job goes on with the others.
    """
    with db_session() as conn:
        parts = [dict(r) for r in conn.execute("SELECT * FROM phan WHERE document_id = ? ORDER BY thu_tu", (doc_id,))]
        chunk_texts = [(r["id"], r["content"]) for r in conn.execute("SELECT id, content FROM chunks WHERE document_id = ? ORDER BY chunk_index", (doc_id,))]
    open_ids = {p["id"] for p in parts if p["trang_thai"] == "chua_tao" and (wanted is None or p["id"] in wanted)}
    todo = [window for window in rule_questions.windows(parts) if open_ids & {p["id"] for p in window}]
    if not todo or not chunk_texts:
        return 0, "", []
    chunks = await asyncio.to_thread(rule_questions.places, chunk_texts)
    made = dropped = words = finished = 0
    messages: list[str] = []
    for window in todo:
        rows, message = await asyncio.to_thread(
            rule_questions.make_questions,
            text[window[0]["vi_tri_dau"]:window[-1]["vi_tri_cuoi"]],
            chunks,
            rule_questions.places([(p["id"], text[p["vi_tri_dau"]:p["vi_tri_cuoi"]]) for p in window]),
        )
        messages.append(message)
        words += sum(p["so_tu"] for p in window if p["id"] in open_ids)
        finished += len(open_ids & {p["id"] for p in window})
        with db_session(mode="immediate") as conn:
            stored, left = _store_part_questions(conn, job, [p["id"] for p in window if p["id"] in open_ids], rows, message)
            conn.execute(
                """
                UPDATE jobs SET progress = ?, updated_at = datetime('now'),
                    result_json = json_set(COALESCE(result_json, '{}'), '$.parts_done', ?, '$.parts_total', ?) WHERE id = ?
                """,
                (0.5 + 0.45 * finished / len(open_ids), finished, len(open_ids), job["id"]),
            )
        made, dropped = made + stored, dropped + left
    warnings = [f"Tài khoản đã đủ {MAX_QUESTIONS_PER_USER} câu hỏi, nên {dropped} câu không lưu được."] if dropped else []
    if len(messages) == 1 and not dropped:
        return made, messages[0], warnings
    return made, _whole_message(made, words, messages), warnings


def _whole_message(made: int, words: int, messages: list[str]) -> str:
    """The generator's sentence for one window, said of all of them."""
    if not any(message.startswith("Tạo được") for message in messages):
        return messages[0]
    skipped = sum(int(n) for message in messages for n in re.findall(r"đã bỏ (\d+) từ", message))
    code = f", đã bỏ {skipped} từ thuộc code, công thức hoặc bảng số" if skipped else ""
    return f"Tạo được {made} câu từ {words} từ{code}. Hãy xem lại trước khi ôn."


def _source_key(sha256_hash: str | None, question: str) -> str | None:
    """questions.source_key: the file, and the question as it was made there. It stays when the student changes the question."""
    return f"{sha256_hash}:{hashlib.sha256(question.encode()).hexdigest()[:16]}" if sha256_hash else None


def _take_back(conn: Any, job: dict[str, Any], sha256_hash: str | None, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deleting a document leaves its questions: the same file added again takes them back, with what was learned.

    Returns the rows found. The key tells exactly. Questions made before 1.2.0 have the file alone, then the parts the student
    did not change tell; without even the file (deleted before 1.2.0) only an unchanged question is taken.
    """
    left = [dict(q) for q in conn.execute(
        """
        SELECT id, question, source_excerpt, dang, source_key FROM questions
        WHERE user_id = ? AND subject_id = ? AND origin = ? AND chunk_id IS NULL AND phan_id IS NULL ORDER BY id
        """,
        (job["user_id"], job["subject_id"], BY_RULES),
    )]
    wanted = [(row, _source_key(sha256_hash, row["question"])) for row in rows]
    found: list[dict[str, Any]] = []

    def look(is_it: Callable[[dict[str, Any], dict[str, Any], str | None], bool]) -> None:
        for row, key in wanted:
            old = None if any(row is taken for taken in found) else next((q for q in left if is_it(q, row, key)), None)
            if not old:
                continue
            left.remove(old)
            found.append(row)
            conn.execute("UPDATE questions SET chunk_id = ?, phan_id = ?, source_key = ? WHERE id = ?", (row["chunk_id"], row["phan_id"], key, old["id"]))
            conn.execute(
                "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'question', ?, 'update')",
                (job["user_id"], str(old["id"])),
            )

    if sha256_hash:
        look(lambda q, _row, key: q["source_key"] == key)
    for same in (("question", "source_excerpt"), ("source_excerpt", "dang"), ("question", "dang")) if sha256_hash else ():
        def made_before(q: dict[str, Any], row: dict[str, Any], _key: str | None, same: tuple[str, str] = same) -> bool:
            return q["source_key"] == sha256_hash and bool(row[same[0]]) and all(q[name] == row[name] for name in same)
        look(made_before)
    look(lambda q, row, _key: q["source_key"] is None and q["question"] == row["question"] and q["source_excerpt"] == row["source_excerpt"])
    return found


def _store_part_questions(conn: Any, job: dict[str, Any], phan_ids: list[int], rows: list[dict[str, Any]], message: str) -> tuple[int, int]:
    """(stored, without a place in the account). A part that is gone or done meanwhile takes none."""
    user_id = job["user_id"]
    still = {r["id"] for r in conn.execute("SELECT id FROM phan WHERE user_id = ? AND trang_thai = 'chua_tao'", (user_id,))}
    ours = [row for row in rows if row["phan_id"] in phan_ids and row["phan_id"] in still]
    file = conn.execute(
        "SELECT d.sha256 FROM phan p JOIN documents d ON d.id = p.document_id WHERE p.id = ?", (phan_ids[0],)
    ).fetchone() if phan_ids else None
    sha256_hash = file["sha256"] if file else None
    back = _take_back(conn, job, sha256_hash, ours)  # They are in the account already and need no room.
    room = max(0, MAX_QUESTIONS_PER_USER - conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = ?", (user_id,)).fetchone()[0])
    best = [row for row in ours if not any(row is old for old in back)][:room]
    stored = left = 0
    for phan_id in phan_ids:
        mine = [row for row in rows if row["phan_id"] == phan_id]
        fitting = [row for row in best if row["phan_id"] == phan_id]
        kept = sum(row["phan_id"] == phan_id for row in back)
        if mine and not fitting and not kept:
            left += len(mine)
            continue  # Stays open: the student can make room and ask again.
        note = None if mine else NO_QUESTION if message.startswith("Tạo được") else message
        claimed = conn.execute(
            "UPDATE phan SET trang_thai = ?, loi_nhan = ? WHERE id = ? AND user_id = ? AND trang_thai = 'chua_tao'",
            ("da_tao" if mine else "khong_co_cau", note, phan_id, user_id),
        ).rowcount
        if not claimed:
            continue
        for row in fitting:
            question_id = conn.execute(
                """
                INSERT INTO questions (
                    next_review_date, user_id, subject_id, chunk_id, phan_id, session_id, question, options_json, correct_index, explanation,
                    flashcard_front, flashcard_back, source_excerpt, gen_source, bloom, origin, dang, source_key
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, '', ?, ?, ?, ?, 'remember', ?, ?, ?)
                """,
                (
                    clock.today_str(), user_id, job["subject_id"], row["chunk_id"], phan_id, row["question"],
                    json.dumps(row["options"], ensure_ascii=False), row["correct_index"], row["question"], row["answer"],
                    row["source_excerpt"], rule_questions.GEN_SOURCE, BY_RULES, row["dang"],
                    _source_key(sha256_hash, row["question"]),
                ),
            ).lastrowid
            conn.execute(
                "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'question', ?, 'create')",
                (user_id, str(question_id)),
            )
        stored += len(fitting) + kept
        left += len(mine) - len(fitting) - kept
    return stored, left


async def _process_parts_job(job: dict[str, Any]) -> None:
    """Questions for parts the student chose (POST /documents/{id}/generate)."""
    asked = _parse_result_json(job["result_json"])
    path = Path(job["stored_path"])

    def read() -> str:
        return rule_questions.read_document(path, path.read_bytes(), path.suffix.lower().lstrip(".")).text

    def fail(code: str, detail: str) -> None:
        with db_session(mode="immediate") as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', error_code = ?, error_detail = ?, updated_at = datetime('now') WHERE id = ?",
                (code, detail, job["id"]),
            )

    try:
        text = await asyncio.to_thread(read)
    except FileNotFoundError:
        return fail("FILE_NOT_FOUND", "File tài liệu không tồn tại trên hệ thống lưu trữ.")
    except ParserError as error:
        return fail(error.code, error.detail)
    except rule_questions.UnreadableDocument as error:
        return fail("PARSE_FAILED", str(error))
    with db_session() as conn:
        parts = conn.execute("SELECT vi_tri_dau, vi_tri_cuoi, so_tu FROM phan WHERE document_id = ?", (asked["document_id"],)).fetchall()
    if any(len(text[p["vi_tri_dau"]:p["vi_tri_cuoi"]].split()) != p["so_tu"] for p in parts):
        return fail("PARTS_CHANGED", "File không còn giống lúc chia phần. Hãy xoá tài liệu rồi thêm lại file.")
    made, message, warnings = await _generate_parts(job, asked["document_id"], text, set(asked["phan_ids"]))
    result = {**asked, "filename": job["filename"], "questions_count": made, "warnings": warnings}
    result["message"] = message or "Các phần đã chọn đều được tạo câu từ trước."
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            UPDATE jobs SET status = 'ready', progress = 1.0, error_code = NULL, error_detail = NULL,
                result_json = ?, updated_at = datetime('now') WHERE id = ?
            """,
            (json.dumps(result, ensure_ascii=False), job["id"]),
        )


async def _process_upload_job(job: Dict[str, Any], generate_questions: bool = True) -> None:
    job_id = job["id"]
    user_id = job["user_id"]
    subject_id = job["subject_id"]
    stored_path_str = job["stored_path"]
    filename = job["filename"] or "document.txt"
    sha256_val = job["sha256"]

    # --- 1. Giai đoạn PARSING ---
    with db_session(mode="immediate") as conn:
        conn.execute(
            "UPDATE jobs SET status = 'parsing', progress = 0.25, updated_at = datetime('now') WHERE id = ?",
            (job_id,),
        )

    file_path = Path(stored_path_str) if stored_path_str else None
    if not file_path or not file_path.exists():
        with db_session(mode="immediate") as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed', error_code = 'FILE_NOT_FOUND',
                    error_detail = 'File tài liệu không tồn tại trên hệ thống lưu trữ.',
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (job_id,),
            )
        return

    content_bytes = file_path.read_bytes()
    ext = file_path.suffix.lower().lstrip(".") or Path(filename).suffix.lower().lstrip(".")

    use_rules = generate_questions and not config.AI_ENABLED
    try:
        document, extracted, warnings, chunks = await asyncio.to_thread(
            _read_upload, file_path, content_bytes, ext, filename, use_rules
        )
        if not chunks:
            if file_path and file_path.exists():
                try:
                    file_path.unlink()
                except OSError:
                    pass
            with db_session(mode="immediate") as conn:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'failed', error_code = 'EMPTY_CONTENT',
                        error_detail = 'File không có nội dung chữ để tạo câu hỏi.',
                        updated_at = datetime('now')
                    WHERE id = ?
                    """,
                    (job_id,),
                )
            return
    except (ParserError, rule_questions.UnreadableDocument) as pe:
        if file_path and file_path.exists():
            try:
                file_path.unlink()
            except OSError:
                pass
        with db_session(mode="immediate") as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed', error_code = ?, error_detail = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (*((pe.code, pe.detail) if isinstance(pe, ParserError) else ("PARSE_FAILED", str(pe))), job_id),
            )
        return
    except Exception as exc:
        if file_path and file_path.exists():
            try:
                file_path.unlink()
            except OSError:
                pass
        with db_session(mode="immediate") as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed', error_code = 'PARSE_FAILED',
                    error_detail = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (f"Lỗi phân tích tài liệu: {str(exc)}", job_id),
            )
        return

    # Lưu document và chunks nếu chưa tồn tại (lưu cả sha256)
    doc_id = None
    with db_session(mode="immediate") as conn:
        existing_doc = conn.execute(
            "SELECT id FROM documents WHERE user_id = ? AND subject_id = ? AND stored_path = ?",
            (user_id, subject_id, str(file_path)),
        ).fetchone()

        if existing_doc:
            doc_id = existing_doc["id"]
        else:
            cur = conn.execute(
                """
                INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count, sha256)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, subject_id, filename, str(file_path), ext, len(extracted), len(chunks), sha256_val),
            )
            doc_id = cur.lastrowid
            conn.execute(
                "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'document', ?, 'create')",
                (user_id, str(doc_id)),
            )
            conn.executemany(
                """
                INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [(user_id, subject_id, doc_id, idx, ch.chapter, ch.heading, ch.content) for idx, ch in enumerate(chunks)],
            )

        if document:
            store_parts(conn, user_id, doc_id, document.parts(filename))

    questions_generated = 0
    prev_result = _parse_result_json(job.get("result_json"))

    # --- 2. Giai đoạn GENERATING (chỉ áp dụng cho job tạo câu hỏi tự động) ---
    message = ""
    if document:
        with db_session(mode="immediate") as conn:
            conn.execute(
                "UPDATE jobs SET status = 'generating', progress = 0.5, updated_at = datetime('now') WHERE id = ?",
                (job_id,),
            )
        questions_generated, message, full = await _generate_parts(job, doc_id, document.text, None)
        warnings = [*warnings, *full]
    elif generate_questions:
        with db_session(mode="immediate") as conn:
            conn.execute(
                "UPDATE jobs SET status = 'generating', progress = 0.5, updated_at = datetime('now') WHERE id = ?",
                (job_id,),
            )

            # 3. Enforce daily_gen_limit và tổng hạn mức câu hỏi (C10 & C11)
            curr_total_q = conn.execute(
                "SELECT COUNT(*) FROM questions WHERE user_id = ?",
                (user_id,),
            ).fetchone()[0]
            remaining_total_quota = max(0, MAX_QUESTIONS_PER_USER - curr_total_q)

            settings_row = conn.execute(
                "SELECT daily_gen_limit FROM user_settings WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            daily_limit = settings_row["daily_gen_limit"] if settings_row else DAILY_GEN_LIMIT

            today_str = clock.today_str()
            usage_row = conn.execute(
                "SELECT generated_count FROM generation_usage WHERE user_id = ? AND usage_date = ?",
                (user_id, today_str),
            ).fetchone()
            gen_today = usage_row["generated_count"] if usage_row else 0
            remaining_daily_quota = max(0, daily_limit - gen_today)

            chunk_rows = conn.execute(
                "SELECT id, chapter, heading, content FROM chunks WHERE document_id = ? ORDER BY chunk_index ASC",
                (doc_id,),
            ).fetchall()
            max_chunks = max(1, int(getattr(config, "AI_MAX_CHUNKS", 8)))
            chunks_for_ai = _select_spread_chunks([dict(r) for r in chunk_rows], max_chunks)

            subj_row = conn.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,)).fetchone()
            subject_name = subj_row["name"] if subj_row else "Chung"
            existing_q_texts = [
                r["question"]
                for r in conn.execute(
                    "SELECT question FROM questions WHERE subject_id = ? AND user_id = ? ORDER BY id ASC",
                    (subject_id, user_id),
                ).fetchall()
            ]
            user_ai_cfg = ai_config.get_active_ai_config(conn, user_id) if config.AI_ENABLED else None

        # Nếu còn hạn mức ngày VÀ còn hạn mức tổng, tiến hành sinh câu hỏi
        if remaining_total_quota > 0 and remaining_daily_quota > 0 and chunks_for_ai:
            target_count = min(len(chunks_for_ai), remaining_total_quota, remaining_daily_quota, 5)
            ai_error = None
            if config.AI_ENABLED:
                chunk_ids_for_ai = [int(c["id"]) for c in chunks_for_ai if c.get("id") is not None]
                _save_job_failed_chunk_ids(job_id, chunk_ids_for_ai)

                doc_result_payload: dict[str, Any] = {
                    "document_id": doc_id,
                    "filename": filename,
                    "char_count": len(extracted),
                    "chunk_count": len(chunks),
                    "questions_count": 0,
                    "warnings": warnings,
                    "failed_chunk_ids": chunk_ids_for_ai,
                }

                tcp_ok, host_key, delay_sec, tcp_detail = await _precheck_batch_breaker_and_tcp(
                    user_id, ai_cfg=user_ai_cfg
                )
                if not tcp_ok and host_key is not None:
                    _postpone_job_for_breaker(
                        job_id=job_id,
                        host_key=host_key,
                        delay_seconds=delay_sec or ai_guard.BREAKER_OPEN_SECONDS,
                        detail=tcp_detail or "Không thể kết nối tới máy chủ AI.",
                        result_payload=doc_result_payload,
                    )
                    return

                with ai_guard.job_context(job_id):
                    ai_items, gen_source, ai_error = await generate_questions_from_chunks(
                        subject_name=subject_name,
                        chunks=chunks_for_ai,
                        count=target_count,
                        existing_questions=existing_q_texts,
                        ai_config=user_ai_cfg,
                    )
                    call_meta = ai_guard.get_last_call_meta()

                if ai_error:
                    err_code = ai_error.get("code", "AI_ERROR")
                    err_detail = ai_error.get("detail", "")

                    if err_code == "TOKEN_BUDGET":
                        budget_warning = err_detail or "Đã vượt trần token AI hôm nay; đã lưu câu hỏi offline."
                        if budget_warning not in warnings:
                            warnings.append(budget_warning)
                        if not ai_items:
                            ai_items = generate_offline_questions(
                                chunks_for_ai, target_count, existing_questions=existing_q_texts
                            )
                            gen_source = "offline-fallback"
                    else:
                        _update_job_retry_or_fail(
                            job=job,
                            err_code=err_code,
                            err_detail=err_detail,
                            call_meta=call_meta,
                            prev_result=prev_result,
                            result_payload=doc_result_payload,
                        )
                        return

            # Lưu câu hỏi; chỉ trừ generation_usage khi sinh AI thành công (không có ai_error)
            if ai_items and (ai_error is None or ai_error.get("code") == "TOKEN_BUDGET"):
                with db_session(mode="immediate") as conn:
                    stored_stems = [
                        r["question"]
                        for r in conn.execute(
                            "SELECT question FROM questions WHERE subject_id = ? AND user_id = ?",
                            (subject_id, user_id),
                        ).fetchall()
                    ]
                    ai_items = dedupe_questions(ai_items, existing_stems=stored_stems)
                    curr_q = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = ?", (user_id,)).fetchone()[0]
                    allowed_insert = min(max(0, MAX_QUESTIONS_PER_USER - curr_q), remaining_daily_quota)
                    to_insert = ai_items[:allowed_insert]

                    for item in to_insert:
                        cur_q = conn.execute(
                            """
                            INSERT INTO questions (
                                next_review_date, user_id, subject_id, chunk_id, session_id,
                                question, options_json, correct_index, explanation,
                                flashcard_front, flashcard_back, source_excerpt, gen_source, bloom, origin, dang
                            ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'trac_nghiem')
                            """,
                            (
                                clock.today_str(), user_id,
                                subject_id,
                                item.get("chunk_id"),
                                item["question"],
                                json.dumps(item["options"], ensure_ascii=False),
                                item["correct_index"],
                                item["explanation"],
                                item["flashcard_front"],
                                item["flashcard_back"],
                                item.get("source_excerpt", ""),
                                gen_source,
                                item.get("bloom"),
                                question_origin(gen_source),
                            ),
                        )
                        conn.execute(
                            "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'question', ?, 'create')",
                            (user_id, str(cur_q.lastrowid)),
                        )

                    questions_generated = len(to_insert)

                    # Cập nhật generation_usage CHỈ KHI sinh thành công bằng AI
                    if questions_generated > 0 and ai_error is None:
                        conn.execute(
                            """
                            INSERT INTO generation_usage (user_id, usage_date, generated_count)
                            VALUES (?, ?, ?)
                            ON CONFLICT(user_id, usage_date) DO UPDATE SET
                                generated_count = generation_usage.generated_count + excluded.generated_count
                            """,
                            (user_id, today_str, questions_generated),
                        )

    # --- 3. Giai đoạn READY ---
    with db_session(mode="immediate") as conn:
        if document:  # Also those stored before the server stopped.
            questions_generated = conn.execute(
                "SELECT COUNT(*) FROM questions q JOIN phan p ON p.id = q.phan_id WHERE p.document_id = ?", (doc_id,)
            ).fetchone()[0]
            message = message or f"Tạo được {questions_generated} câu. Hãy xem lại trước khi ôn."
        result_data = {
            "document_id": doc_id,
            "filename": filename,
            "char_count": len(extracted),
            "chunk_count": len(chunks),
            "questions_count": questions_generated,
            "warnings": warnings,
        }
        if message:
            result_data["message"] = message
        conn.execute(
            """
            UPDATE jobs
            SET status = 'ready', progress = 1.0, next_run_at = NULL,
                error_code = NULL, error_detail = NULL,
                result_json = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (json.dumps(result_data, ensure_ascii=False), job_id),
        )
        conn.execute(
            "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'job', ?, 'update')",
            (user_id, job_id),
        )


async def _process_prefetch_job(job: Dict[str, Any]) -> None:
    """Xử lý prefetch theo CONTRACT C10: nhận days_ahead 1..7, sinh trước phiên theo hạn mức ngày."""
    job_id = job["id"]
    user_id = job["user_id"]
    subject_id = job["subject_id"]

    try:
        days_ahead = int(job["stored_path"]) if job["stored_path"] and job["stored_path"].isdigit() else 1
    except Exception:
        days_ahead = 1
    days_ahead = max(1, min(7, days_ahead))

    prev_result = {}
    if job.get("result_json"):
        try:
            prev_result = json.loads(job["result_json"])
        except Exception:
            pass
    prev_questions = int(prev_result.get("questions_count", 0))
    prev_sessions = int(prev_result.get("sessions_created", 0))
    days_ahead_total = int(prev_result.get("days_ahead_total", 0)) or (prev_sessions + days_ahead)
    warnings: list[str] = [str(w) for w in (prev_result.get("warnings") or []) if w]

    if not config.AI_ENABLED:
        off_result: dict[str, Any] = {
            "days_ahead": days_ahead_total,
            "sessions_created": 0,
            "questions_count": 0,
        }
        with db_session(mode="immediate") as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'ready', progress = 1.0, next_run_at = NULL,
                    error_code = NULL, error_detail = NULL,
                    result_json = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (json.dumps(off_result, ensure_ascii=False), job_id),
            )
            conn.execute(
                "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'job', ?, 'update')",
                (user_id, job_id),
            )
        return

    with db_session(mode="immediate") as conn:
        conn.execute(
            "UPDATE jobs SET status = 'generating', progress = 0.5, updated_at = datetime('now') WHERE id = ?",
            (job_id,),
        )

        settings_row = conn.execute(
            "SELECT daily_gen_limit, questions_per_session FROM user_settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        daily_limit = settings_row["daily_gen_limit"] if settings_row else DAILY_GEN_LIMIT
        qps = settings_row["questions_per_session"] if settings_row else 10

        today_str = clock.today_str()
        usage_row = conn.execute(
            "SELECT generated_count FROM generation_usage WHERE user_id = ? AND usage_date = ?",
            (user_id, today_str),
        ).fetchone()
        gen_today = usage_row["generated_count"] if usage_row else 0
        remaining_daily = max(0, daily_limit - gen_today)

        total_q_row = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = ?", (user_id,)).fetchone()
        curr_total_q = total_q_row[0] if total_q_row else 0
        remaining_total = max(0, MAX_QUESTIONS_PER_USER - curr_total_q)

        max_chunks = max(1, int(getattr(config, "AI_MAX_CHUNKS", 8)))
        chunk_rows = conn.execute(
            "SELECT id, chapter, heading, content FROM chunks WHERE subject_id = ? AND user_id = ? ORDER BY times_used ASC, id ASC LIMIT ?",
            (subject_id, user_id, max_chunks),
        ).fetchall()
        chunks_for_ai = [dict(r) for r in chunk_rows]

        subj_row = conn.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        subject_name = subj_row["name"] if subj_row else "Chung"
        existing_q_texts = [
            r["question"]
            for r in conn.execute(
                "SELECT question FROM questions WHERE subject_id = ? AND user_id = ? ORDER BY id ASC",
                (subject_id, user_id),
            ).fetchall()
        ]
        blocking_failed = find_prefetch_blocking_failed_job(conn, user_id, subject_id)
        user_ai_cfg = ai_config.get_active_ai_config(conn, user_id)

    sessions_created = 0
    total_prefetched = 0

    if blocking_failed is not None:
        skip_warning = "Đã bỏ qua sinh câu hỏi vì có job lỗi đang trong thời gian chờ thử lại."
        if skip_warning not in warnings:
            warnings.append(skip_warning)
    elif remaining_daily > 0 and remaining_total > 0 and chunks_for_ai:
        chunk_ids_for_ai = [int(c["id"]) for c in chunks_for_ai if c.get("id") is not None]
        _save_job_failed_chunk_ids(job_id, chunk_ids_for_ai)

        tcp_ok, host_key, delay_sec, tcp_detail = await _precheck_batch_breaker_and_tcp(
            user_id, ai_cfg=user_ai_cfg
        )
        if not tcp_ok and host_key is not None:
            _postpone_job_for_breaker(
                job_id=job_id,
                host_key=host_key,
                delay_seconds=delay_sec or ai_guard.BREAKER_OPEN_SECONDS,
                detail=tcp_detail or "Không thể kết nối tới máy chủ AI.",
                result_payload={
                    "days_ahead_total": days_ahead_total,
                    "days_ahead": days_ahead_total,
                    "sessions_created": prev_sessions,
                    "questions_count": prev_questions,
                    "failed_chunk_ids": chunk_ids_for_ai,
                },
                stored_path_override=str(days_ahead),
            )
            return

        for _d in range(days_ahead):
            if remaining_daily <= 0 or remaining_total <= 0:
                break

            target_count = min(remaining_daily, remaining_total, qps, 5)
            if target_count <= 0:
                break

            with ai_guard.job_context(job_id):
                ai_items, gen_source, ai_err = await generate_questions_from_chunks(
                    subject_name=subject_name,
                    chunks=chunks_for_ai,
                    count=target_count,
                    existing_questions=existing_q_texts,
                    ai_config=user_ai_cfg,
                )
                call_meta = ai_guard.get_last_call_meta()

            if ai_err:
                err_code = ai_err.get("code", "AI_ERROR") if isinstance(ai_err, dict) else str(ai_err)
                err_detail = ai_err.get("detail", "") if isinstance(ai_err, dict) else ""

                remaining_days_after = days_ahead - sessions_created
                cum_questions = prev_questions + total_prefetched
                cum_sessions = prev_sessions + sessions_created

                if err_code == "TOKEN_BUDGET":
                    budget_warning = err_detail or "Đã vượt trần token AI hôm nay; đã lưu câu hỏi offline."
                    if budget_warning not in warnings:
                        warnings.append(budget_warning)
                    if not ai_items:
                        ai_items = generate_offline_questions(
                            chunks_for_ai, target_count, existing_questions=existing_q_texts
                        )
                        gen_source = "offline-fallback"
                else:
                    _update_job_retry_or_fail(
                        job=job,
                        err_code=err_code,
                        err_detail=err_detail,
                        call_meta=call_meta,
                        prev_result=prev_result,
                        result_payload={
                            "days_ahead_total": days_ahead_total,
                            "days_ahead": days_ahead_total,
                            "sessions_created": cum_sessions,
                            "questions_count": cum_questions,
                            "failed_chunk_ids": chunk_ids_for_ai,
                        },
                        stored_path_override=str(remaining_days_after),
                    )
                    return

            if ai_items:
                with db_session(mode="immediate") as conn:
                    stored_stems = [
                        r["question"]
                        for r in conn.execute(
                            "SELECT question FROM questions WHERE subject_id = ? AND user_id = ?",
                            (subject_id, user_id),
                        ).fetchall()
                    ]
                    ai_items = dedupe_questions(ai_items, existing_stems=stored_stems)
                    if not ai_items:
                        continue

                    max_day_row = conn.execute(
                        "SELECT MAX(day_number) FROM daily_sessions WHERE user_id = ? AND subject_id = ?",
                        (user_id, subject_id),
                    ).fetchone()
                    max_day = max_day_row[0] if max_day_row and max_day_row[0] is not None else -1
                    next_day = max_day + 1
                    session_date = (clock.now() + timedelta(days=prev_sessions + sessions_created + 1)).strftime("%Y-%m-%d")

                    sess_cur = conn.execute(
                        """
                        INSERT OR IGNORE INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, status)
                        VALUES (?, ?, ?, ?, 0, 'active')
                        """,
                        (user_id, subject_id, next_day, session_date),
                    )
                    sess_row = conn.execute(
                        "SELECT id FROM daily_sessions WHERE user_id = ? AND subject_id = ? AND day_number = ?",
                        (user_id, subject_id, next_day),
                    ).fetchone()
                    sess_id = sess_row["id"] if sess_row else sess_cur.lastrowid

                    for item in ai_items:
                        cur_q = conn.execute(
                            """
                            INSERT INTO questions (
                                next_review_date, user_id, subject_id, chunk_id, session_id,
                                question, options_json, correct_index, explanation,
                                flashcard_front, flashcard_back, source_excerpt, gen_source, bloom, origin, dang
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'trac_nghiem')
                            """,
                            (
                                clock.today_str(), user_id,
                                subject_id,
                                item.get("chunk_id"),
                                sess_id,
                                item["question"],
                                json.dumps(item["options"], ensure_ascii=False),
                                item["correct_index"],
                                item["explanation"],
                                item["flashcard_front"],
                                item["flashcard_back"],
                                item.get("source_excerpt", ""),
                                gen_source,
                                item.get("bloom"),
                                question_origin(gen_source),
                            ),
                        )
                        conn.execute(
                            "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'question', ?, 'create')",
                            (user_id, str(cur_q.lastrowid)),
                        )
                        existing_q_texts.append(item["question"])

                    conn.execute(
                        "UPDATE daily_sessions SET total_questions = total_questions + ? WHERE id = ?",
                        (len(ai_items), sess_id),
                    )
                    conn.execute(
                        "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'session', ?, 'update')",
                        (user_id, str(sess_id)),
                    )

                    if ai_err is None:
                        conn.execute(
                            """
                            INSERT INTO generation_usage (user_id, usage_date, generated_count)
                            VALUES (?, ?, ?)
                            ON CONFLICT(user_id, usage_date) DO UPDATE SET
                                generated_count = generation_usage.generated_count + excluded.generated_count
                            """,
                            (user_id, today_str, len(ai_items)),
                        )

                sessions_created += 1
                total_prefetched += len(ai_items)
                remaining_daily -= len(ai_items)
                remaining_total -= len(ai_items)

    cum_questions = prev_questions + total_prefetched
    cum_sessions = prev_sessions + sessions_created
    result_data: dict[str, Any] = {
        "days_ahead": days_ahead_total,
        "sessions_created": cum_sessions,
        "questions_count": cum_questions,
    }
    if warnings:
        result_data["warnings"] = warnings

    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            UPDATE jobs
            SET status = 'ready', progress = 1.0, next_run_at = NULL,
                error_code = NULL, error_detail = NULL,
                result_json = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (json.dumps(result_data, ensure_ascii=False), job_id),
        )
        conn.execute(
            "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'job', ?, 'update')",
            (user_id, job_id),
        )


async def process_next_job() -> bool:
    """Tìm và xử lý 1 job kế tiếp đang sẵn sàng chạy, tuyệt đối tôn trọng next_run_at."""
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT id FROM jobs
            WHERE status = 'received'
              AND (next_run_at IS NULL OR next_run_at <= datetime('now'))
            ORDER BY created_at ASC
            LIMIT 1
            """
        ).fetchone()

    if not row:
        return False

    return await execute_job(row["id"])


class BackgroundWorker:
    """Worker nền chạy bên trong tiến trình FastAPI quản lý hàng đợi Jobs và Cleanup định kỳ."""

    def __init__(self) -> None:
        self._lock: asyncio.Lock | None = None
        self._stop_event: asyncio.Event | None = None
        self._wake_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._last_cleanup_ts: float = 0.0

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        # Khởi tạo Lock và Event gắn với event loop hiện tại của tiến trình
        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._wake_event = asyncio.Event()
        self._loop = asyncio.get_running_loop()
        self._task = asyncio.create_task(self._worker_loop())
        logger.info("BackgroundWorker đã khởi động.")

    def wake(self) -> None:
        loop, event = self._loop, self._wake_event
        if loop is None or event is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(event.set)
        except RuntimeError:
            # The loop can close between the check and scheduling.
            if not loop.is_closed():
                raise

    async def stop(self) -> None:
        if self._stop_event:
            self._stop_event.set()
        if self._wake_event:
            self._wake_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = None
        self._stop_event = None
        self._wake_event = None
        self._loop = None
        self._lock = None
        logger.info("BackgroundWorker đã dừng an toàn.")

    async def _worker_loop(self) -> None:
        while self._stop_event and not self._stop_event.is_set():
            # 1. Kiểm tra cleanup định kỳ 24h
            now = time.time()
            if now - self._last_cleanup_ts >= CLEANUP_INTERVAL_SECONDS:
                try:
                    stats = run_cleanup()
                    self._last_cleanup_ts = now
                    logger.info("Cleanup định kỳ 24h hoàn tất: %s", stats)
                except Exception as err:
                    logger.warning("Lỗi trong quá trình cleanup định kỳ: %s", err)

            # 2. Xử lý tối đa 1 job sinh AI tại một thời điểm
            handled = False
            try:
                if self._lock:
                    async with self._lock:
                        handled = await process_next_job()
                else:
                    handled = await process_next_job()
            except Exception as err:
                logger.error("Lỗi worker xử lý job: %s", err)
                handled = False

            if not handled:
                try:
                    if self._wake_event is not None:
                        try:
                            await asyncio.wait_for(self._wake_event.wait(), timeout=0.5)
                        except TimeoutError:
                            pass
                        self._wake_event.clear()
                    else:
                        await asyncio.sleep(0.5)
                except asyncio.CancelledError:
                    break


# Khởi tạo singleton worker
worker = BackgroundWorker()
