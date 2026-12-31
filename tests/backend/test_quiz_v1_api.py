"""Backend tests for quiz-v1: Q3 (source_file across question APIs & sync/pull) and Q4 (JS XP constant)."""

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
GAME_CONFIG_PATH = REPO_ROOT / "backend" / "app" / "game_config.json"
QUIZ_RUN_PATH = REPO_ROOT / "frontend" / "js" / "logic" / "quiz-run.js"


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
    filename: str,
    chapter: str,
    chunk_index: int = 0,
    content: str = "Noi dung hoc tap mau co do dai du de sinh cau hoi tu dong trong che do offline.",
) -> int:
    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, ?, ?, 'pdf', ?, 1)
            """,
            (user_id, subject_id, filename, f"/tmp/{uuid.uuid4()}.pdf", len(content)),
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
                source_excerpt, next_review_date, wrong_count, repetitions, last_result, gen_source
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, 'Giai thich', 'Mat truoc', 'Mat sau', 'Trich dan goc', ?, ?, ?, ?, 'offline-fallback')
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


def test_quiz_xp_constant_matches_game_config() -> None:
    """Q4: XP per answer is defined once in the JS (logic/quiz-run.js) and equals game_config.json."""
    exp = json.loads(GAME_CONFIG_PATH.read_text(encoding="utf-8"))["exp"]
    sources = "\n".join(p.read_text(encoding="utf-8") for p in sorted((REPO_ROOT / "frontend" / "js").rglob("*.js")))
    for name, key in (("XP_RIGHT", "correct"), ("XP_WRONG", "wrong")):
        matches = re.findall(rf"\bconst\s+{name}\s*=\s*(\d+)\s*;", QUIZ_RUN_PATH.read_text(encoding="utf-8"))
        assert matches == [str(exp[key])], f"{name} in {QUIZ_RUN_PATH}: {matches}, game_config.json exp.{key}: {exp[key]}"
        assert len(re.findall(rf"\bconst\s+\w*{name}\w*\s*=", sources)) == 1
    assert "QUIZ_CORRECT_XP" not in sources


def test_source_file_present_on_all_question_endpoints_and_sync_pull(unauth_client: TestClient) -> None:
    """Q3: Every endpoint returning questions and sync/pull must include source_file: string|null, scoped to user."""
    uid = f"user-quizv1-{uuid.uuid4().hex[:8]}"
    user_headers = _create_user_headers(uid, f"quizv1_{uuid.uuid4().hex[:8]}")
    other_uid = f"user-other-{uuid.uuid4().hex[:8]}"
    other_headers = _create_user_headers(other_uid, f"other_{uuid.uuid4().hex[:8]}")

    subj_id = _create_subject(unauth_client, "Mon Source File", headers=user_headers)
    other_subj_id = _create_subject(unauth_client, "Mon Other User", headers=other_headers)

    chunk_own = _seed_doc_and_chunk(uid, subj_id, "slide_dsa_ch2.pdf", "Chương 2", chunk_index=0)
    other_chunk = _seed_doc_and_chunk(other_uid, other_subj_id, "secret_other_user.pdf", "Bí mật", chunk_index=0)

    q_own_id = _insert_question(
        uid,
        subj_id,
        chunk_own,
        "Cau hoi co tai lieu nguon?",
        wrong_count=1,
        repetitions=1,
        last_result="wrong",
    )
    q_no_chunk_id = _insert_question(
        uid,
        subj_id,
        None,
        "Cau hoi khong co chunk?",
        wrong_count=0,
        repetitions=1,
        last_result="correct",
    )
    q_foreign_chunk_id = _insert_question(
        uid,
        subj_id,
        other_chunk,
        "Cau hoi tro chunk user khac?",
        wrong_count=0,
        repetitions=0,
        last_result=None,
    )

    expected_sources = {
        q_own_id: "slide_dsa_ch2.pdf",
        q_no_chunk_id: None,
        q_foreign_chunk_id: None,
    }

    # 1. sessions/start (new session)
    start_res = unauth_client.post(
        f"/api/subjects/{subj_id}/sessions/start",
        headers=user_headers,
        json={"day_number": 0, "mood": "normal"},
    )
    assert start_res.status_code == 200, start_res.text
    start_qs = start_res.json()["questions"]
    assert start_qs
    for q in start_qs:
        assert "source_file" in q
        if q["id"] in expected_sources:
            assert q["source_file"] == expected_sources[q["id"]]

    # 2. sessions/start (reopen active session)
    reopen_active = unauth_client.post(
        f"/api/subjects/{subj_id}/sessions/start",
        headers=user_headers,
        json={"day_number": 0, "mood": "normal"},
    )
    assert reopen_active.status_code == 200, reopen_active.text
    for q in reopen_active.json()["questions"]:
        assert "source_file" in q
        if q["id"] in expected_sources:
            assert q["source_file"] == expected_sources[q["id"]]

    # Answer all to mark completed, then reopen completed session
    sess_id = reopen_active.json()["session"]["id"]
    for q in reopen_active.json()["questions"]:
        ans = unauth_client.post(
            f"/api/questions/{q['id']}/answer",
            headers=user_headers,
            json={"selected_index": 0, "session_id": sess_id, "mode": "quiz"},
        )
        assert ans.status_code == 200, ans.text

    # 3. sessions/start (reopen completed session)
    reopen_done = unauth_client.post(
        f"/api/subjects/{subj_id}/sessions/start",
        headers=user_headers,
        json={"day_number": 0, "mood": "normal"},
    )
    assert reopen_done.status_code == 200, reopen_done.text
    assert reopen_done.json()["session"]["status"] == "completed"
    for q in reopen_done.json()["questions"]:
        assert "source_file" in q
        if q["id"] in expected_sources:
            assert q["source_file"] == expected_sources[q["id"]]

    # 4. flashcards (all and only_due)
    fc_all = unauth_client.get(f"/api/subjects/{subj_id}/flashcards", headers=user_headers)
    assert fc_all.status_code == 200, fc_all.text
    fc_all_by_id = {q["id"]: q for q in fc_all.json()}
    assert q_own_id in fc_all_by_id
    for qid, exp in expected_sources.items():
        assert fc_all_by_id[qid]["source_file"] == exp

    # Ensure one question with a source_file is due before querying only_due=true
    with db_session(mode="immediate") as conn:
        conn.execute(
            "UPDATE questions SET next_review_date = '2000-01-01' WHERE id = ?",
            (q_own_id,),
        )
    fc_due = unauth_client.get(f"/api/subjects/{subj_id}/flashcards?only_due=true", headers=user_headers)
    assert fc_due.status_code == 200, fc_due.text
    fc_due_by_id = {q["id"]: q for q in fc_due.json()}
    assert q_own_id in fc_due_by_id
    for qid, q in fc_due_by_id.items():
        assert "source_file" in q
        if qid in expected_sources:
            assert q["source_file"] == expected_sources[qid]

    # 5. practice
    prac_res = unauth_client.get(f"/api/practice?subject_id={subj_id}&size=10", headers=user_headers)
    assert prac_res.status_code == 200, prac_res.text
    prac_by_id = {q["id"]: q for q in prac_res.json()["questions"]}
    assert q_own_id in prac_by_id
    for qid, q in prac_by_id.items():
        assert "source_file" in q
        if qid in expected_sources:
            assert q["source_file"] == expected_sources[qid]

    # 6. organized subject questions
    org_res = unauth_client.get(f"/api/subjects/{subj_id}/questions", headers=user_headers)
    assert org_res.status_code == 200, org_res.text
    org_qs = [
        q
        for grp in org_res.json()["groups"]
        for diff_qs in grp["by_difficulty"].values()
        for q in diff_qs
    ]
    org_by_id = {q["id"]: q for q in org_qs}
    for qid, exp in expected_sources.items():
        assert org_by_id[qid]["source_file"] == exp

    # 7. sync/pull
    pull_res = unauth_client.get("/api/sync/pull?cursor=0", headers=user_headers)
    assert pull_res.status_code == 200, pull_res.text
    pulled_by_id = {q["id"]: q for q in pull_res.json()["changes"]["questions"]}
    for qid, exp in expected_sources.items():
        assert pulled_by_id[qid]["source_file"] == exp
