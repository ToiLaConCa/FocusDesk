import hashlib
import json
import os
import sqlite3
import uuid
from collections.abc import Iterable, Mapping
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any, List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import clock, config, progress_page
from .logic.qgen import generate_offline_questions
if config.DESKTOP:
    from . import api_desktop
    from .pin_lock import PinError, PinGuard
if config.AI_ENABLED:
    from . import api_ai
    from .ai_config import get_active_ai_config
    from .ai_service import generate_questions_from_chunks
from .logic.daily import (
    LESSON_SIZE_BY_MOOD,
    lesson_sizes,
    select_chunks_round_robin,
    select_daily_questions,
    select_reopen_questions,
)
from .logic.daylock import check_day_access, check_session_id_unlocked, is_session_completed
from .logic.exp import load_game_config
from .logic.organize import DEFAULT_CHAPTER, resolve_chapter
from .logic.question_kinds import ASKED_KINDS, BY_HAND, BY_RULES
from .logic.practice import one_per_idea
from .logic.qvalidate import dedupe_questions
from .logic.rail import day_stars
from .answer_log import REMEMBERED_IDS, RIGHT_ON_DAY, count_first_answers, lessons_by_date, sessions_answered_on
from .answering import QuestionNotFoundError, SessionNotFoundError, record_answer
from .auth import (
    AuthError,
    check_brute_force,
    clear_failed_logins,
    generate_token,
    get_client_ip,
    get_current_user,
    get_token_expiration,
    hash_password,
    hash_token,
    record_failed_login,
    validate_password_length,
    verify_password,
)
from . import clock, config, progress_page
from .config import (
    BASE_DIR,
    DAILY_GEN_LIMIT,
    QUESTIONS_PER_SESSION,
    UPLOAD_DIR,
    MAX_SUBJECTS_PER_USER,
    MAX_FILES_PER_SUBJECT,
    MAX_UPLOAD_MB_PER_USER,
    MAX_QUESTIONS_PER_USER,
)
from .database import db_session, init_db, question_origin
from .jobs import (
    create_job_record,
    execute_job,
    find_existing_job_or_doc,
    get_job_by_id,
    get_jobs,
    recover_unfinished_jobs,
    retry_job_by_id,
    worker,
)
from .models import (
    AnswerSubmit,
    AuthLoginRequest,
    AuthSetupRequest,
    ChangePasswordRequest,
    GenerateSessionRequest,
    MoodSubmit,
    NoteCreate,
    NoteUpdate,
    PrimaryDeviceRequest,
    QuestionReport,
    SessionStartRequest,
    SettingsUpdate,
    SubjectCreate,
    SyncPushRequest,
)
from .parser import (
    ParserError,
    chunk_text,
    extract_text_from_file,
    parse_document,
    stored_name,
    stream_read_and_validate,
)
from .api_boss import (
    create_or_resume_boss_battle,
    get_boss_status,
    router as boss_router,
)
from .api_documents import router as documents_router
from .api_game import get_user_streak, router as game_router, study_days_by_subject, subject_days
from .api_practice import (
    OptionalQueryInt,
    get_practice_set as _practice_get_set,
    router as practice_router,
)
from .api_photo import router as photo_router
from .api_questions import router as questions_router
from .api_review import router as review_router
from .api_stats import router as stats_router
from .sync import pull_changes, push_events, record_change


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if config.DESKTOP:
        api_desktop.refuse_accounts()
    recover_unfinished_jobs()
    worker.start()
    yield
    await worker.stop()


app = FastAPI(title="FocusDesk API (user-0)", version="1.0.0", lifespan=lifespan)
app.include_router(game_router)


def _load_question_chapters(conn, user_id: str, question_ids: list[int]) -> dict[int, str]:
    """Load resolved chapter names for question IDs scoped to user_id."""
    if not question_ids:
        return {}
    rows = conn.execute(
        """
        SELECT q.id, c.chapter AS chunk_chapter
        FROM questions q
        LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
        WHERE q.user_id = ? AND q.id IN (SELECT CAST(value AS INTEGER) FROM json_each(?))
        """,
        (user_id, json.dumps(question_ids)),
    ).fetchall()
    return {int(r["id"]): resolve_chapter(r["chunk_chapter"]) for r in rows}


def _fetch_question_with_chapter(conn, question_id: int, user_id: str):
    """Fetch a single user-owned question joined with its chunk chapter and document filename."""
    return conn.execute(
        """
        SELECT q.*, c.chapter AS chunk_chapter, d.filename AS source_file
        FROM questions q
        LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
        LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
        WHERE q.id = ? AND q.user_id = ?
        """,
        (question_id, user_id),
    ).fetchone()


@app.get("/api/practice", tags=["practice"])
def get_practice_set(
    current_user: Annotated[dict, Depends(get_current_user)],
    subject_id: OptionalQueryInt = None,
    size: OptionalQueryInt = None,
    phan_ids: Annotated[str | None, Query(pattern=r"^\d+(,\d+)*$", max_length=5000)] = None,
):
    """Delegate practice selection and enrich questions with resolved chapter."""
    result = _practice_get_set(current_user=current_user, subject_id=subject_id, size=size, phan_ids=phan_ids)
    questions = result.get("questions") or []
    if questions:
        q_ids = [int(q["id"]) for q in questions]
        with db_session() as conn:
            chapters = _load_question_chapters(conn, current_user["id"], q_ids)
        for q in questions:
            q["chapter"] = chapters.get(int(q["id"]), DEFAULT_CHAPTER)
    return result


app.include_router(practice_router)
app.include_router(questions_router)
app.include_router(stats_router)
app.include_router(review_router)
app.include_router(boss_router)
app.include_router(documents_router)
app.include_router(photo_router)
if config.DESKTOP:
    app.include_router(api_desktop.router)
if config.AI_ENABLED:
    app.include_router(api_ai.router)

MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB


@app.exception_handler(AuthError)
async def auth_error_handler(request: Request, exc: AuthError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail_msg, "code": exc.code},
    )


@app.exception_handler(ParserError)
async def parser_error_handler(request: Request, exc: ParserError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "code": exc.code},
    )


_ANSWER_ERRORS = {
    "confidence": ("INVALID_CONFIDENCE", "Mức độ chắc chắn không hợp lệ."),
    "dont_know": ("INVALID_DONT_KNOW", "Lựa chọn “Không biết” phải là đúng hoặc sai."),
    "quality": ("INVALID_QUALITY", "Mức đánh giá thẻ phải là 1, 3, 4 hoặc 5."),
    "response_ms": ("INVALID_RESPONSE_MS", "Thời gian trả lời phải là số nguyên từ 0 đến 3.600.000 mili giây."),
    "mode": ("INVALID_MODE", "Chế độ trả lời không hợp lệ."),
}


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    if request.scope.get("endpoint") is submit_answer:
        for error in exc.errors():
            loc = error["loc"]
            if len(loc) == 2 and loc[0] == "body" and loc[1] in _ANSWER_ERRORS:
                code, detail = _ANSWER_ERRORS[loc[1]]
                return JSONResponse(status_code=422, content={"detail": detail, "code": code})
        return JSONResponse(status_code=422, content={"detail": "Dữ liệu trả lời không hợp lệ.", "code": "INVALID_PAYLOAD"})
    if request.scope.get("endpoint") in (get_boss_status, create_or_resume_boss_battle):
        return JSONResponse(status_code=422, content={"detail": "Dữ liệu trận boss không hợp lệ.", "code": "INVALID_PAYLOAD"})
    # FastAPI's own answer repeats what was sent, passwords and API keys included.
    return JSONResponse(status_code=422, content={"detail": "Dữ liệu gửi lên bị thiếu, sai kiểu hoặc quá dài.", "code": "INVALID_PAYLOAD"})


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "code" in exc.detail:
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    code = "NOT_FOUND" if exc.status_code == 404 else ("UNAUTHORIZED" if exc.status_code == 401 else "ERROR")
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": str(exc.detail), "code": code},
    )


def _is_maintenance_mode() -> bool:
    return os.getenv("FOCUSDESK_MAINTENANCE", "").strip().lower() in ("1", "true", "yes", "on")


class MaintenanceMiddleware:
    """Return 503 MAINTENANCE for mutating requests before auth, validation, or DB writes."""

    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if (
            scope.get("type") == "http"
            and scope.get("method", "").upper() in ("POST", "PUT", "DELETE")
            and _is_maintenance_mode()
        ):
            resp = JSONResponse(
                status_code=503,
                content={
                    "detail": "Hệ thống đang bảo trì nâng cấp (503), vui lòng thử lại sau.",
                    "code": "MAINTENANCE",
                },
                headers={"Retry-After": "30"},
            )
            await resp(scope, receive, send)
            return
        await self.asgi_app(scope, receive, send)


app.add_middleware(MaintenanceMiddleware)

allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "").strip()
if allowed_origins_env:
    allowed_origins = [o.strip() for o in allowed_origins_env.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

FRONTEND_DIR = BASE_DIR / "frontend"


def _today_str() -> str:
    return clock.today_str()


def _get_settings(conn, user_id: str):
    row = conn.execute(
        "SELECT * FROM user_settings WHERE user_id = ?", (user_id,)
    ).fetchone()
    if not row:
        conn.execute(
            """
            INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session)
            VALUES (?, ?, ?)
            """,
            (user_id, DAILY_GEN_LIMIT, QUESTIONS_PER_SESSION),
        )
        row = conn.execute(
            "SELECT * FROM user_settings WHERE user_id = ?", (user_id,)
        ).fetchone()
    return dict(row)


def _get_today_generated(conn, user_id: str) -> int:
    row = conn.execute(
        "SELECT generated_count FROM generation_usage WHERE user_id = ? AND usage_date = ?",
        (user_id, _today_str()),
    ).fetchone()
    return int(row["generated_count"]) if row else 0


def _increment_today_generated(conn, delta: int, user_id: str):
    if delta <= 0:
        return
    conn.execute(
        """
        INSERT INTO generation_usage (user_id, usage_date, generated_count)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, usage_date)
        DO UPDATE SET generated_count = generated_count + excluded.generated_count
        """,
        (user_id, _today_str(), delta),
    )


def _compute_streak(conn, user_id: str) -> int:
    return get_user_streak(conn, user_id)


@app.get("/api/health")
def get_health():
    has_account = False
    try:
        with db_session() as conn:
            has_account = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
    except sqlite3.OperationalError:
        has_account = False
    return {"ok": True, "version": "1.0.0", "has_account": has_account, **({"desktop": True} if config.DESKTOP else {})}


def _parse_device_uuid(raw: object) -> str:
    if not isinstance(raw, str):
        raise HTTPException(status_code=422, detail={"detail": "Mã thiết bị không hợp lệ.", "code": "INVALID_DEVICE_ID"})
    cleaned = raw.strip()
    if len(cleaned) != 36:
        raise HTTPException(status_code=422, detail={"detail": "Mã thiết bị không hợp lệ.", "code": "INVALID_DEVICE_ID"})
    try:
        parsed = uuid.UUID(cleaned)
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=422, detail={"detail": "Mã thiết bị không hợp lệ.", "code": "INVALID_DEVICE_ID"})
    normalized = str(parsed)
    if normalized != cleaned.lower():
        raise HTTPException(status_code=422, detail={"detail": "Mã thiết bị không hợp lệ.", "code": "INVALID_DEVICE_ID"})
    return normalized


