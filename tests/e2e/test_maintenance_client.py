"""E2E test: deployed old client (roadmap/le sync.js) keeps queued answers under maintenance and drains after."""

import json
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

FIXTURE_SYNC_JS = Path(__file__).resolve().parent / "fixtures" / "roadmap_le_sync.js"


def _api_json(url: str, payload: dict, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _ensure_auth_token(server_url: str) -> tuple[str, str]:
    creds = {"username": "user-0", "password": "SuperSecret12345!", "device_name": "E2EMaintDevice"}
    try:
        data = _api_json(f"{server_url}/api/auth/setup", creds)
        return data["token"], data["user"]["id"]
    except urllib.error.HTTPError:
        pass

    # If tests/backend already populated the shared test DB, use an isolated user so quotas never collide.
    import uuid
    from backend.app.auth import generate_token, get_token_expiration, hash_password, hash_token
    from backend.app.config import DAILY_GEN_LIMIT, QUESTIONS_PER_SESSION
    from backend.app.database import db_session, init_db

    init_db()
    user_id = "e2e-maint-user"
    with db_session() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash, created_at) VALUES (?, ?, ?, datetime('now'))",
            (user_id, user_id, hash_password("SuperSecret12345!")),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES (?, ?, ?)",
            (user_id, DAILY_GEN_LIMIT, QUESTIONS_PER_SESSION),
        )
        token = generate_token()
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'E2EMaintDevice', datetime('now'), ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
        return token, user_id


def _seed_subject_and_questions(server_url: str, token: str) -> tuple[int, list[dict]]:
    subj = _api_json(
        f"{server_url}/api/subjects",
        {"name": "Môn Bảo Trì E2E", "description": "Test maintenance drain", "icon": "🛠️", "color": "#2f6b4f"},
        token=token,
    )
    sid = subj["id"]
    # Create a multipart upload or start session after seeding document via /api/subjects/{id}/documents
    boundary = "----FocusDeskMaintBoundary"
    content = (
        "# Chương 1: Bảo trì\n\n"
        "Trong lúc nâng cấp máy chủ, client không được xóa các câu trả lời đang chờ đồng bộ. "
        "Máy chủ trả về mã 503 MAINTENANCE kèm header Retry-After để client giữ hàng đợi và thử lại sau.\n\n"
        "Khi bảo trì kết thúc, hàng đợi đồng bộ đẩy toàn bộ sự kiện lên server an toàn mà không mất dữ liệu.\n"
    )
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="maint.txt"\r\n'
        f"Content-Type: text/plain\r\n\r\n"
        f"{content}\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{server_url}/api/subjects/{sid}/documents",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        assert resp.status in (200, 202)

    session_data = _api_json(
        f"{server_url}/api/subjects/{sid}/sessions/start",
        {"mood": "normal", "count": 2},
        token=token,
    )
    return sid, session_data["questions"]


def test_old_client_preserves_queue_during_maintenance_and_drains_after(live_server, monkeypatch):
    monkeypatch.delenv("FOCUSDESK_MAINTENANCE", raising=False)
    token, user_id = _ensure_auth_token(live_server)
    _subject_id, questions = _seed_subject_and_questions(live_server, token)
    assert len(questions) >= 2

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = context.new_page()
            # Serve the DEPLOYED old roadmap/le sync.js instead of the newer sync.js
            page.route(
                "**/js/sync.js",
                lambda route: route.fulfill(path=str(FIXTURE_SYNC_JS), content_type="application/javascript"),
            )

            page.goto(f"{live_server}/api/health")
            page.evaluate(
                """([token, userId]) => {
                    localStorage.setItem('auth_token', token);
                    localStorage.setItem('auth_user', JSON.stringify({ id: userId, username: userId }));
                }""",
                [token, user_id],
            )
            page.goto(live_server, wait_until="networkidle")
            page.evaluate("if (typeof closeModal === 'function') closeModal('authModal');")

            # Wait for any initial background sync from FocusDeckSync.init() to settle, then clear queue
            page.wait_for_function("window.FocusDeckDB && window.FocusDeckSync && !FocusDeckSync.isSyncing")

            # Enqueue 2 answer events into IndexedDB
            event_ids = page.evaluate(
                """async questions => {
                    await FocusDeckDB.clear('sync_queue');
                    const ids = [];
                    for (let i = 0; i < 2; i++) {
                        const q = questions[i];
                        const eid = FocusDeckDB.uuid();
                        await FocusDeckDB.enqueueSyncEvent(
                            'answer',
                            {
                                question_id: q.id,
                                session_id: q.session_id,
                                mode: 'quiz',
                                selected_index: q.correct_index,
                                confidence: 'sure',
                                response_ms: 1200,
                                local_date: '2026-12-21',
                                local_hour: 19,
                            },
                            new Date().toISOString(),
                            eid
                        );
                        ids.push(eid);
                    }
                    await FocusDeckSync.updateStatusUI();
                    return ids;
                }""",
                questions[:2],
            )
            assert len(event_ids) == 2

            # Turn ON maintenance mode on the live server
            monkeypatch.setenv("FOCUSDESK_MAINTENANCE", "1")

            push_statuses = []

            def on_response(resp):
                if resp.url.endswith("/api/sync/push"):
                    push_statuses.append(resp.status)

            page.on("response", on_response)

            # Old client tries to sync against the maintenance server
            page.evaluate("() => FocusDeckSync.sync(true)")
            page.wait_for_function("!FocusDeckSync.isSyncing")

            assert 503 in push_statuses, f"Expected 503 from maintenance server, got {push_statuses}"

            pending_during_maint = page.evaluate("() => FocusDeckDB.getPendingSyncEvents()")
            assert [e["event_id"] for e in pending_during_maint] == event_ids
            status_text_maint = page.locator("#syncStatusText").text_content()
            assert "Đã đồng bộ" not in status_text_maint

            # Turn OFF maintenance mode
            monkeypatch.delenv("FOCUSDESK_MAINTENANCE", raising=False)
            push_statuses.clear()

            page.evaluate("() => FocusDeckSync.sync(true)")
            page.wait_for_function("!FocusDeckSync.isSyncing")

            assert 200 in push_statuses, f"Expected 200 after maintenance off, got {push_statuses}"
            pending_after_drain = page.evaluate("() => FocusDeckDB.getPendingSyncEvents()")
            assert pending_after_drain == []
            status_text_after = page.locator("#syncStatusText").text_content()
            assert "Đã đồng bộ" in status_text_after

            # Confirm server persisted both answers (re-pushing returns duplicate)
            verify_res = _api_json(
                f"{live_server}/api/sync/push",
                {
                    "device_id": "verify-drain",
                    "events": [
                        {"event_id": eid, "type": "mood", "payload": {"mood": "normal"}}
                        for eid in event_ids
                    ],
                },
                token=token,
            )
            assert set(verify_res["duplicate"]) == set(event_ids)
        finally:
            context.close()
            browser.close()
