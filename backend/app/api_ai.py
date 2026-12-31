"""Optional AI configuration and prefetch endpoints, mounted only when config.AI_ENABLED is true."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .ai_config import encrypt_secret, format_ai_config_response, get_active_ai_config
from .ai_service import test_ai_connection
from .auth import get_current_user
from .database import db_session
from .jobs import create_job_record, find_prefetch_blocking_failed_job
from .models import AiConfigTestRequest, AiConfigUpdate, PrefetchRequest

router = APIRouter(tags=["ai"])


@router.get("/api/ai-config")
def get_ai_config_endpoint(current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        cfg = get_active_ai_config(conn, user_id)
        return format_ai_config_response(cfg)


@router.put("/api/ai-config")
def update_ai_config_endpoint(payload: AiConfigUpdate, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        existing = conn.execute(
            "SELECT * FROM ai_config WHERE user_id = ?", (user_id,)
        ).fetchone()

        enc_key = existing["encrypted_key"] if existing else None
        if payload.clear_key or payload.api_key == "":
            enc_key = None
        elif payload.api_key:
            enc_key = encrypt_secret(payload.api_key.strip())

        model_val = payload.model.strip() if payload.model else (existing["model"] if existing else None)
        base_url_val = payload.base_url.strip() if payload.base_url else (existing["base_url"] if existing else None)

        conn.execute(
            """
            INSERT INTO ai_config (user_id, provider, model, base_url, encrypted_key, updated_at)
            VALUES (?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(user_id) DO UPDATE SET
                provider = excluded.provider,
                model = excluded.model,
                base_url = excluded.base_url,
                encrypted_key = excluded.encrypted_key,
                updated_at = excluded.updated_at
            """,
            (user_id, payload.provider, model_val, base_url_val, enc_key),
        )
        cfg = get_active_ai_config(conn, user_id)
        return format_ai_config_response(cfg)


@router.post("/api/ai-config/test")
async def test_ai_config_endpoint(payload: AiConfigTestRequest, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        cfg = get_active_ai_config(conn, user_id)
    provider = payload.provider or cfg.get("provider", "offline")
    model = payload.model or cfg.get("model")
    base_url = payload.base_url or cfg.get("base_url")
    api_key = payload.api_key if payload.api_key is not None else cfg.get("api_key")
    return await test_ai_connection(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key=api_key,
        user_id=user_id,
    )


@router.post("/api/subjects/{subject_id}/prefetch", status_code=202)
@router.post("/subjects/{subject_id}/prefetch", status_code=202)
def prefetch_sessions(
    subject_id: int,
    payload: Optional[PrefetchRequest] = None,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    days_ahead = payload.days_ahead if payload else 1
    if days_ahead < 1 or days_ahead > 7:
        raise HTTPException(
            status_code=422,
            detail={"detail": "days_ahead phải từ 1 đến 7.", "code": "INVALID_DAYS_AHEAD"},
        )

    with db_session() as conn:
        subj = conn.execute(
            "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()
        if not subj:
            raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")
        blocked_job = find_prefetch_blocking_failed_job(conn, user_id, subject_id)
        if blocked_job is not None:
            return JSONResponse(status_code=202, content=blocked_job)

    job_id, status, _ = create_job_record(
        user_id=user_id,
        subject_id=subject_id,
        job_type="prefetch",
        filename=f"prefetch_{days_ahead}",
        stored_path=str(days_ahead),
        upload_id=str(uuid.uuid4()),
    )
    return JSONResponse(
        status_code=202,
        content={"job_id": job_id, "status": "received"},
    )