@app.post("/api/auth/primary-device")
def auth_primary_device(
    payload: PrimaryDeviceRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    device_id = _parse_device_uuid(payload.device_id)
    user_id = current_user["id"]
    username = current_user["username"]
    client_ip = get_client_ip(request)

    with db_session(mode="immediate") as conn:
        settings = _get_settings(conn, user_id)
        current_primary = settings.get("primary_device_id")

        if current_primary is None:
            cur = conn.execute(
                """
                UPDATE user_settings
                SET primary_device_id = ?
                WHERE user_id = ? AND primary_device_id IS NULL
                """,
                (device_id, user_id),
            )
            if cur.rowcount == 1:
                return {"primary": True}
            settings = _get_settings(conn, user_id)
            current_primary = settings.get("primary_device_id")

        if current_primary is not None and current_primary.lower() == device_id:
            return {"primary": True}

        if payload.password is None:
            return {"primary": False}

        check_brute_force(client_ip, username)
        user_row = conn.execute(
            "SELECT password_hash FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not user_row or not verify_password(user_row["password_hash"], payload.password):
            record_failed_login(client_ip, username)
            raise AuthError(
                status_code=403,
                code="WRONG_PASSWORD",
                detail="Mật khẩu không chính xác.",
            )

        clear_failed_logins(client_ip, username)
        conn.execute(
            "UPDATE user_settings SET primary_device_id = ? WHERE user_id = ?",
            (device_id, user_id),
        )
        return {"primary": True}


@app.post("/api/auth/setup")
def auth_setup(payload: AuthSetupRequest):
    validate_password_length(payload.password)
    with db_session() as conn:
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count > 0:
            raise AuthError(status_code=409, code="ALREADY_SETUP", detail="Hệ thống đã được thiết lập tài khoản")

        user_id = "user-0"
        username = payload.username.strip()
        pw_hash = hash_password(payload.password)
        conn.execute(
            """
            INSERT INTO users (id, username, password_hash, created_at)
            VALUES (?, ?, ?, datetime('now'))
            """,
            (user_id, username, pw_hash),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session)
            VALUES (?, ?, ?)
            """,
            (user_id, DAILY_GEN_LIMIT, QUESTIONS_PER_SESSION),
        )

        token = generate_token()
        token_hash_val = hash_token(token)
        token_id = str(uuid.uuid4())
        expires_at = get_token_expiration()

        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, ?, datetime('now'), ?, 0)
            """,
            (token_id, user_id, token_hash_val, "Chủ máy", expires_at),
        )

        return {
            "token": token,
            "expires_at": expires_at,
            "user": {"id": user_id, "username": username},
        }


@app.post("/api/auth/login")
def auth_login(payload: AuthLoginRequest, request: Request):
    client_ip = get_client_ip(request)
    username = payload.username.strip()
    check_brute_force(client_ip, username)

    with db_session() as conn:
        user = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()

        if not user or not verify_password(user["password_hash"], payload.password):
            record_failed_login(client_ip, username)
            raise AuthError(
                status_code=401,
                code="INVALID_CREDENTIALS",
                detail="Tên đăng nhập hoặc mật khẩu không chính xác",
            )

        clear_failed_logins(client_ip, username)

        token = generate_token()
        token_hash_val = hash_token(token)
        token_id = str(uuid.uuid4())
        expires_at = get_token_expiration()

        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, ?, datetime('now'), ?, 0)
            """,
            (token_id, user["id"], token_hash_val, payload.device_name, expires_at),
        )

        return {
            "token": token,
            "expires_at": expires_at,
            "user": {"id": user["id"], "username": user["username"]},
        }


@app.post("/api/auth/logout")
def auth_logout(current_user: dict = Depends(get_current_user)):
    with db_session() as conn:
        conn.execute(
            "UPDATE auth_tokens SET revoked = 1 WHERE id = ?",
            (current_user["token_id"],),
        )
    return {"ok": True}


@app.get("/api/auth/me")
def auth_me(current_user: dict = Depends(get_current_user)):
    return {
        "user": {
            "id": current_user["id"],
            "username": current_user["username"],
        }
    }


@app.post("/api/auth/change-password")
def auth_change_password(payload: ChangePasswordRequest, current_user: dict = Depends(get_current_user)):
    validate_password_length(payload.new)
    with db_session() as conn:
        user = conn.execute(
            "SELECT password_hash FROM users WHERE id = ?",
            (current_user["id"],),
        ).fetchone()

        if not user or not verify_password(user["password_hash"], payload.old):
            raise AuthError(
                status_code=401,
                code="INVALID_CREDENTIALS",
                detail="Tên đăng nhập hoặc mật khẩu không chính xác",
            )

        if payload.new == payload.old:
            raise AuthError(status_code=400, code="INVALID_PASSWORD", detail="Mật khẩu mới phải khác mật khẩu hiện tại.")

        new_hash = hash_password(payload.new)
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (new_hash, current_user["id"]),
        )
        conn.execute(
            "UPDATE auth_tokens SET revoked = 1 WHERE user_id = ? AND id != ?",
            (current_user["id"], current_user["token_id"]),
        )

        return {"ok": True}


@app.get("/api/auth/devices")
def auth_list_devices(current_user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT id, device_name, created_at, expires_at, revoked
            FROM auth_tokens
            WHERE user_id = ? AND revoked = 0
            ORDER BY created_at DESC
            """,
            (current_user["id"],),
        ).fetchall()

        return [
            {
                "id": r["id"],
                "device_name": r["device_name"],
                "created_at": r["created_at"],
                "expires_at": r["expires_at"],
                "is_current": (r["id"] == current_user["token_id"]),
            }
            for r in rows
        ]


