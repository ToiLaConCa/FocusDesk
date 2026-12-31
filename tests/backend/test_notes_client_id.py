"""Tests for POST /api/notes optional client_id deduplication and user isolation."""

import uuid

from fastapi.testclient import TestClient

from backend.app.auth import hash_token
from backend.app.database import db_session


def _create_subject(client: TestClient, name: str = "Toán học") -> int:
    res = client.post("/api/subjects", json={"name": name, "color": "#6366f1", "icon": "📘"})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_post_notes_stores_client_id_and_deduplicates_for_same_user(client):
    subj_id = _create_subject(client, "Giải tích")
    cid = str(uuid.uuid4())

    res1 = client.post(
        "/api/notes",
        json={"subject_id": subj_id, "title": "Định lý Lagrange", "content_md": "f'(c)", "client_id": cid},
    )
    assert res1.status_code == 200, res1.text
    d1 = res1.json()
    assert d1["client_id"] == cid

    res2 = client.post(
        "/api/notes",
        json={"subject_id": subj_id, "title": "Định lý Lagrange", "content_md": "f'(c)", "client_id": cid},
    )
    assert res2.status_code == 200, res2.text
    d2 = res2.json()
    assert d2["id"] == d1["id"]
    assert d2["client_id"] == cid

    with db_session() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM notes WHERE user_id = 'user-0' AND client_id = ?",
            (cid,),
        ).fetchone()[0]
        assert count == 1


def test_post_notes_client_id_max_length_100(client):
    subj_id = _create_subject(client, "Đại số")

    ok_res = client.post(
        "/api/notes",
        json={"subject_id": subj_id, "title": "Hợp lệ", "content_md": "ok", "client_id": "a" * 100},
    )
    assert ok_res.status_code == 200

    bad_res = client.post(
        "/api/notes",
        json={"subject_id": subj_id, "title": "Quá dài", "content_md": "no", "client_id": "a" * 101},
    )
    assert bad_res.status_code == 422


def test_post_notes_client_id_isolated_across_users(client):
    subj_a = _create_subject(client, "Môn A")
    shared_cid = f"cid-{uuid.uuid4()}"

    raw_token_b = f"token-note-b-{uuid.uuid4()}"
    with db_session(mode="immediate") as conn:
        conn.execute("INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-ncid-b', 'user_ncid_b', 'hash')")
        conn.execute(
            "INSERT INTO auth_tokens (id, user_id, token_hash, expires_at) VALUES (?, 'user-ncid-b', ?, datetime('now', '+1 day'))",
            (str(uuid.uuid4()), hash_token(raw_token_b)),
        )

    client_b = TestClient(client.app, headers={"Authorization": f"Bearer {raw_token_b}"})
    subj_b = _create_subject(client_b, "Môn B")

    res_a = client.post(
        "/api/notes",
        json={"subject_id": subj_a, "title": "Ghi chú A", "content_md": "A", "client_id": shared_cid},
    )
    assert res_a.status_code == 200

    res_b = client_b.post(
        "/api/notes",
        json={"subject_id": subj_b, "title": "Ghi chú B", "content_md": "B", "client_id": shared_cid},
    )
    assert res_b.status_code == 200
    assert res_b.json()["id"] != res_a.json()["id"]
    assert res_b.json()["title"] == "Ghi chú B"


def test_post_notes_never_names_a_subject_of_another_user(client):
    """A synced event can carry any subject id, so the reply for a known client_id must not read that subject."""
    cid = str(uuid.uuid4())
    mine = _create_subject(client, "Môn của tôi")
    with db_session(mode="immediate") as conn:
        conn.execute("INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-ncid-c', 'user_ncid_c', 'hash')")
        foreign = conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-ncid-c', 'Môn bí mật')").lastrowid
        conn.execute(
            "INSERT INTO notes (user_id, subject_id, title, content_md, client_id) VALUES ('user-0', ?, 'T', 'x', ?)", (foreign, cid)
        )
    res = client.post("/api/notes", json={"subject_id": mine, "title": "T", "content_md": "x", "client_id": cid})
    assert res.status_code == 200
    assert "bí mật" not in res.text
