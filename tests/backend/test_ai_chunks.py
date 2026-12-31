import asyncio
import hashlib
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from backend.app import ai_service, config, database
from backend.app.database import db_session
from backend.app.jobs import execute_job


def _create_subject(client, name: str = "Chunk Limit Subject") -> int:
    res = client.post("/api/subjects", json={"name": name, "icon": "📘", "color": "#6366f1"})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_ai_max_chunks_default_is_8():
    assert config.AI_MAX_CHUNKS == 8


@pytest.mark.anyio
async def test_generate_questions_caps_chunks_at_ai_max_chunks(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "chunks_cap.db"
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", tmp_path / "backups")
    database.init_db()

    captured_prompts: list[str] = []

    async def fake_call_gemini(user_prompt: str, model: str, api_key: str) -> str:
        captured_prompts.append(user_prompt)
        return (
            '[{"chunk_id": 1, "question": "Q1?", "options": ["A", "B", "C", "D"], '
            '"correct_index": 0, "explanation": "E", '
            '"why_wrong": ["", "Sai B", "Sai C", "Sai D"], '
            '"flashcard_front": "F", "flashcard_back": "B", '
            '"source_excerpt": "Content paragraph number 1", "bloom": "understand"}]'
        )

    monkeypatch.setattr(config, "AI_MAX_CHUNKS", 4)
    monkeypatch.setattr(ai_service, "_call_gemini", fake_call_gemini)

    chunks = [
        {"id": i, "heading": f"Section {i}", "content": f"Content paragraph number {i} with enough detail."}
        for i in range(1, 15)
    ]
    items, source, err = await ai_service.generate_questions_from_chunks(
        subject_name="DSA",
        chunks=chunks,
        count=1,
        ai_config={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake-key"},
    )

    assert err is None
    assert source == "gemini:gemini-3.5-flash-lite"
    assert len(items) == 1
    assert len(captured_prompts) == 1
    assert captured_prompts[0].count("--- CHUNK_ID:") == 4


def test_upload_job_picks_spread_chunks_across_document(client, monkeypatch):
    subj_id = _create_subject(client, "Upload Spread Test")
    paragraphs = [
        f"# Phần {i}\nĐoạn văn số {i} trình bày kiến thức chi tiết về chủ đề thứ {i} trong môn học này để kiểm thử chia đoạn."
        for i in range(24)
    ]
    content = "\n\n".join(paragraphs).encode("utf-8")
    sha256_hash = hashlib.sha256(content).hexdigest()
    upload_id = str(uuid.uuid4())

    res = client.post(
        "/api/uploads",
        files={"file": ("spread.md", content, "text/markdown")},
        data={"subject_id": subj_id, "upload_id": upload_id, "sha256": sha256_hash},
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    captured_chunks: list[list[dict]] = []

    async def fake_generate(subject_name, chunks, count, existing_questions=None, ai_config=None):
        captured_chunks.append(chunks)
        return (
            [
                {
                    "chunk_id": chunks[0]["id"],
                    "question": "Câu hỏi thử?",
                    "options": ["A", "B", "C", "D"],
                    "correct_index": 0,
                    "explanation": "Giải thích",
                    "flashcard_front": "Trước",
                    "flashcard_back": "Sau",
                    "source_excerpt": "Đoạn văn",
                }
            ],
            "offline-fallback",
            None,
        )

    monkeypatch.setattr(config, "AI_MAX_CHUNKS", 8)
    with patch("backend.app.jobs.generate_questions_from_chunks", side_effect=fake_generate):
        handled = asyncio.run(execute_job(job_id))
    assert handled is True
    assert len(captured_chunks) == 1

    picked = captured_chunks[0]
    assert len(picked) == 8

    with db_session() as conn:
        all_chunks = conn.execute(
            "SELECT id, chunk_index FROM chunks WHERE subject_id = ? ORDER BY chunk_index ASC",
            (subj_id,),
        ).fetchall()

    assert len(all_chunks) >= 20
    id_to_index = {r["id"]: r["chunk_index"] for r in all_chunks}
    picked_indices = [id_to_index[c["id"]] for c in picked]

    assert picked_indices == sorted(picked_indices)
    assert picked_indices[0] == 0
    assert picked_indices[-1] == len(all_chunks) - 1
    assert any(0 < idx < len(all_chunks) - 1 for idx in picked_indices)


def test_prefetch_job_keeps_least_used_order_and_caps_at_max_chunks(client, monkeypatch):
    subj_id = _create_subject(client, "Prefetch Order Test")

    with db_session(mode="immediate") as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count)
            VALUES ('user-0', ?, 'prefetch.txt', '/tmp/prefetch.txt', 'txt', 1000, 16)
            """,
            (subj_id,),
        )
        doc_id = doc_cur.lastrowid
        for idx in range(16):
            # Reverse times_used so later chunk_index has lower times_used
            times_used = 15 - idx
            conn.execute(
                """
                INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, heading, content, times_used)
                VALUES ('user-0', ?, ?, ?, ?, ?, ?)
                """,
                (subj_id, doc_id, idx, f"H{idx}", f"Nội dung chi tiết cho đoạn {idx}.", times_used),
            )

    res = client.post(f"/api/subjects/{subj_id}/prefetch", json={"days_ahead": 1})
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    captured_chunks: list[list[dict]] = []

    async def fake_generate(subject_name, chunks, count, existing_questions=None, ai_config=None):
        captured_chunks.append(chunks)
        return (
            [
                {
                    "chunk_id": chunks[0]["id"],
                    "question": "Câu hỏi prefetch?",
                    "options": ["A", "B", "C", "D"],
                    "correct_index": 0,
                    "explanation": "Giải thích",
                    "flashcard_front": "Trước",
                    "flashcard_back": "Sau",
                    "source_excerpt": "Nội dung",
                }
            ],
            "offline-fallback",
            None,
        )

    monkeypatch.setattr(config, "AI_MAX_CHUNKS", 8)
    with patch("backend.app.jobs.generate_questions_from_chunks", side_effect=fake_generate):
        handled = asyncio.run(execute_job(job_id))
    assert handled is True
    assert len(captured_chunks) == 1

    picked = captured_chunks[0]
    assert len(picked) == 8

    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, times_used FROM chunks WHERE subject_id = ?",
            (subj_id,),
        ).fetchall()
    usage_by_id = {r["id"]: r["times_used"] for r in rows}
    picked_usages = [usage_by_id[c["id"]] for c in picked]

    assert picked_usages == list(range(8))
