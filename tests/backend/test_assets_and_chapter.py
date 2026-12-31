"""Tests for /assets static serving, sw.js precache, and question chapter fields."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.database import db_session, init_db
from backend.app.sync import record_change

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"
ASSETS_DIR = FRONTEND_DIR / "assets"
SW_PATH = FRONTEND_DIR / "sw.js"


def _create_user_headers(user_id: str, username: str) -> dict[str, str]:
    init_db()
    token = generate_token()
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES (?, ?, ?)",
            (user_id, username, hash_password("StrongPass123!")),
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES (?, 25, 10)",
            (user_id,),
        )
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, expires_at, revoked)
            VALUES (?, ?, ?, ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
    return {"Authorization": f"Bearer {token}"}


def _create_subject(client: TestClient, name: str, headers: dict[str, str] | None = None) -> int:
    res = client.post(
        "/api/subjects",
        headers=headers,
        json={"name": name, "icon": "📘", "color": "#2F6B46"},
    )
    assert res.status_code == 200, res.text
    return int(res.json()["id"])


def _seed_doc_and_chunk(
    user_id: str,
    subject_id: int,
    chapter: str,
    chunk_index: int = 0,
    content: str = "Noi dung hoc tap mau co do dai du de sinh cau hoi tu dong trong che do offline.",
) -> int:
    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, ?, ?, 'txt', ?, 1)
            """,
            (user_id, subject_id, f"doc_{chunk_index}.txt", f"/tmp/doc_{uuid.uuid4()}.txt", len(content)),
        )
        doc_id = int(doc_cur.lastrowid)
        chunk_cur = conn.execute(
            """
            INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
            VALUES (?, ?, ?, ?, ?, 'Muc 1', ?)
            """,
            (user_id, subject_id, doc_id, chunk_index, chapter, content),
        )
        return int(chunk_cur.lastrowid)