@app.delete("/api/auth/devices/{device_id}")
def auth_revoke_device(device_id: str, current_user: dict = Depends(get_current_user)):
    with db_session() as conn:
        row = conn.execute(
            "SELECT id FROM auth_tokens WHERE id = ? AND user_id = ?",
            (device_id, current_user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị.")

        conn.execute(
            "UPDATE auth_tokens SET revoked = 1 WHERE id = ? AND user_id = ?",
            (device_id, current_user["id"]),
        )
        return {"ok": True}


@app.post("/api/greeting")
def claim_greeting(current_user: dict = Depends(get_current_user)):
    """True for the first asking of the day only: the app opens on another port every time, so the browser cannot remember it (C34)."""
    user_id, today = current_user["id"], _today_str()
    with db_session(mode="immediate") as conn:
        _get_settings(conn, user_id)
        first = conn.execute(
            "UPDATE user_settings SET greeted_on = ? WHERE user_id = ? AND greeted_on IS NOT ?", (today, user_id, today)
        ).rowcount
    return {"show": bool(first), "date": today}


@app.post("/api/mood")
@app.post("/mood", include_in_schema=False)
def set_mood(payload: MoodSubmit, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    today = _today_str()
    now = clock.now().isoformat()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO mood_logs (user_id, mood, date, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, date) DO UPDATE SET mood = excluded.mood, created_at = excluded.created_at
            """,
            (user_id, payload.mood, today, now),
        )
    return {"ok": True, "mood": payload.mood, "date": today}


def _daily_plan(conn, user_id: str, today: str, quota: int) -> dict:
    """Preview sessions without generating questions or consuming quota."""
    sessions: dict[str, int] = {}
    before: dict[str, int] = {}  # of those: how many questions an earlier day already counted
    unfinished: dict[int, dict] = {}
    answered_today = sessions_answered_on(conn, user_id, today)
    for row in conn.execute(
        """
        SELECT id, subject_id, day_number, session_date, total_questions,
               completed_questions, status, created_at,
               -- Reviewing a day finished earlier is not today's progress.
               status = 'completed' AND COALESCE(substr(completed_at, 1, 10), '') < ? AS finished_earlier
        FROM daily_sessions WHERE user_id = ? ORDER BY day_number
        """,
        (today, user_id),
    ):
        if row["session_date"] == today or (row["id"] in answered_today and not row["finished_earlier"]):
            sessions[str(row["id"])] = row["total_questions"]
            earlier, on_day = count_first_answers(conn, user_id, row["id"], today)
            if row["session_date"] != today:  # The log may not hold every old answer.
                earlier = row["completed_questions"] - on_day
            if earlier > 0:
                before[str(row["id"])] = earlier
        if row["status"] != "completed":
            unfinished.setdefault(row["subject_id"], dict(row))
    if sessions:
        return {"sessions": sessions, "before": before, "by_subject": {}}

    normal_size = _get_settings(conn, user_id)["lesson_size"]
    used = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = ?", (user_id,)).fetchone()[0]
    capacity = _question_limit() - used
    available = max(0, min(quota, capacity))
    # The client lacks study-log membership and account capacity. Fetch only
    # selection metadata here, without reading every question's text and options.
    candidates: dict[int, list[dict]] = {
        row["subject_id"]: []
        for row in conn.execute("SELECT DISTINCT subject_id FROM chunks WHERE user_id = ?", (user_id,))
    }
    for row in conn.execute(
        """
        SELECT q.id, q.subject_id, q.session_id, q.next_review_date, q.wrong_count,
               q.last_result, q.repetitions, q.created_at, q.origin, c.chapter AS chunk_chapter,
               CASE WHEN q.origin = 'luat' THEN q.source_excerpt END AS source_excerpt,
               q.id IN (SELECT question_id FROM study_logs WHERE user_id = ?) AS has_study_log,
               """ + RIGHT_ON_DAY + """ AS right_today
        FROM questions q
        LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
        WHERE q.user_id = ? AND (q.is_reported = 0 OR q.is_reported IS NULL)
            AND q.dang IN """ + ASKED_KINDS + """
        """,
        (user_id, today, user_id),
    ):
        if row["subject_id"] in candidates:
            candidates[row["subject_id"]].append(dict(row))

    plans = {}
    for sid, questions in candidates.items():
        plan = {}
        current = unfinished.get(sid)
        if current:
            # What can still be asked: the questions answered so far belong to the days they were answered on.
            reopened = select_reopen_questions(
                questions, session_id=current["id"], total_questions=current["total_questions"],
                completed_questions=current["completed_questions"], today=today,
                answered_since_ids=_load_answered_since_session(conn, user_id, sid, current),
            )
            plan = dict.fromkeys(LESSON_SIZE_BY_MOOD, max(0, reopened.adjusted_total - int(current["completed_questions"] or 0)))
        else:
            to_make = 0 if _has_own_questions(questions) else available
            for mood in LESSON_SIZE_BY_MOOD:
                selection = select_daily_questions(questions, mood=mood, today=today, bank_only_new=True, normal_size=normal_size)
                size = len(selection.due) + len(selection.new) + min(selection.shortfall, to_make)
                size += min(len(selection.wrong), max(0, selection.size - size))
                plan[mood] = size
        plans[str(sid)] = plan
    return {"sessions": {}, "before": {}, "by_subject": plans}


def _question_limit() -> int:
    return MAX_QUESTIONS_PER_USER if MAX_QUESTIONS_PER_USER != 20000 else config.MAX_QUESTIONS_PER_USER


@app.get("/api/bootstrap")
def get_bootstrap(current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        settings = _get_settings(conn, user_id)
        today = _today_str()
        gen_today = _get_today_generated(conn, user_id)
        studied_today = conn.execute(
            "SELECT COUNT(*) AS c FROM study_logs WHERE user_id = ? AND study_date = ?",
            (user_id, today),
        ).fetchone()["c"]
        subject_count = conn.execute(
            "SELECT COUNT(*) AS c FROM subjects WHERE user_id = ?",
            (user_id,),
        ).fetchone()["c"]

        mood_row = conn.execute(
            "SELECT mood FROM mood_logs WHERE user_id = ? AND date = ?",
            (user_id, today),
        ).fetchone()
        today_mood = mood_row["mood"] if mood_row else None

        return {
            "user_id": user_id,
            "today": today,
            "streak": _compute_streak(conn, user_id),
            "studied_today_count": studied_today,
            "daily_gen_used": gen_today,
            "daily_gen_limit": settings["daily_gen_limit"],
            "questions_per_session": settings["questions_per_session"],
            "ask_confidence": settings["ask_confidence"],
            "lesson_size": settings["lesson_size"],
            "lesson_sizes": lesson_sizes(settings["lesson_size"]),
            **{name: settings[name] for name in ("sound_on", "sound_volume", "music_on", "music_volume")},
            "subject_count": subject_count,
            "today_mood": today_mood,
            "daily_plan": _daily_plan(conn, user_id, today, settings["daily_gen_limit"] - gen_today),
        }


@app.put("/api/settings")
def update_settings(payload: SettingsUpdate, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        current = _get_settings(conn, user_id)
        new = {**current, **payload.model_dump(exclude_none=True), "user_id": user_id}
        conn.execute(
            """
            UPDATE user_settings
            SET daily_gen_limit = :daily_gen_limit, questions_per_session = :questions_per_session,
                lesson_size = :lesson_size, sound_on = :sound_on, sound_volume = :sound_volume, music_on = :music_on, music_volume = :music_volume
            WHERE user_id = :user_id
            """,
            new,
        )
        return _get_settings(conn, user_id)


@app.get("/api/subjects")
def list_subjects(current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT s.*,
                (SELECT COUNT(*) FROM documents d WHERE d.subject_id = s.id) AS doc_count,
                (SELECT COUNT(*) FROM chunks c WHERE c.subject_id = s.id) AS chunk_count,
                (SELECT COUNT(*) FROM chunks c WHERE c.subject_id = s.id AND c.times_used > 0) AS chunks_covered,
                (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id AND q.dang IN """ + ASKED_KINDS + """ AND (q.is_reported = 0 OR q.is_reported IS NULL)) AS question_count,
                (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id AND q.dang IN """ + ASKED_KINDS + """ AND q.repetitions > 0 AND (q.is_reported = 0 OR q.is_reported IS NULL)) AS remembering_count,
                (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id AND q.dang IN """ + ASKED_KINDS + """ AND q.repetitions >= 3 AND q.id IN """ + REMEMBERED_IDS + """ AND (q.is_reported = 0 OR q.is_reported IS NULL)) AS mastered_count,
                (SELECT COUNT(*) FROM daily_sessions ds WHERE ds.subject_id = s.id AND ds.status = 'completed') AS completed_days,
                (SELECT COALESCE(MAX(day_number), -1) FROM daily_sessions ds WHERE ds.subject_id = s.id) AS latest_day
            FROM subjects s
            WHERE s.user_id = ?
            ORDER BY s.created_at ASC
            """,
            (user_id, user_id),
        ).fetchall()
        study_days = study_days_by_subject(conn, user_id)
        return [
            {**dict(r), "study_days": days, "last_study_day": last}
            for r in rows
            for days, last in [study_days.get(r["id"], (0, None))]
        ]


@app.post("/api/subjects")
def create_subject(payload: SubjectCreate, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        subj_count = conn.execute("SELECT COUNT(*) FROM subjects WHERE user_id = ?", (user_id,)).fetchone()[0]
        if subj_count >= MAX_SUBJECTS_PER_USER:
            raise HTTPException(
                status_code=409,
                detail={
                    "detail": f"Đã đạt giới hạn tối đa {MAX_SUBJECTS_PER_USER} môn học cho mỗi tài khoản.",
                    "code": "QUOTA_EXCEEDED",
                    "limit": MAX_SUBJECTS_PER_USER,
                    "used": subj_count,
                },
            )
        cur = conn.execute(
            """
            INSERT INTO subjects (user_id, name, description, icon, color)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, payload.name.strip(), payload.description.strip(), payload.icon, payload.color),
        )
        subject_id = cur.lastrowid
        record_change(conn, user_id, "subject", subject_id, "create")
        row = conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        return dict(row)


@app.delete("/api/subjects/{subject_id}")
def delete_subject(subject_id: int, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        row = conn.execute(
            "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")
        docs = conn.execute("SELECT stored_path FROM documents WHERE subject_id = ?", (subject_id,)).fetchall()
        for d in docs:
            p = Path(d["stored_path"])
            if p.exists():
                p.unlink(missing_ok=True)
        won_battles = conn.execute(
            """
            SELECT id, finished_on, bonus_exp
            FROM boss_battles
            WHERE subject_id = ? AND user_id = ? AND COALESCE(bonus_exp, 0) > 0
            """,
            (subject_id, user_id),
        ).fetchall()
        today_fallback = _today_str()
        for b in won_battles:
            conn.execute(
                """
                INSERT OR IGNORE INTO activity_log (
                    event_id, user_id, subject_id, kind, is_correct, local_date, local_hour, amount
                )
                VALUES (?, ?, ?, 'boss_bonus', 1, ?, NULL, ?)
                """,
                (
                    f"boss_bonus:{b['id']}",
                    user_id,
                    subject_id,
                    b["finished_on"] or today_fallback,
                    int(b["bonus_exp"]),
                ),
            )
        conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        record_change(conn, user_id, "subject", subject_id, "delete")
        return {"ok": True}


@app.get("/api/subjects/{subject_id}/documents")
def list_documents(subject_id: int, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, file_type, char_count, chunk_count, uploaded_at,
                   (SELECT COUNT(*) FROM questions q LEFT JOIN phan p ON p.id = q.phan_id LEFT JOIN chunks c ON c.id = q.chunk_id
                    WHERE COALESCE(p.document_id, c.document_id) = documents.id AND COALESCE(q.is_reported, 0) = 0) AS question_count
            FROM documents
            WHERE subject_id = ? AND user_id = ?
            ORDER BY uploaded_at DESC
            """,
            (subject_id, user_id),
        ).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/uploads", status_code=202)
@app.post("/uploads", status_code=202)
async def upload_file_async(
    file: UploadFile = File(...),
    subject_id: int = Form(...),
    upload_id: str = Form(...),
    sha256: str = Form(...),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    with db_session() as conn:
        subj = conn.execute(
            "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()
        if not subj:
            raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")

        # Idempotency check: cùng upload_id hoặc cùng sha256 trong cùng môn -> trả job cũ, không trừ quota
        existing_job = find_existing_job_or_doc(user_id, subject_id, upload_id, sha256)
        if existing_job:
            return JSONResponse(
                status_code=202,
                content={"job_id": existing_job["id"], "status": existing_job["status"]},
            )

        doc_count = conn.execute(
            "SELECT COUNT(*) FROM documents WHERE subject_id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()[0]
        if doc_count >= MAX_FILES_PER_SUBJECT:
            raise HTTPException(
                status_code=409,
                detail={
                    "detail": f"Đã đạt giới hạn tối đa {MAX_FILES_PER_SUBJECT} file cho môn học này.",
                    "code": "QUOTA_EXCEEDED",
                    "limit": MAX_FILES_PER_SUBJECT,
                    "used": doc_count,
                },
            )

        user_dir = UPLOAD_DIR / user_id
        current_storage = sum(f.stat().st_size for f in user_dir.rglob("*") if f.is_file()) if user_dir.exists() else 0
        max_storage_bytes = MAX_UPLOAD_MB_PER_USER * 1024 * 1024
        if current_storage >= max_storage_bytes:
            raise HTTPException(
                status_code=409,
                detail={
                    "detail": f"Vượt quá giới hạn dung lượng lưu trữ {MAX_UPLOAD_MB_PER_USER}MB cho tài khoản.",
                    "code": "QUOTA_EXCEEDED",
                    "limit": max_storage_bytes,
                    "used": current_storage,
                },
            )

    orig_name = file.filename or "document.txt"
    ext = Path(orig_name).suffix.lower().lstrip(".")
    if ext not in ("pdf", "md", "markdown", "txt", "docx", "pptx"):
        raise ParserError(
            code="UNSUPPORTED_TYPE",
            detail="Chỉ hỗ trợ file PDF, Markdown (.md), TXT, Word (.docx) hoặc PowerPoint (.pptx).",
            status_code=400,
        )

    content_bytes = await stream_read_and_validate(file, max_bytes=MAX_FILE_BYTES)
    computed_hash = hashlib.sha256(content_bytes).hexdigest()

    # 5. Xác minh SHA-256 phía server
    if sha256 and sha256.strip().lower() != computed_hash:
        raise HTTPException(
            status_code=400,
            detail={
                "detail": "Mã băm SHA-256 gửi lên không khớp với nội dung file thực tế.",
                "code": "SHA256_MISMATCH",
            },
        )
    final_sha256 = computed_hash

    if current_storage + len(content_bytes) > max_storage_bytes:
        raise HTTPException(
            status_code=409,
            detail={
                "detail": f"Vượt quá giới hạn dung lượng lưu trữ {MAX_UPLOAD_MB_PER_USER}MB cho tài khoản.",
                "code": "QUOTA_EXCEEDED",
                "limit": max_storage_bytes,
                "used": current_storage,
            },
        )

    # Kiểm tra lại idempotency với hash thực tế
    existing_job2 = find_existing_job_or_doc(user_id, subject_id, upload_id, final_sha256)
    if existing_job2:
        return JSONResponse(
            status_code=202,
            content={"job_id": existing_job2["id"], "status": existing_job2["status"]},
        )

    target_dir = UPLOAD_DIR / user_id / f"subject_{subject_id}"
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = stored_name(orig_name)
    target_path = target_dir / safe_name
    target_path.write_bytes(content_bytes)

    job_id, status, is_new = create_job_record(
        user_id=user_id,
        subject_id=subject_id,
        job_type="upload",
        filename=orig_name,
        stored_path=str(target_path),
        upload_id=upload_id,
        sha256_hash=final_sha256,
    )
    if not is_new and target_path.exists():
        try:
            target_path.unlink()
        except OSError:
            pass

    return JSONResponse(
        status_code=202,
        content={"job_id": job_id, "status": "received"},
    )


@app.get("/api/jobs/{job_id}")
@app.get("/jobs/{job_id}")
def get_job_detail(job_id: str, current_user: dict = Depends(get_current_user)):
    job_data = get_job_by_id(job_id, current_user["id"])
    if not job_data:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Không tìm thấy job.", "code": "JOB_NOT_FOUND"},
        )
    return job_data


@app.get("/api/jobs")
@app.get("/jobs")
def list_user_jobs(ids: Optional[str] = None, current_user: dict = Depends(get_current_user)):
    id_list = [i.strip() for i in ids.split(",") if i.strip()] if ids else None
    return get_jobs(current_user["id"], id_list)


@app.post("/api/jobs/{job_id}/retry")
@app.post("/jobs/{job_id}/retry")
def retry_user_job(job_id: str, current_user: Annotated[dict, Depends(get_current_user)]):
    outcome, job_data = retry_job_by_id(job_id, current_user["id"])
    if outcome == "not_found":
        raise HTTPException(
            status_code=404,
            detail={"detail": "Không tìm thấy job.", "code": "JOB_NOT_FOUND"},
        )
    if outcome == "source_missing":
        raise HTTPException(
            status_code=409,
            detail={
                "detail": "File nguồn của tài liệu không còn tồn tại để thử lại.",
                "code": "SOURCE_MISSING",
            },
        )
    return job_data


@app.post("/api/subjects/{subject_id}/documents")
async def upload_document(
    subject_id: int,
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    with db_session() as conn:
        subj = conn.execute(
            "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()
        if not subj:
            raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")

        doc_count = conn.execute(
            "SELECT COUNT(*) FROM documents WHERE subject_id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()[0]
        if doc_count >= MAX_FILES_PER_SUBJECT:
            raise HTTPException(
                status_code=409,
                detail={
                    "detail": f"Đã đạt giới hạn tối đa {MAX_FILES_PER_SUBJECT} file cho môn học này.",
                    "code": "QUOTA_EXCEEDED",
                    "limit": MAX_FILES_PER_SUBJECT,
                    "used": doc_count,
                },
            )

        user_dir = UPLOAD_DIR / user_id
        current_storage = sum(f.stat().st_size for f in user_dir.rglob("*") if f.is_file()) if user_dir.exists() else 0
        max_storage_bytes = MAX_UPLOAD_MB_PER_USER * 1024 * 1024
        if current_storage >= max_storage_bytes:
            raise HTTPException(
                status_code=409,
                detail={
                    "detail": f"Vượt quá giới hạn dung lượng lưu trữ {MAX_UPLOAD_MB_PER_USER}MB cho tài khoản.",
                    "code": "QUOTA_EXCEEDED",
                    "limit": max_storage_bytes,
                    "used": current_storage,
                },
            )

    orig_name = file.filename or "document.txt"
    ext = Path(orig_name).suffix.lower().lstrip(".")
    if ext not in ("pdf", "md", "markdown", "txt", "docx", "pptx"):
        raise ParserError(
            code="UNSUPPORTED_TYPE",
            detail="Chỉ hỗ trợ file PDF, Markdown (.md), TXT, Word (.docx) hoặc PowerPoint (.pptx).",
            status_code=400,
        )

    content_bytes = await stream_read_and_validate(file, max_bytes=MAX_FILE_BYTES)
    if current_storage + len(content_bytes) > max_storage_bytes:
        raise HTTPException(
            status_code=409,
            detail={
                "detail": f"Vượt quá giới hạn dung lượng lưu trữ {MAX_UPLOAD_MB_PER_USER}MB cho tài khoản.",
                "code": "QUOTA_EXCEEDED",
                "limit": max_storage_bytes,
                "used": current_storage,
            },
        )

    target_dir = UPLOAD_DIR / user_id / f"subject_{subject_id}"
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = stored_name(orig_name)
    target_path = target_dir / safe_name
    target_path.write_bytes(content_bytes)

    computed_hash = hashlib.sha256(content_bytes).hexdigest()
    job_id, status, is_new = create_job_record(
        user_id=user_id,
        subject_id=subject_id,
        job_type="document",
        filename=orig_name,
        stored_path=str(target_path),
        upload_id=str(uuid.uuid4()),
        sha256_hash=computed_hash,
    )
    if not is_new and target_path.exists():
        try:
            target_path.unlink()
        except OSError:
            pass

    if status != "ready":
        await execute_job(job_id)

    job_dict = get_job_by_id(job_id, user_id)
    if not job_dict:
        if target_path.exists():
            try:
                target_path.unlink()
            except OSError:
                pass
        raise HTTPException(status_code=500, detail="Không tìm thấy job sau khi xử lý.")
    doc_id = job_dict.get("result", {}).get("document_id") if job_dict.get("result") else None
    if not doc_id:
        with db_session() as conn:
            existing = conn.execute(
                "SELECT id FROM documents WHERE user_id = ? AND subject_id = ? AND stored_path = ?",
                (user_id, subject_id, str(target_path)),
            ).fetchone()
            if existing:
                doc_id = existing["id"]

    if not doc_id:
        if target_path.exists():
            try:
                target_path.unlink()
            except OSError:
                pass
        err = job_dict.get("error") or {}
        code = err.get("code", "PARSE_FAILED")
        detail = err.get("detail", "Xử lý tài liệu thất bại.")
        status_code = 400
        if code == "FILE_TOO_LARGE":
            status_code = 413
        elif code == "QUOTA_EXCEEDED":
            status_code = 409
        raise HTTPException(status_code=status_code, detail={"code": code, "detail": detail})

    with db_session() as conn:
        doc_row = conn.execute(
            """
            SELECT id, user_id, subject_id, filename, file_type, char_count, chunk_count, sha256, uploaded_at
            FROM documents
            WHERE id = ?
            """,
            (doc_id,),
        ).fetchone()
        res_data = dict(doc_row)
        res_data["warnings"] = (job_dict.get("result") or {}).get("warnings", [])
        return res_data


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int, subject_id: int, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, stored_path FROM documents WHERE id = ? AND subject_id = ? AND user_id = ?",
            (doc_id, subject_id, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu.")
        Path(row["stored_path"]).unlink(missing_ok=True)
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        record_change(conn, user_id, "document", doc_id, "delete")
        return {"ok": True}


@app.get("/api/subjects/{subject_id}/path")
def get_learning_path(subject_id: int, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        subj = conn.execute(
            "SELECT * FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()
        if not subj:
            raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")

        sessions = conn.execute(
            """
            SELECT * FROM daily_sessions
            WHERE subject_id = ? AND user_id = ?
            ORDER BY day_number ASC
            """,
            (subject_id, user_id),
        ).fetchall()

        chunk_count = conn.execute(
            "SELECT COUNT(*) AS c FROM chunks WHERE subject_id = ?", (subject_id,)
        ).fetchone()["c"]

        due_review_count = conn.execute(
            """
            SELECT COUNT(*) AS c FROM questions
            WHERE subject_id = ? AND user_id = ? AND next_review_date <= ? AND (is_reported = 0 OR is_reported IS NULL)
                AND dang IN """ + ASKED_KINDS + """
            """,
            (subject_id, user_id, _today_str()),
        ).fetchone()["c"]

        total_questions = conn.execute(
            """
            SELECT COUNT(*) AS c FROM questions
            WHERE subject_id = ? AND user_id = ? AND (is_reported = 0 OR is_reported IS NULL) AND dang IN """ + ASKED_KINDS + """
            """,
            (subject_id, user_id),
        ).fetchone()["c"]

        settings = _get_settings(conn, user_id)
        gen_used = _get_today_generated(conn, user_id)
        game_config = load_game_config()
        dates = subject_days(conn, user_id, subject_id)
        lessons = lessons_by_date(conn, user_id, subject_id)

        return {
            "subject": dict(subj),
            "days": [
                {
                    "date": row["local_date"],
                    "answers": row["answers"],
                    "correct": row["correct"],
                    "stars": day_stars(game_config["rail"]["star_percents"], row["correct"], row["answers"]),
                    "lesson_day": lessons.get(row["local_date"]),
                }
                for row in dates
                if row["answers"] >= game_config["boss"]["min_answers_per_day"]
            ],
            "answers": sum(row["answers"] for row in dates),
            "correct": sum(row["correct"] for row in dates),
            "chunk_count": chunk_count,
            "total_questions": total_questions,
            "due_review_count": due_review_count,
            "daily_gen_used": gen_used,
            "daily_gen_limit": settings["daily_gen_limit"],
            "sessions": [dict(s) for s in sessions],
            "latest_day": sessions[-1]["day_number"] if sessions else -1,
            "next_day_number": (sessions[-1]["day_number"] + 1) if sessions else 0,
        }


def _enforce_day_access(conn, subject_id: int, user_id: str, requested_day: int | None) -> int:
    subject_sessions = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, day_number, status, total_questions, completed_questions
            FROM daily_sessions
            WHERE subject_id = ? AND user_id = ?
            ORDER BY day_number ASC
            """,
            (subject_id, user_id),
        ).fetchall()
    ]
    lock_res = check_day_access(subject_sessions, requested_day)
    if not lock_res.allowed:
        raise HTTPException(
            status_code=409,
            detail={
                "detail": lock_res.reason,
                "code": "DAY_LOCKED",
                "target_day": lock_res.target_day,
                "blocking_day": lock_res.blocking_day,
            },
        )
    return lock_res.target_day


def _has_own_questions(questions: Iterable[Mapping[str, Any]]) -> bool:
    """C27: a subject that has questions of the rule generator or of the student gets no more from the older one."""
    return not config.AI_ENABLED and any(q["origin"] in (BY_RULES, BY_HAND) for q in questions)


def _done_today(questions: Iterable[Mapping[str, Any]]) -> HTTPException:
    """C15: nothing new and nothing due. The same questions do not come again unless the student asks for it."""
    tomorrow = (clock.today() + timedelta(days=1)).isoformat()
    due = sum(1 for q in questions if q["last_result"] is not None and q["next_review_date"] <= tomorrow)
    text = f"Hôm nay hết câu mới rồi, mai ôn tiếp {due} câu." if due else "Hôm nay hết câu mới rồi, mai cũng chưa có câu nào tới hạn ôn."
    return HTTPException(status_code=409, detail={"detail": text, "code": "DONE_TODAY"})


def _why_no_questions(conn, subject_id: int, user_id: str) -> str | None:
    """What to tell the student of a subject with a document, or one on its way, but without a question."""
    if conn.execute(
        """SELECT 1 FROM jobs WHERE subject_id = ? AND user_id = ? AND type IN ('upload', 'phan')
           AND status IN ('received', 'parsing', 'generating')""", (subject_id, user_id)).fetchone():
        return "Đang tạo câu hỏi từ tài liệu. Chờ một chút rồi bấm lại nhé."
    if conn.execute("SELECT 1 FROM documents WHERE subject_id = ? AND user_id = ?", (subject_id, user_id)).fetchone():
        return "Tài liệu của môn này chưa có câu hỏi nào. Thử tài liệu khác, hoặc tự thêm câu trong Xem lại câu hỏi."
    return None


def _load_subject_question_candidates(conn, subject_id: int, user_id: str) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            """
            SELECT q.*, c.chapter AS chunk_chapter, d.filename AS source_file,
                   EXISTS(
                       SELECT 1 FROM study_logs sl
                       WHERE sl.question_id = q.id AND sl.user_id = q.user_id
                   ) AS has_study_log,
                   """ + RIGHT_ON_DAY + """ AS right_today
            FROM questions q
            LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
            LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
            WHERE q.subject_id = ? AND q.user_id = ?
              AND (q.is_reported = 0 OR q.is_reported IS NULL) AND q.dang IN """ + ASKED_KINDS + """
            ORDER BY q.id ASC
            """,
            (_today_str(), subject_id, user_id),
        ).fetchall()
    ]


def _load_answered_since_session(conn, user_id: str, subject_id: int, session_row) -> set[int]:
    sess_change_row = conn.execute(
        """
        SELECT MIN(seq) AS min_seq
        FROM change_log
        WHERE user_id = ? AND entity = 'session' AND entity_id = ?
          AND op IN ('create', 'update')
        """,
        (user_id, str(session_row["id"])),
    ).fetchone()
    sess_min_seq = sess_change_row["min_seq"] if sess_change_row else None
    sess_created_at = session_row["created_at"] or ""

    if sess_min_seq is not None:
        rows = conn.execute(
            """
            SELECT DISTINCT sl.question_id
            FROM study_logs sl
            WHERE sl.user_id = ?
              AND sl.subject_id = ?
              AND sl.created_at >= ?
              AND (
                  sl.created_at > ?
                  OR EXISTS (
                      SELECT 1 FROM change_log cl
                      WHERE cl.user_id = sl.user_id
                        AND cl.entity = 'question'
                        AND cl.entity_id = CAST(sl.question_id AS TEXT)
                        AND cl.op = 'update'
                        AND cl.seq > ?
                  )
              )
            """,
            (user_id, subject_id, sess_created_at, sess_created_at, sess_min_seq),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT DISTINCT sl.question_id
            FROM study_logs sl
            WHERE sl.user_id = ?
              AND sl.subject_id = ?
              AND sl.created_at >= ?
            """,
            (user_id, subject_id, sess_created_at),
        ).fetchall()
    return {int(r["question_id"]) for r in rows}


def _reopen_existing_session(
    conn,
    existing_sess,
    subject_id: int,
    user_id: str,
    effective_mood: str,
    today_str: str,
    again: bool = False,
) -> tuple[dict, list[dict]]:
    sess_dict = dict(existing_sess)
    if is_session_completed(sess_dict):
        q_rows = conn.execute(
            """
            SELECT q.*, c.chapter AS chunk_chapter, d.filename AS source_file
            FROM questions q
            LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
            LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
            WHERE q.session_id = ? AND q.user_id = ? AND (q.is_reported = 0 OR q.is_reported IS NULL)
            ORDER BY q.id ASC
            """,
            (sess_dict["id"], user_id),
        ).fetchall()
        return sess_dict, [_serialize_question(r) for r in q_rows]

    answered_since_ids = _load_answered_since_session(conn, user_id, subject_id, sess_dict)
    candidate_rows = _load_subject_question_candidates(conn, subject_id, user_id)
    reopen_sel = select_reopen_questions(
        candidate_rows,
        session_id=int(sess_dict["id"]),
        total_questions=int(sess_dict["total_questions"] or 0),
        completed_questions=int(sess_dict["completed_questions"] or 0),
        answered_since_ids=answered_since_ids,
        mood=effective_mood,
        today=today_str,
    )
    # A lesson of learned questions (`again`) that was closed before its first answer: it is opened the same way, not ended with 0 of 0.
    if reopen_sel.should_complete and not reopen_sel.adjusted_total and all(q["last_result"] is not None for q in candidate_rows):
        learned = sorted((q for q in candidate_rows if q["id"] not in answered_since_ids), key=lambda q: (-q["wrong_count"], q["id"]))
        if learned and not again:
            raise _done_today(candidate_rows)
        if learned:
            picked = one_per_idea(learned, set())[:sess_dict["total_questions"]]
            return sess_dict, [_serialize_question(q, is_review=True) for q in picked]

    sess_id = int(sess_dict["id"])
    if reopen_sel.should_complete:
        completed_at = sess_dict.get("completed_at") or clock.now().isoformat()
        conn.execute(
            """
            UPDATE daily_sessions
            SET total_questions = ?, status = 'completed', completed_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (reopen_sel.adjusted_total, completed_at, sess_id, user_id),
        )
        record_change(conn, user_id, "session", sess_id, "update")
        sess_dict = dict(
            conn.execute(
                "SELECT * FROM daily_sessions WHERE id = ? AND user_id = ?",
                (sess_id, user_id),
            ).fetchone()
        )
    elif reopen_sel.adjusted_total != int(sess_dict["total_questions"] or 0):
        conn.execute(
            """
            UPDATE daily_sessions
            SET total_questions = ?
            WHERE id = ? AND user_id = ?
            """,
            (reopen_sel.adjusted_total, sess_id, user_id),
        )
        record_change(conn, user_id, "session", sess_id, "update")
        sess_dict = dict(
            conn.execute(
                "SELECT * FROM daily_sessions WHERE id = ? AND user_id = ?",
                (sess_id, user_id),
            ).fetchone()
        )

    serialized = (
        [_serialize_question(r, is_review=False) for r in reopen_sel.own]
        + [_serialize_question(r, is_review=True) for r in reopen_sel.due]
        + [_serialize_question(r, is_review=True) for r in reopen_sel.wrong]
    )
    return sess_dict, serialized


@app.post("/api/subjects/{subject_id}/sessions/start")
async def start_or_generate_day_session(
    subject_id: int,
    payload: Optional[GenerateSessionRequest] = None,
    mood: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    if payload is None:
        payload = GenerateSessionRequest()
    if mood and not payload.mood:
        payload.mood = mood

    user_id = current_user["id"]
    with db_session() as conn:
        subj = conn.execute(
            "SELECT * FROM subjects WHERE id = ? AND user_id = ?",
            (subject_id, user_id),
        ).fetchone()
        if not subj:
            raise HTTPException(status_code=404, detail="Không tìm thấy môn học.")

        settings = _get_settings(conn, user_id)

        _enforce_day_access(conn, subject_id, user_id, payload.day_number)

        mood_row = conn.execute(
            "SELECT mood FROM mood_logs WHERE user_id = ? AND date = ?",
            (user_id, _today_str()),
        ).fetchone()
        effective_mood = payload.mood or (mood_row["mood"] if mood_row else "normal")
        if effective_mood not in ("tired", "normal", "hyped"):
            effective_mood = "normal"

        today_str = _today_str()
        if payload.day_number is not None:
            existing_sess = conn.execute(
                """
                SELECT * FROM daily_sessions
                WHERE subject_id = ? AND user_id = ? AND day_number = ?
                """,
                (subject_id, user_id, payload.day_number),
            ).fetchone()
            if existing_sess:
                sess_dict, serialized_qs = _reopen_existing_session(
                    conn,
                    existing_sess,
                    subject_id,
                    user_id,
                    effective_mood,
                    today_str,
                    payload.again,
                )
                sess_dict["mood"] = effective_mood
                return {
                    "session": sess_dict,
                    "questions": serialized_qs,
                    "ai_source": "cached",
                    "newly_generated": 0,
                    "daily_gen_used": _get_today_generated(conn, user_id),
                    "daily_gen_limit": settings["daily_gen_limit"],
                    "mood": effective_mood,
                }

        all_chunks = conn.execute(
            """
            SELECT id, chapter, heading, content, times_used FROM chunks
            WHERE subject_id = ? AND user_id = ?
                AND (? OR document_id NOT IN (SELECT document_id FROM phan WHERE user_id = ?))
            ORDER BY times_used ASC, document_id ASC, chunk_index ASC, id ASC
            """,
            (subject_id, user_id, config.AI_ENABLED, user_id),
        ).fetchall()  # Without AI a divided document belongs to the rule generator (C27).
        candidate_rows = _load_subject_question_candidates(conn, subject_id, user_id)
        if not all_chunks and not candidate_rows:  # Questions typed in by hand need no document (C30).
            if waiting := _why_no_questions(conn, subject_id, user_id):
                raise HTTPException(status_code=400, detail={"detail": waiting, "code": "NO_QUESTIONS"})
            raise HTTPException(
                status_code=400,
                detail={"detail": "Môn học này chưa có tài liệu. Hãy quay lại Trang chủ và upload file PDF/MD/TXT trước nhé!", "code": "NO_DOCUMENTS"},
            )
        chosen_parts = set(payload.phan_ids or ())
        if chosen_parts:
            candidate_rows = [q for q in candidate_rows if q["phan_id"] in chosen_parts]
            if not candidate_rows:
                raise HTTPException(
                    status_code=400,
                    detail={"detail": "Phần đã chọn chưa có câu hỏi để học. Hãy tạo câu hỏi cho phần đó trước.", "code": "NO_QUESTIONS"},
                )
        selection = select_daily_questions(
            candidate_rows,
            mood=effective_mood,
            today=today_str,
            new_count_override=payload.count,
            bank_only_new=True,
            normal_size=settings["lesson_size"],
        )
        due_rows = selection.due
        wrong_rows = selection.wrong
        bank_new_rows = selection.new
        shortfall = selection.shortfall
        has_existing_items = bool(due_rows or wrong_rows or bank_new_rows)

        total_user_q = conn.execute(
            "SELECT COUNT(*) FROM questions WHERE user_id = ?",
            (user_id,),
        ).fetchone()[0]

        max_q_limit = _question_limit()
        gen_used = _get_today_generated(conn, user_id)
        remaining_quota = max(0, settings["daily_gen_limit"] - gen_used)

        if shortfall > 0 and total_user_q >= max_q_limit and not has_existing_items:
            raise HTTPException(
                status_code=409,
                detail={
                    "detail": f"Đã đạt giới hạn tối đa {max_q_limit} câu hỏi cho mỗi tài khoản.",
                    "code": "QUOTA_EXCEEDED",
                    "limit": max_q_limit,
                    "used": total_user_q,
                },
            )

        remaining_capacity = max(0, max_q_limit - total_user_q)
        actual_new = 0 if chosen_parts or not all_chunks or _has_own_questions(candidate_rows) else min(shortfall, remaining_quota, remaining_capacity)

        if payload.again and not has_existing_items:
            actual_new = 0

        existing_q_texts = [
            r["question"]
            for r in conn.execute(
                "SELECT question FROM questions WHERE subject_id = ? AND user_id = ? ORDER BY id ASC",
                (subject_id, user_id),
            ).fetchall()
        ]

        extra_review_rows = []
        if actual_new == 0 and not has_existing_items:
            fallback_limit = max(1, selection.new_target)
            fallback_rows = conn.execute(
                """
                SELECT q.*, c.chapter AS chunk_chapter, d.filename AS source_file
                FROM questions q
                LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
                LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
                WHERE q.subject_id = ? AND q.user_id = ? AND (q.is_reported = 0 OR q.is_reported IS NULL)
                    AND q.dang IN """ + ASKED_KINDS + """
                    AND (? = '[]' OR q.phan_id IN (SELECT value FROM json_each(?)))
                ORDER BY q.wrong_count DESC, RANDOM()
                """,
                (subject_id, user_id, *[json.dumps(sorted(chosen_parts))] * 2),
            ).fetchall()
            extra_review_rows = one_per_idea((dict(row) for row in fallback_rows), set())[:fallback_limit]

        if extra_review_rows and not payload.again:
            raise _done_today(candidate_rows)

        if actual_new == 0 and not has_existing_items and not extra_review_rows:
            quota_msg = (
                f"Bạn đã dùng hết hạn mức sinh câu hỏi AI hôm nay ({gen_used}/{settings['daily_gen_limit']} câu). Hẹn ngày mai hoặc tăng hạn mức trong Cài đặt!"
                if config.AI_ENABLED
                else f"Bạn đã dùng hết hạn mức tạo câu hỏi hôm nay ({gen_used}/{settings['daily_gen_limit']} câu). Hẹn ngày mai hoặc tăng hạn mức trong Cài đặt!"
            )
            raise HTTPException(
                status_code=429,
                detail={"detail": quota_msg, "code": "QUOTA_EXCEEDED"},
            )

        chunk_dicts = (
            select_chunks_round_robin([dict(c) for c in all_chunks], limit=max(6, actual_new))
            if actual_new > 0
            else []
        )
        subject_name = subj["name"]
        user_ai_cfg = get_active_ai_config(conn, user_id) if config.AI_ENABLED else None

    ai_items: List[dict] = []
    ai_source = "bank" if bank_new_rows else "review-only"
    ai_error = None
    if actual_new > 0:
        if config.AI_ENABLED:
            ai_items, ai_source, ai_error = await generate_questions_from_chunks(
                subject_name=subject_name,
                chunks=chunk_dicts,
                count=actual_new,
                existing_questions=existing_q_texts,
                ai_config=user_ai_cfg,
            )
        elif not chunk_dicts:
            ai_items, ai_source, ai_error = [], "none", None
        else:
            ai_items = generate_offline_questions(
                chunk_dicts,
                actual_new,
                existing_questions=existing_q_texts,
            )
            ai_source, ai_error = "offline-fallback", None

    with db_session(mode="immediate") as conn:
        current_total = conn.execute(
            "SELECT COUNT(*) FROM questions WHERE user_id = ?",
            (user_id,),
        ).fetchone()[0]

        max_q_limit = getattr(config, "MAX_QUESTIONS_PER_USER", MAX_QUESTIONS_PER_USER)
        if "MAX_QUESTIONS_PER_USER" in globals() and globals()["MAX_QUESTIONS_PER_USER"] != 20000:
            max_q_limit = globals()["MAX_QUESTIONS_PER_USER"]

        if ai_items:
            stored_stems = [
                r["question"]
                for r in conn.execute(
                    "SELECT question FROM questions WHERE subject_id = ? AND user_id = ?",
                    (subject_id, user_id),
                ).fetchall()
            ]
            ai_items = dedupe_questions(ai_items, existing_stems=stored_stems)

        allowed_to_insert = max(0, max_q_limit - current_total)
        if allowed_to_insert < len(ai_items):
            ai_items = ai_items[:allowed_to_insert]

        claimable_bank_rows = []
        if bank_new_rows:
            still_free = {
                int(r["id"])
                for r in conn.execute(
                    """
                    SELECT id FROM questions
                    WHERE subject_id = ?
                      AND user_id = ?
                      AND session_id IS NULL
                      AND (is_reported = 0 OR is_reported IS NULL)
                    """,
                    (subject_id, user_id),
                ).fetchall()
            }
            claimable_bank_rows = [r for r in bank_new_rows if int(r["id"]) in still_free]

        # Practice of questions once answered wrong only fills what the new ones leave empty.
        free = selection.size - len(due_rows) - len(claimable_bank_rows) - len(ai_items)
        wrong_rows = wrong_rows[:max(0, free)]

        if not ai_items and not due_rows and not wrong_rows and not claimable_bank_rows and not extra_review_rows and allowed_to_insert == 0:
            raise HTTPException(
                status_code=409,
                detail={
                    "detail": f"Đã đạt giới hạn tối đa {max_q_limit} câu hỏi cho mỗi tài khoản.",
                    "code": "QUOTA_EXCEEDED",
                    "limit": max_q_limit,
                    "used": current_total,
                },
            )

        if not ai_items and not due_rows and not wrong_rows and not claimable_bank_rows and not extra_review_rows:
            if any(q["last_result"] is not None for q in candidate_rows):
                raise _done_today(candidate_rows)
            raise HTTPException(
                status_code=400,
                detail={
                    "detail": "Tài liệu chưa có nội dung phù hợp để tạo câu hỏi mới.",
                    "code": "EMPTY_CONTENT",
                },
            )

        next_day = _enforce_day_access(conn, subject_id, user_id, payload.day_number)

        total_in_session = (
            len(due_rows)
            + len(wrong_rows)
            + len(claimable_bank_rows)
            + len(ai_items)
            + len(extra_review_rows)
        )
        cur = conn.execute(
            """
            INSERT INTO daily_sessions (user_id, subject_id, day_number, session_date, total_questions, status)
            VALUES (?, ?, ?, ?, ?, 'active')
            """,
            (user_id, subject_id, next_day, _today_str(), total_in_session),
        )
        session_id = cur.lastrowid
        record_change(conn, user_id, "session", session_id, "create")

        bank_serialized = []
        for brow in claimable_bank_rows:
            upd = conn.execute(
                """
                UPDATE questions
                SET session_id = ?
                WHERE id = ? AND user_id = ? AND session_id IS NULL AND (is_reported = 0 OR is_reported IS NULL)
                """,
                (session_id, brow["id"], user_id),
            )
            if upd.rowcount:
                record_change(conn, user_id, "question", brow["id"], "update")
                refreshed = _fetch_question_with_chapter(conn, int(brow["id"]), user_id)
                if refreshed:
                    bank_serialized.append(_serialize_question(refreshed, is_review=False))

        inserted_questions = []
        used_chunk_ids = set()
        for item in ai_items:
            q_cur = conn.execute(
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
                    session_id,
                    item["question"],
                    json.dumps(item["options"], ensure_ascii=False),
                    item["correct_index"],
                    item["explanation"],
                    item["flashcard_front"],
                    item["flashcard_back"],
                    item.get("source_excerpt", ""),
                    ai_source,
                    item.get("bloom"),
                    question_origin(ai_source),
                ),
            )
            if item.get("chunk_id"):
                used_chunk_ids.add(item["chunk_id"])
            record_change(conn, user_id, "question", q_cur.lastrowid, "create")
            row = _fetch_question_with_chapter(conn, int(q_cur.lastrowid), user_id)
            inserted_questions.append(_serialize_question(row))

        for cid in used_chunk_ids:
            conn.execute("UPDATE chunks SET times_used = times_used + 1 WHERE id = ?", (cid,))

        if not (ai_error and ai_error.get("code") == "QUOTA"):
            _increment_today_generated(conn, len(inserted_questions), user_id)

        due_serialized = [_serialize_question(r, is_review=True) for r in due_rows]
        wrong_serialized = [_serialize_question(r, is_review=True) for r in wrong_rows]
        extra_serialized = [_serialize_question(r, is_review=True) for r in extra_review_rows]
        all_questions = due_serialized + wrong_serialized + bank_serialized + inserted_questions + extra_serialized

        session_row = conn.execute("SELECT * FROM daily_sessions WHERE id = ?", (session_id,)).fetchone()
        settings = _get_settings(conn, user_id)

        session_dict = dict(session_row)
        session_dict["mood"] = effective_mood

        resp = {
            "session": session_dict,
            "questions": all_questions,
            "ai_source": ai_source,
            "newly_generated": len(inserted_questions),
            "daily_gen_used": _get_today_generated(conn, user_id),
            "daily_gen_limit": settings["daily_gen_limit"],
            "mood": effective_mood,
        }
        if ai_error:
            resp["ai_error"] = ai_error
        return resp


@app.get("/api/subjects/{subject_id}/flashcards")
def get_subject_flashcards(
    subject_id: int,
    only_due: bool = False,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    with db_session() as conn:
        if only_due:
            rows = conn.execute(
                """
                SELECT q.*, c.chapter AS chunk_chapter, d.filename AS source_file
                FROM questions q
                LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
                LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
                WHERE q.subject_id = ? AND q.user_id = ? AND q.next_review_date <= ? AND (q.is_reported = 0 OR q.is_reported IS NULL)
                    AND q.dang IN """ + ASKED_KINDS + """
                ORDER BY q.wrong_count DESC, q.next_review_date ASC
                """,
                (subject_id, user_id, _today_str()),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT q.*, c.chapter AS chunk_chapter, d.filename AS source_file
                FROM questions q
                LEFT JOIN chunks c ON c.id = q.chunk_id AND c.user_id = q.user_id
                LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = q.user_id
                WHERE q.subject_id = ? AND q.user_id = ? AND (q.is_reported = 0 OR q.is_reported IS NULL)
                    AND q.dang IN """ + ASKED_KINDS + """
                ORDER BY q.next_review_date ASC, q.id DESC
                """,
                (subject_id, user_id),
            ).fetchall()
        return [_serialize_question(r) for r in rows]


@app.post("/api/questions/{question_id}/report")
@app.post("/questions/{question_id}/report", include_in_schema=False)
def report_question(
    question_id: int,
    payload: QuestionReport,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    with db_session() as conn:
        q = conn.execute(
            "SELECT id FROM questions WHERE id = ? AND user_id = ?",
            (question_id, user_id),
        ).fetchone()
        if not q:
            raise HTTPException(
                status_code=404,
                detail={"detail": "Không tìm thấy câu hỏi", "code": "QUESTION_NOT_FOUND"},
            )
        conn.execute(
            """
            UPDATE questions
            SET is_reported = 1, report_reason = ?
            WHERE id = ? AND user_id = ?
            """,
            (payload.reason, question_id, user_id),
        )
        record_change(conn, user_id, "question", question_id, "update")
        return {"ok": True, "question_id": question_id, "reported": True}


@app.post("/api/questions/{question_id}/answer")
def submit_answer(
    question_id: int,
    payload: AnswerSubmit,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    with db_session() as conn:
        q_row = conn.execute(
            "SELECT id, subject_id, session_id FROM questions WHERE id = ? AND user_id = ?",
            (question_id, user_id),
        ).fetchone()
        if q_row is not None:
            target_sess_id = payload.session_id if payload.session_id else q_row["session_id"]
            if isinstance(target_sess_id, int) and not isinstance(target_sess_id, bool) and target_sess_id > 0:
                subj_sessions = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT id, day_number, status FROM daily_sessions WHERE subject_id = ? AND user_id = ?",
                        (q_row["subject_id"], user_id),
                    ).fetchall()
                ]
                sess_lock = check_session_id_unlocked(subj_sessions, target_sess_id)
                if not sess_lock.allowed:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "detail": sess_lock.reason,
                            "code": "DAY_LOCKED",
                            "target_day": sess_lock.target_day,
                            "blocking_day": sess_lock.blocking_day,
                        },
                    )
        try:
            result = record_answer(
                conn,
                user_id=user_id,
                question_id=question_id,
                mode=payload.mode,
                selected_index=payload.selected_index,
                quality=payload.quality,
                confidence=payload.confidence,
                dont_know=payload.dont_know,
                response_ms=payload.response_ms,
                answer_text=payload.answer_text,
                used_hint=payload.used_hint,
                session_id=payload.session_id,
                strict_session=True,
            )
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Không tìm thấy câu hỏi.") from exc
        except SessionNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "detail": "Không tìm thấy phiên học hợp lệ hoặc phiên học không thuộc môn này.",
                    "code": "SESSION_NOT_FOUND",
                },
            ) from exc

        if result.session_updated and q_row is not None:
            updated_sess_id = payload.session_id if payload.session_id else q_row["session_id"]
            if isinstance(updated_sess_id, int) and not isinstance(updated_sess_id, bool) and updated_sess_id > 0:
                record_change(conn, user_id, "session", updated_sess_id, "update")

        return {
            "is_correct": result.is_correct,
            "quality": result.quality,
            "result": result.result,
            "correct_index": result.correct_index,
            "explanation": result.explanation,
            "next_review_date": result.next_review_date,
            "interval_days": result.interval_days,
            "streak": _compute_streak(conn, user_id),
        }


def _serialize_question(row, is_review: bool = False) -> dict:
    keys = row.keys()
    gen_source = "offline-fallback"
    if "gen_source" in keys and row["gen_source"]:  # noqa: SIM118 (sqlite3.Row)
        gen_source = row["gen_source"]
    bloom = row["bloom"] if "bloom" in keys else None  # noqa: SIM118 (sqlite3.Row)
    raw_chapter = (
        row["chapter"]
        if "chapter" in keys
        else (row["chunk_chapter"] if "chunk_chapter" in keys else None)
    )

    raw_source_file = row["source_file"] if "source_file" in keys else None  # noqa: SIM118 (sqlite3.Row)
    source_file = (
        raw_source_file.strip()
        if isinstance(raw_source_file, str) and raw_source_file.strip()
        else None
    )

    return {
        "id": row["id"],
        "subject_id": row["subject_id"],
        "session_id": row["session_id"],
        "question": row["question"],
        "options": json.loads(row["options_json"]),
        "correct_index": row["correct_index"],
        "explanation": row["explanation"],
        "flashcard_front": row["flashcard_front"],
        "flashcard_back": row["flashcard_back"],
        "source_excerpt": row["source_excerpt"],
        "source_file": source_file,
        "next_review_date": row["next_review_date"],
        "repetitions": row["repetitions"],
        "wrong_count": row["wrong_count"],
        "gen_source": gen_source,
        "origin": row["origin"],
        "dang": row["dang"],
        "bloom": bloom,
        "chapter": resolve_chapter(raw_chapter),
        "is_review": is_review,
    }


@app.get("/api/notes")
def list_notes(
    subject_id: Optional[int] = None,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    with db_session() as conn:
        if subject_id is not None:
            rows = conn.execute(
                """
                SELECT n.*, s.name AS subject_name, s.icon AS subject_icon, s.color AS subject_color
                FROM notes n
                JOIN subjects s ON s.id = n.subject_id
                WHERE n.user_id = ? AND n.subject_id = ?
                ORDER BY n.updated_at DESC
                """,
                (user_id, subject_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT n.*, s.name AS subject_name, s.icon AS subject_icon, s.color AS subject_color
                FROM notes n
                JOIN subjects s ON s.id = n.subject_id
                WHERE n.user_id = ?
                ORDER BY n.updated_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/notes")
def create_note(payload: NoteCreate, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    client_id = payload.client_id or None
    with db_session(mode="immediate") as conn:
        subj = conn.execute(
            "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
            (payload.subject_id, user_id),
        ).fetchone()
        if not subj:
            raise HTTPException(
                status_code=404,
                detail={"detail": "Không tìm thấy môn học hoặc bạn không có quyền truy cập.", "code": "SUBJECT_NOT_FOUND"},
            )

        if payload.source_question_id is not None:
            q = conn.execute(
                "SELECT id FROM questions WHERE id = ? AND user_id = ?",
                (payload.source_question_id, user_id),
            ).fetchone()
            if not q:
                raise HTTPException(
                    status_code=404,
                    detail={"detail": "Không tìm thấy câu hỏi nguồn hoặc bạn không có quyền truy cập.", "code": "QUESTION_NOT_FOUND"},
                )

        # The reply to an earlier try got lost: that note is the answer.
        known = conn.execute(
            "SELECT id FROM notes WHERE client_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1", (client_id, user_id)
        ).fetchone()
        if known:
            note_id = known["id"]
        else:
            note_id = conn.execute(
                """
                INSERT INTO notes (user_id, subject_id, title, content_md, source_question_id, client_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, payload.subject_id, payload.title.strip(), payload.content_md, payload.source_question_id, client_id),
            ).lastrowid
            record_change(conn, user_id, "note", note_id, "create")
        row = conn.execute(
            """
            SELECT n.*, s.name AS subject_name, s.icon AS subject_icon, s.color AS subject_color
            FROM notes n LEFT JOIN subjects s ON s.id = n.subject_id AND s.user_id = n.user_id
            WHERE n.id = ?
            """,
            (note_id,),
        ).fetchone()
        return dict(row)


@app.put("/api/notes/{note_id}")
def update_note(note_id: int, payload: NoteUpdate, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        existing = conn.execute(
            "SELECT * FROM notes WHERE id = ? AND user_id = ?", (note_id, user_id)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Không tìm thấy note.")
        title = payload.title.strip() if payload.title is not None else existing["title"]
        content = payload.content_md if payload.content_md is not None else existing["content_md"]
        conn.execute(
            "UPDATE notes SET title = ?, content_md = ?, updated_at = datetime('now') WHERE id = ?",
            (title, content, note_id),
        )
        record_change(conn, user_id, "note", note_id, "update")
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return dict(row)


@app.delete("/api/notes/{note_id}")
def delete_note(note_id: int, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        conn.execute("DELETE FROM notes WHERE id = ? AND user_id = ?", (note_id, user_id))
        record_change(conn, user_id, "note", note_id, "delete")
        return {"ok": True}


@app.get("/api/notes/{note_id}/export")
def export_note_markdown(note_id: int, current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT n.*, s.name AS subject_name
            FROM notes n JOIN subjects s ON s.id = n.subject_id
            WHERE n.id = ? AND n.user_id = ?
            """,
            (note_id, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy note.")
        md = (
            f"---\nsubject: \"{row['subject_name']}\"\nupdated: {row['updated_at']}\n---\n\n"
            f"# {row['title']}\n\n{row['content_md']}\n"
        )
        return PlainTextResponse(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="note_{note_id}.md"'},
        )


@app.get("/api/sync/pull")
@app.get("/sync/pull")
def sync_pull(
    cursor: int = 0,
    limit: int = 500,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    with db_session() as conn:
        return pull_changes(conn, user_id, cursor, limit)


@app.post("/api/sync/push")
@app.post("/sync/push")
def sync_push(
    payload: SyncPushRequest,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    with db_session(mode="immediate") as conn:
        return push_events(conn, user_id, payload.device_id, payload.events)


@app.get("/api/usage")
@app.get("/usage")
def get_user_usage(current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    user_dir = UPLOAD_DIR / user_id
    storage_bytes = sum(f.stat().st_size for f in user_dir.rglob("*") if f.is_file()) if user_dir.exists() else 0
    today_local = _today_str()
    ai_tokens_today = {
        "generate_questions": 0,
        "check_questions": 0,
        "test_connection": 0,
        "total": 0,
    }
    with db_session() as conn:
        subjects_count = conn.execute("SELECT COUNT(*) FROM subjects WHERE user_id = ?", (user_id,)).fetchone()[0]
        documents_count = conn.execute("SELECT COUNT(*) FROM documents WHERE user_id = ?", (user_id,)).fetchone()[0]
        questions_count = conn.execute("SELECT COUNT(*) FROM questions WHERE user_id = ?", (user_id,)).fetchone()[0]
        usage_rows = conn.execute(
            """
            SELECT
                COALESCE(NULLIF(TRIM(task_type), ''), 'generate_questions') AS eff_task_type,
                COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens
            FROM ai_usage
            WHERE user_id = ? AND usage_date = ?
            GROUP BY eff_task_type
            """,
            (user_id, today_local),
        ).fetchall()
        for row in usage_rows:
            tokens = int(row["tokens"] or 0)
            task = str(row["eff_task_type"])
            if task in ("generate_questions", "check_questions", "test_connection"):
                ai_tokens_today[task] += tokens
            ai_tokens_today["total"] += tokens

    max_q_limit = getattr(config, "MAX_QUESTIONS_PER_USER", MAX_QUESTIONS_PER_USER)
    if "MAX_QUESTIONS_PER_USER" in globals() and globals()["MAX_QUESTIONS_PER_USER"] != 20000:
        max_q_limit = globals()["MAX_QUESTIONS_PER_USER"]

    return {
        "storage_bytes": storage_bytes,
        "subjects": subjects_count,
        "documents": documents_count,
        "questions": questions_count,
        "ai_tokens_today": ai_tokens_today,
        "limits": {
            "max_subjects": MAX_SUBJECTS_PER_USER,
            "max_files_per_subject": MAX_FILES_PER_SUBJECT,
            "max_upload_bytes": MAX_UPLOAD_MB_PER_USER * 1024 * 1024,
            "max_questions": max_q_limit,
        },
    }


@app.get("/api/progress")
def get_progress(current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    with db_session() as conn:
        settings = _get_settings(conn, user_id)
        subjects = conn.execute(
            """
            SELECT s.id, s.name, s.icon, s.color,
                (SELECT COUNT(*) FROM chunks c WHERE c.subject_id = s.id) AS total_chunks,
                (SELECT COUNT(*) FROM chunks c WHERE c.subject_id = s.id AND c.times_used > 0) AS covered_chunks,
                (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id AND q.dang IN """ + ASKED_KINDS + """ AND (q.is_reported = 0 OR q.is_reported IS NULL)) AS total_questions,
                (SELECT COUNT(*) FROM questions q WHERE q.subject_id = s.id AND q.dang IN """ + ASKED_KINDS + """ AND q.repetitions >= 3 AND q.id IN """ + REMEMBERED_IDS + """ AND (q.is_reported = 0 OR q.is_reported IS NULL)) AS mastered_questions,
                (SELECT COUNT(*) FROM daily_sessions ds WHERE ds.subject_id = s.id AND ds.status = 'completed') AS completed_days,
                (SELECT COUNT(*) FROM activity_log a WHERE a.user_id = s.user_id AND a.subject_id = s.id AND a.kind != 'boss_bonus') AS total_attempts,
                (SELECT COALESCE(SUM(a.is_correct), 0) FROM activity_log a WHERE a.user_id = s.user_id AND a.subject_id = s.id AND a.kind != 'boss_bonus') AS correct_attempts,
                (SELECT COUNT(*) FROM notes n WHERE n.subject_id = s.id) AS note_count
            FROM subjects s
            WHERE s.user_id = ?
            ORDER BY s.created_at ASC
            """,
            (user_id, user_id),
        ).fetchall()

        today = clock.today()
        start_14d = (today - timedelta(days=13)).isoformat()
        act_rows = conn.execute(
            """
            SELECT local_date, COUNT(*) AS c
            FROM activity_log
            WHERE user_id = ? AND kind != 'boss_bonus' AND local_date >= ? AND local_date <= ?
            GROUP BY local_date
            """,
            (user_id, start_14d, today.isoformat()),
        ).fetchall()
        act_map = {r["local_date"]: int(r["c"]) for r in act_rows}
        activity = []
        for i in range(13, -1, -1):
            d_str = (today - timedelta(days=i)).isoformat()
            activity.append({"date": d_str, "count": act_map.get(d_str, 0)})

        subject_progress = []
        chapters = progress_page.chapters_by_subject(conn, user_id)
        for s in subjects:
            d = dict(s)
            d["coverage_pct"] = round((d["covered_chunks"] / d["total_chunks"] * 100), 1) if d["total_chunks"] else 0
            d["accuracy_pct"] = round((d["correct_attempts"] / d["total_attempts"] * 100), 1) if d["total_attempts"] else 0
            d["known_pct"] = progress_page.known_percent(d["mastered_questions"], d["total_questions"])
            d["chapters"] = chapters.get(d["id"], [])
            d["learning_questions"] = sum(chapter["learning"] for chapter in d["chapters"])
            subject_progress.append(d)

        return {
            "user_id": user_id,
            "streak": _compute_streak(conn, user_id),
            "daily_gen_used": _get_today_generated(conn, user_id),
            "daily_gen_limit": settings["daily_gen_limit"],
            "questions_per_session": settings["questions_per_session"],
            "ask_confidence": settings["ask_confidence"],
            "activity_14d": activity,
            "due_7d": progress_page.due_next_days(conn, user_id, today),
            "often_wrong": progress_page.often_wrong(conn, user_id),
            "accuracy_7d": progress_page.accuracy_7_days(conn, user_id, today),
            "subjects": subject_progress,
        }


class _CachedStaticFiles(StaticFiles):
    """StaticFiles wrapper enforcing traversal guards and Cache-Control max-age."""

    def __init__(self, *args, max_age: int = 86400, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_age = max_age

    async def get_response(self, path: str, scope):
        # What was asked for, not `path`: on Windows Starlette has already turned its slashes into backslashes.
        if "\x00" in path or "\\" in scope["path"] or ".." in Path(path).parts:
            raise HTTPException(status_code=404)
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            response.headers["Cache-Control"] = f"public, max-age={self.max_age}"
        return response


app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")
app.mount("/fonts", StaticFiles(directory=str(FRONTEND_DIR / "fonts")), name="fonts")
app.mount(
    "/assets",
    _CachedStaticFiles(directory=str(FRONTEND_DIR / "assets"), max_age=86400),
    name="assets",
)


@app.get("/manifest.json")
def serve_manifest():
    return FileResponse(str(FRONTEND_DIR / "manifest.json"), media_type="application/manifest+json")


@app.get("/sw.js")
def serve_sw():
    return FileResponse(str(FRONTEND_DIR / "sw.js"), media_type="application/javascript")


@app.get("/icon.svg")
def serve_icon():
    return FileResponse(str(FRONTEND_DIR / "icon.svg"), media_type="image/svg+xml")


@app.get("/")
def serve_index():
    if config.DESKTOP:
        return HTMLResponse(api_desktop.page((FRONTEND_DIR / "index.html").read_text(encoding="utf-8")), headers={"Cache-Control": "no-store"})
    return FileResponse(str(FRONTEND_DIR / "index.html"))


if config.DESKTOP:
    # One person without a password: nobody signs in, sets one or adds a device.
    app.router.routes[:] = [
        route for route in app.router.routes
        if not (path := getattr(route, "path", "")).startswith("/api/auth/") or path == "/api/auth/me"
    ]

    @app.exception_handler(PinError)
    async def pin_error_handler(request: Request, exc: PinError):
        return JSONResponse(status_code=exc.status_code, content=exc.body)

    app.add_middleware(PinGuard, lock=api_desktop.lock)  # The last one added stands in front of all others.
