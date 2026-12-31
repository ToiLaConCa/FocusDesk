"""Tests for FOCUSDESK_MAINTENANCE switch in backend/app/main.py."""

from backend.app.database import db_session


def test_maintenance_off_by_default(client, monkeypatch):
    monkeypatch.delenv("FOCUSDESK_MAINTENANCE", raising=False)
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True

    resp = client.post(
        "/api/subjects",
        json={"name": "Normal Subject", "description": "desc", "icon": "📘", "color": "#112233"},
    )
    assert resp.status_code == 200


def test_maintenance_toggles_per_request_and_allows_gets(client, unauth_client, monkeypatch):
    with db_session() as conn:
        subj_count_before = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
        event_count_before = conn.execute("SELECT COUNT(*) FROM sync_events").fetchone()[0]

    monkeypatch.setenv("FOCUSDESK_MAINTENANCE", "1")

    # GET /api/health and authenticated GETs still work
    health = unauth_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True

    subjects_get = client.get("/api/subjects")
    assert subjects_get.status_code == 200

    # Mutating endpoints return 503 MAINTENANCE with Retry-After before auth/validation/DB write
    mutating_calls = [
        ("POST", "/api/sync/push", {"content": b"not-even-json"}, False),
        ("POST", "/sync/push", {"content": b"{invalid"}, False),
        ("POST", "/api/uploads", {"data": {"bad": "form"}}, False),
        ("POST", "/uploads", {"data": {"bad": "form"}}, False),
        ("POST", "/api/subjects", {"json": {"name": "Blocked Subject"}}, True),
        ("POST", "/api/auth/login", {"json": {}}, False),
        ("POST", "/api/auth/setup", {"json": {}}, False),
        ("POST", "/api/mood", {"json": {"mood": "invalid"}}, False),
        ("POST", "/mood", {"json": {"mood": "hyped"}}, True),
        ("POST", "/api/questions/999/answer", {"json": {}}, False),
        ("POST", "/api/questions/999/report", {"json": {}}, False),
        ("POST", "/questions/999/report", {"json": {}}, False),
        ("POST", "/api/subjects/1/sessions/start", {"json": {}}, True),
        ("POST", "/api/subjects/1/documents", {}, False),
        ("POST", "/api/subjects/1/prefetch", {}, False),
        ("POST", "/subjects/1/prefetch", {}, False),
        ("POST", "/api/jobs/job-1/retry", {}, False),
        ("POST", "/jobs/job-1/retry", {}, False),
        ("POST", "/api/notes", {"json": {}}, False),
        ("POST", "/api/ai-config/test", {"json": {}}, False),
        ("PUT", "/api/settings", {"json": {"daily_gen_limit": 5}}, True),
        ("PUT", "/api/ai-config", {"json": {}}, False),
        ("PUT", "/api/notes/1", {"json": {}}, False),
        ("DELETE", "/api/notes/1", {}, True),
        ("DELETE", "/api/subjects/1", {}, True),
        ("DELETE", "/api/documents/1", {}, False),
        ("DELETE", "/api/auth/devices/dev-1", {}, False),
    ]

    for method, path, kwargs, use_auth in mutating_calls:
        c = client if use_auth else unauth_client
        resp = c.request(method, path, **kwargs)
        assert resp.status_code == 503, f"{method} {path} expected 503, got {resp.status_code}: {resp.text}"
        body = resp.json()
        assert body["code"] == "MAINTENANCE", f"{method} {path} wrong code: {body}"
        assert isinstance(body.get("detail"), str) and body["detail"], f"{method} {path} missing detail"
        assert resp.headers.get("Retry-After"), f"{method} {path} missing Retry-After"

    # Also verify no DB writes occurred
    with db_session() as conn:
        subj_count_after = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
        event_count_after = conn.execute("SELECT COUNT(*) FROM sync_events").fetchone()[0]
    assert subj_count_after == subj_count_before
    assert event_count_after == event_count_before

    # Disabling maintenance mid-process restores POST/PUT/DELETE immediately
    monkeypatch.delenv("FOCUSDESK_MAINTENANCE", raising=False)
    push_resp = client.post(
        "/api/sync/push",
        json={
            "device_id": "maint-test-device",
            "events": [
                {
                    "event_id": "maint-recover-evt-1",
                    "type": "mood",
                    "payload": {"mood": "normal", "date": "2026-12-21"},
                    "client_ts": "2026-12-21T10:00:00Z",
                }
            ],
        },
    )
    assert push_resp.status_code == 200
    assert push_resp.json()["accepted"] == ["maint-recover-evt-1"]


def test_maintenance_sync_push_valid_auth_never_returns_rejected(client, monkeypatch):
    monkeypatch.setenv("FOCUSDESK_MAINTENANCE", "1")
    resp = client.post(
        "/api/sync/push",
        json={
            "device_id": "dev-1",
            "events": [{"event_id": "ev-1", "type": "answer", "payload": {}}],
        },
    )
    assert resp.status_code == 503
    data = resp.json()
    assert data["code"] == "MAINTENANCE"
    assert "rejected" not in data
    assert resp.headers.get("Retry-After")
