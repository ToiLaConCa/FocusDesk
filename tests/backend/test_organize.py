"""Tests for p3-c-organize: difficulty mapping, chapter grouping, and GET /api/subjects/{id}/questions."""

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient

from backend.app.auth import (
    generate_token,
    get_token_expiration,
    hash_password,
    hash_token,
)
from backend.app.config import UPLOAD_DIR
from backend.app.database import db_session, init_db
from backend.app.logic.organize import (
    difficulty_from_bloom,
    organize_questions,
    resolve_chapter,
)


def _create_subject(
    client: TestClient,
    name: str,
    headers: dict[str, str] | None = None,
) -> int:
    res = client.post(
        "/api/subjects",
        headers=headers,
        json={"name": name, "icon": "📘", "color": "#2F6B46"},
    )
    assert res.status_code == 200, res.text
    return int(res.json()["id"])


def _create_user_headers(user_id: str, username: str) -> dict[str, str]:
    init_db()
    token = generate_token()
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES (?, ?, ?)",
            (user_id, username, hash_password("OtherUserPass123!")),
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


def _insert_doc_and_chunk(
    subject_id: int,
    *,
    user_id: str = "user-0",
    chapter: str = "",
    chunk_index: int = 0,
    filename: str = "notes.md",
) -> tuple[int, int]:
    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES (?, ?, ?, ?, 'md', 100, 1)
            """,
            (user_id, subject_id, filename, str(UPLOAD_DIR / f"{uuid.uuid4()}.md")),
        )
        assert doc_cur.lastrowid is not None
        doc_id = int(doc_cur.lastrowid)
        chunk_cur = conn.execute(
            """
            INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content)
            VALUES (?, ?, ?, ?, ?, ?, 'Sample chunk content')
            """,
            (user_id, subject_id, doc_id, chunk_index, chapter, chapter),
        )
        assert chunk_cur.lastrowid is not None
        return doc_id, int(chunk_cur.lastrowid)


def _insert_question(
    subject_id: int,
    *,
    user_id: str = "user-0",
    chunk_id: int | None = None,
    question_text: str = "Câu hỏi mẫu?",
    bloom: str | None = None,
    is_reported: int = 0,
) -> int:
    with db_session(mode="immediate") as conn:
        cur = conn.execute(
            """
            INSERT INTO questions (
                user_id, subject_id, chunk_id, question, options_json,
                correct_index, explanation, flashcard_front, flashcard_back,
                bloom, is_reported, gen_source
            )
            VALUES (?, ?, ?, ?, ?, 0, 'Giải thích', 'Mặt trước', 'Mặt sau', ?, ?, 'offline-fallback')
            """,
            (
                user_id,
                subject_id,
                chunk_id,
                question_text,
                json.dumps(["A", "B", "C", "D"]),
                bloom,
                is_reported,
            ),
        )
        assert cur.lastrowid is not None
        return int(cur.lastrowid)


def test_difficulty_from_bloom_pure_mapping() -> None:
    assert difficulty_from_bloom("remember") == "easy"
    assert difficulty_from_bloom("understand") == "easy"
    assert difficulty_from_bloom("apply") == "medium"
    assert difficulty_from_bloom("analyze") == "medium"
    assert difficulty_from_bloom("evaluate") == "hard"
    assert difficulty_from_bloom("create") == "hard"
    assert difficulty_from_bloom(None) == "medium"
    assert difficulty_from_bloom("") == "medium"
    assert difficulty_from_bloom("  Understand ") == "easy"
    assert difficulty_from_bloom("CREATE") == "hard"
    assert difficulty_from_bloom("unknown") == "medium"


def test_resolve_chapter_missing_or_blank_defaults_to_khac() -> None:
    assert resolve_chapter("Chương 1: Mở đầu") == "Chương 1: Mở đầu"
    assert resolve_chapter("  Chương 2  ") == "Chương 2"
    assert resolve_chapter(None) == "Khác"
    assert resolve_chapter("") == "Khác"
    assert resolve_chapter("   ") == "Khác"


def test_organize_questions_pure_grouping_filtering_and_reported_exclusion() -> None:
    rows: list[dict[str, Any]] = [
        {"id": 1, "chapter": "Chương 1", "bloom": "remember", "is_reported": 0, "question": "Q1"},
        {"id": 2, "chapter": "Chương 1", "bloom": "evaluate", "is_reported": 0, "question": "Q2"},
        {"id": 3, "chapter": None, "bloom": None, "is_reported": 0, "question": "Q3"},
        {"id": 4, "chapter": "Chương 1", "bloom": "apply", "is_reported": 1, "question": "Q4 reported"},
        {"id": 5, "chapter": "Chương 2", "bloom": "understand", "is_reported": 0, "question": "Q5"},
    ]

    all_res = organize_questions(rows)
    assert all_res["total"] == 4
    assert all_res["counts"] == {"easy": 2, "medium": 1, "hard": 1}
    assert [c["chapter"] for c in all_res["chapters"]] == ["Chương 1", "Chương 2", "Khác"]
    assert [g["chapter"] for g in all_res["groups"]] == ["Chương 1", "Chương 2", "Khác"]

    ch1 = all_res["groups"][0]
    assert ch1["total"] == 2
    assert ch1["counts"] == {"easy": 1, "medium": 0, "hard": 1}
    assert [q["id"] for q in ch1["by_difficulty"]["easy"]] == [1]
    assert [q["id"] for q in ch1["by_difficulty"]["hard"]] == [2]

    filtered = organize_questions(rows, chapter="Chương 1")
    assert filtered["chapter_filter"] == "Chương 1"
    assert filtered["total"] == 2
    assert filtered["counts"] == {"easy": 1, "medium": 0, "hard": 1}
    assert [g["chapter"] for g in filtered["groups"]] == ["Chương 1"]
    # All chapters stay available for UI dropdown
    assert [c["chapter"] for c in filtered["chapters"]] == ["Chương 1", "Chương 2", "Khác"]


def test_get_subject_questions_requires_auth_and_enforces_user_isolation(
    client: TestClient,
    unauth_client: TestClient,
) -> None:
    subject_id = _create_subject(client, "Môn của user-0")
    _, chunk_id = _insert_doc_and_chunk(subject_id, user_id="user-0", chapter="Chương 1")
    _insert_question(subject_id, user_id="user-0", chunk_id=chunk_id, question_text="Q user-0", bloom="remember")

    # Unauthenticated -> 401
    unauth_res = unauth_client.get(f"/api/subjects/{subject_id}/questions")
    assert unauth_res.status_code == 401

    # Non-existent subject -> 404
    missing_res = client.get("/api/subjects/999999/questions")
    assert missing_res.status_code == 404

    # Another user cannot read user-0's subject -> 404
    other_headers = _create_user_headers("user-other-org", "other_org")
    other_res = unauth_client.get(f"/api/subjects/{subject_id}/questions", headers=other_headers)
    assert other_res.status_code == 404


def test_get_subject_questions_groups_filters_and_excludes_reported(client: TestClient) -> None:
    subject_id = _create_subject(client, "Giải tích 1")
    doc1_id, ch1_id = _insert_doc_and_chunk(subject_id, chapter="Chương 1: Giới hạn", chunk_index=0)
    _, ch2_id = _insert_doc_and_chunk(subject_id, chapter="Chương 2: Đạo hàm", chunk_index=1)
    _, blank_ch_id = _insert_doc_and_chunk(subject_id, chapter="   ", chunk_index=2)

    q_easy = _insert_question(subject_id, chunk_id=ch1_id, question_text="Q easy", bloom="remember")
    q_med = _insert_question(subject_id, chunk_id=ch1_id, question_text="Q med", bloom="analyze")
    q_hard = _insert_question(subject_id, chunk_id=ch2_id, question_text="Q hard", bloom="create")
    q_none_bloom = _insert_question(subject_id, chunk_id=None, question_text="Q orphan", bloom=None)
    q_blank_chunk = _insert_question(subject_id, chunk_id=blank_ch_id, question_text="Q blank ch", bloom="understand")
    q_reported = _insert_question(subject_id, chunk_id=ch1_id, question_text="Q reported", bloom="remember", is_reported=1)
    q_reported_later = _insert_question(subject_id, chunk_id=ch2_id, question_text="Q reported via api", bloom="evaluate")

    # Report one via POST /api/questions/{id}/report
    rep_res = client.post(f"/api/questions/{q_reported_later}/report", json={"reason": "wrong"})
    assert rep_res.status_code == 200

    res = client.get(f"/api/subjects/{subject_id}/questions")
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["subject_id"] == subject_id
    assert data["chapter_filter"] is None
    assert data["total"] == 5
    assert data["counts"] == {"easy": 2, "medium": 2, "hard": 1}

    chapter_names = [c["chapter"] for c in data["chapters"]]
    assert chapter_names == ["Chương 1: Giới hạn", "Chương 2: Đạo hàm", "Khác"]

    groups_by_ch = {g["chapter"]: g for g in data["groups"]}
    assert groups_by_ch["Chương 1: Giới hạn"]["counts"] == {"easy": 1, "medium": 1, "hard": 0}
    assert [q["id"] for q in groups_by_ch["Chương 1: Giới hạn"]["by_difficulty"]["easy"]] == [q_easy]
    assert [q["id"] for q in groups_by_ch["Chương 1: Giới hạn"]["by_difficulty"]["medium"]] == [q_med]

    assert groups_by_ch["Chương 2: Đạo hàm"]["counts"] == {"easy": 0, "medium": 0, "hard": 1}
    assert [q["id"] for q in groups_by_ch["Chương 2: Đạo hàm"]["by_difficulty"]["hard"]] == [q_hard]

    assert groups_by_ch["Khác"]["counts"] == {"easy": 1, "medium": 1, "hard": 0}
    khac_ids = {
        q["id"]
        for diff_list in groups_by_ch["Khác"]["by_difficulty"].values()
        for q in diff_list
    }
    assert khac_ids == {q_none_bloom, q_blank_chunk}

    all_ids = {
        q["id"]
        for g in data["groups"]
        for diff_list in g["by_difficulty"].values()
        for q in diff_list
    }
    assert q_reported not in all_ids
    assert q_reported_later not in all_ids

    # Filter by ?chapter=
    filtered_res = client.get(
        f"/api/subjects/{subject_id}/questions",
        params={"chapter": "Chương 1: Giới hạn"},
    )
    assert filtered_res.status_code == 200
    f_data = filtered_res.json()
    assert f_data["chapter_filter"] == "Chương 1: Giới hạn"
    assert f_data["total"] == 2
    assert f_data["counts"] == {"easy": 1, "medium": 1, "hard": 0}
    assert len(f_data["groups"]) == 1
    assert f_data["groups"][0]["chapter"] == "Chương 1: Giới hạn"
    assert len(f_data["chapters"]) == 3

    # Filter by Khác
    khac_res = client.get(f"/api/subjects/{subject_id}/questions", params={"chapter": "Khác"})
    assert khac_res.status_code == 200
    k_data = khac_res.json()
    assert k_data["total"] == 2
    assert len(k_data["groups"]) == 1
    assert k_data["groups"][0]["chapter"] == "Khác"

    # Deleting doc1 sets chunk_id to NULL -> moves q_easy, q_med to "Khác"
    del_res = client.delete(f"/api/documents/{doc1_id}", params={"subject_id": subject_id})
    assert del_res.status_code == 200
    after_del = client.get(f"/api/subjects/{subject_id}/questions").json()
    assert after_del["total"] == 5
    after_groups = {g["chapter"]: g for g in after_del["groups"]}
    assert "Chương 1: Giới hạn" not in after_groups
    assert after_groups["Khác"]["total"] == 4