def _insert_question(
    user_id: str,
    subject_id: int,
    chunk_id: int | None,
    question_text: str,
    *,
    session_id: int | None = None,
    next_review_date: str = "2000-01-01",
    wrong_count: int = 0,
    repetitions: int = 0,
    last_result: str | None = None,
) -> int:
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, chunk_id, session_id, question, options_json,
                correct_index, explanation, flashcard_front, flashcard_back,
                next_review_date, wrong_count, repetitions, last_result, gen_source
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, 'Giai thich', 'Mat truoc', 'Mat sau', ?, ?, ?, ?, 'offline-fallback')
            """,
            (
                user_id,
                subject_id,
                chunk_id,
                session_id,
                question_text,
                json.dumps(["A", "B", "C", "D"]),
                next_review_date,
                wrong_count,
                repetitions,
                last_result,
            ),
        )
        qid = int(cur.lastrowid)
        record_change(conn, user_id, "question", qid, "create")
        return qid


def test_assets_served_without_auth_and_cache_control(unauth_client: TestClient) -> None:
    asset_files = sorted(p for p in ASSETS_DIR.rglob("*") if p.is_file())
    assert asset_files, "Expected files under frontend/assets"

    sample = asset_files[0]
    rel = sample.relative_to(ASSETS_DIR).as_posix()
    res = unauth_client.get(f"/assets/{rel}")
    assert res.status_code == 200, res.text
    assert res.content == sample.read_bytes()
    cc = res.headers.get("cache-control", "")
    assert re.search(r"max-age=\d+", cc), f"Missing Cache-Control max-age header: {cc!r}"
    assert int(re.search(r"max-age=(\d+)", cc).group(1)) > 0

    fx_res = unauth_client.get("/assets/fx/glow.webp")
    assert fx_res.status_code == 200
    assert re.search(r"max-age=\d+", fx_res.headers.get("cache-control", ""))


def test_assets_blocks_path_traversal(unauth_client: TestClient) -> None:
    traversal_paths = [
        "/assets/../../backend/app/main.py",
        "/assets/%2e%2e/%2e%2e/backend/app/main.py",
        "/assets/boss/../../../backend/app/main.py",
        "/assets/..\\..\\backend\\app\\main.py",
        "/assets/boss/idle.webp%00.png",
        "/assets/does-not-exist.webp",
    ]
    for path in traversal_paths:
        res = unauth_client.get(path)
        assert res.status_code in (400, 403, 404), f"Unexpected status {res.status_code} for {path}"
        assert "FastAPI" not in res.text


def test_sw_precaches_all_assets_and_bumps_cache() -> None:
    sw_src = SW_PATH.read_text(encoding="utf-8")
    name_match = re.search(r'const\s+CACHE_NAME\s*=\s*["\']([^"\']+)["\']\s*;', sw_src)
    assert name_match and int(name_match.group(1).rsplit("v", 1)[1]) >= 15, (
        f"Expected CACHE_NAME >= focusdeck-v15, got {name_match and name_match.group(1)}"
    )

    assets_match = re.search(r"const\s+ASSETS\s*=\s*\[(.*?)\];", sw_src, re.DOTALL)
    assert assets_match, "ASSETS array not found in frontend/sw.js"
    listed_paths = set(re.findall(r'["\']([^"\']+)["\']', assets_match.group(1)))

    disk_asset_paths = {
        f"/assets/{p.relative_to(ASSETS_DIR).as_posix()}"
        for p in ASSETS_DIR.rglob("*")
        if p.is_file()
    }
    missing = sorted(disk_asset_paths - listed_paths)
    assert not missing, f"sw.js ASSETS is missing frontend/assets files: {missing}"


def test_question_apis_include_chapter_and_isolate_users(client: TestClient) -> None:
    other_uid = f"user-other-{uuid.uuid4().hex[:8]}"
    other_headers = _create_user_headers(other_uid, f"other_{uuid.uuid4().hex[:8]}")

    subj_id = _create_subject(client, "Mon Chuong Test")
    other_subj_id = _create_subject(client, "Mon User Khac", headers=other_headers)

    chunk_named = _seed_doc_and_chunk("user-0", subj_id, "Chương 1: Giới thiệu", chunk_index=0)
    chunk_blank = _seed_doc_and_chunk("user-0", subj_id, "   ", chunk_index=1)
    other_chunk = _seed_doc_and_chunk(other_uid, other_subj_id, "Chương Bí Mật", chunk_index=0)

    q_named_id = _insert_question(
        "user-0",
        subj_id,
        chunk_named,
        "Cau hoi thuoc chuong 1?",
        wrong_count=1,
        repetitions=1,
        last_result="wrong",
    )
    q_blank_id = _insert_question(
        "user-0",
        subj_id,
        chunk_blank,
        "Cau hoi chuong rong?",
        wrong_count=0,
        repetitions=1,
        last_result="correct",
    )
    q_none_id = _insert_question(
        "user-0",
        subj_id,
        None,
        "Cau hoi khong co chunk?",
        wrong_count=0,
        repetitions=0,
        last_result=None,
    )
    # Cross-user chunk_id must NOT leak other user's chapter name
    q_foreign_chunk_id = _insert_question(
        "user-0",
        subj_id,
        other_chunk,
        "Cau hoi tro toi chunk user khac?",
        wrong_count=0,
        repetitions=0,
        last_result=None,
    )

    expected_chapters = {
        q_named_id: "Chương 1: Giới thiệu",
        q_blank_id: "Khác",
        q_none_id: "Khác",
        q_foreign_chunk_id: "Khác",
    }

    # 1. sessions/start (new session)
    start_res = client.post(
        f"/api/subjects/{subj_id}/sessions/start",
        json={"day_number": 0, "mood": "normal"},
    )
    assert start_res.status_code == 200, start_res.text
    start_qs = start_res.json()["questions"]
    assert start_qs, "Expected questions in new session"
    for q in start_qs:
        assert "chapter" in q and isinstance(q["chapter"], str) and q["chapter"]
        if q["id"] in expected_chapters:
            assert q["chapter"] == expected_chapters[q["id"]]

    # 2. sessions/start (reopened incomplete session)
    reopen_inc = client.post(
        f"/api/subjects/{subj_id}/sessions/start",
        json={"day_number": 0, "mood": "normal"},
    )
    assert reopen_inc.status_code == 200, reopen_inc.text
    reopen_inc_qs = reopen_inc.json()["questions"]
    assert reopen_inc_qs
    for q in reopen_inc_qs:
        assert "chapter" in q and isinstance(q["chapter"], str) and q["chapter"]
        if q["id"] in expected_chapters:
            assert q["chapter"] == expected_chapters[q["id"]]

    # Answer all questions in session so it becomes completed
    session_id = reopen_inc.json()["session"]["id"]
    for q in reopen_inc_qs:
        ans = client.post(
            f"/api/questions/{q['id']}/answer",
            json={"selected_index": 0, "session_id": session_id, "mode": "quiz"},
        )
        assert ans.status_code == 200, ans.text

    # 3. sessions/start (reopened completed session)
    reopen_done = client.post(
        f"/api/subjects/{subj_id}/sessions/start",
        json={"day_number": 0, "mood": "normal"},
    )
    assert reopen_done.status_code == 200, reopen_done.text
    assert reopen_done.json()["session"]["status"] == "completed"
    reopen_done_qs = reopen_done.json()["questions"]
    assert reopen_done_qs
    for q in reopen_done_qs:
        assert "chapter" in q and isinstance(q["chapter"], str) and q["chapter"]
        if q["id"] in expected_chapters:
            assert q["chapter"] == expected_chapters[q["id"]]

    # 4. flashcards (all & only_due)
    fc_all = client.get(f"/api/subjects/{subj_id}/flashcards")
    assert fc_all.status_code == 200, fc_all.text
    fc_by_id = {q["id"]: q for q in fc_all.json()}
    for qid, exp in expected_chapters.items():
        assert fc_by_id[qid]["chapter"] == exp

    fc_due = client.get(f"/api/subjects/{subj_id}/flashcards?only_due=true")
    assert fc_due.status_code == 200, fc_due.text
    for q in fc_due.json():
        assert "chapter" in q
        if q["id"] in expected_chapters:
            assert q["chapter"] == expected_chapters[q["id"]]

    # 5. practice
    prac_res = client.get(f"/api/practice?subject_id={subj_id}&size=10")
    assert prac_res.status_code == 200, prac_res.text
    prac_by_id = {q["id"]: q for q in prac_res.json()["questions"]}
    assert q_named_id in prac_by_id
    for qid, q in prac_by_id.items():
        assert "chapter" in q
        if qid in expected_chapters:
            assert q["chapter"] == expected_chapters[qid]

    # 6. sync/pull
    pull_res = client.get("/api/sync/pull?cursor=0")
    assert pull_res.status_code == 200, pull_res.text
    pulled_by_id = {q["id"]: q for q in pull_res.json()["changes"]["questions"]}
    for qid, exp in expected_chapters.items():
        assert pulled_by_id[qid]["chapter"] == exp

    # User isolation: other user does not see user-0's questions in practice or sync/pull
    other_prac = client.get("/api/practice", headers=other_headers)
    assert other_prac.status_code == 200
    assert all(q["id"] not in expected_chapters for q in other_prac.json()["questions"])
    other_pull = client.get("/api/sync/pull?cursor=0", headers=other_headers)
    assert other_pull.status_code == 200
    assert all(q["id"] not in expected_chapters for q in other_pull.json()["changes"]["questions"])


def test_pictures_in_a_folder_are_served_on_windows_too(monkeypatch):
    """There Starlette hands the path on with backslashes: every picture of the battle was a 404 in the first Windows build."""
    from starlette.staticfiles import StaticFiles

    from backend.app.main import app

    real = StaticFiles.get_path
    client = TestClient(app)
    assert client.get("/assets/boss/shadow-small.webp").status_code == 200
    seen = []
    monkeypatch.setattr(StaticFiles, "get_path", lambda self, scope: real(self, scope).replace("/", "\\"))
    look = StaticFiles.lookup_path
    monkeypatch.setattr(StaticFiles, "lookup_path", lambda self, path: seen.append(path) or look(self, path.replace("\\", "/")))
    assert client.get("/assets/boss/shadow-small.webp").status_code == 200 and seen == ["boss\\shadow-small.webp"]
    for bad in ("/assets/boss%5Cshadow-small.webp", "/assets/boss/..%5C..%5Cindex.html", "/assets/boss/%00.webp"):
        assert client.get(bad).status_code == 404, bad
