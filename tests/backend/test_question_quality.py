"""Tests for C24: question levels, chapter-stage mix, document-refusal & why_wrong validation, cross-check, migration v14, and GET /usage."""

from __future__ import annotations

import asyncio
import copy
import json
import unicodedata
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import ai_guard, ai_service, config, database, jobs, learning_config
from backend.app.auth import generate_token, get_token_expiration, hash_token
from backend.app.database import db_session
from backend.app.logic import question_mix, question_prompts, qvalidate
from backend.app.main import app

DEFAULT_MIXES: dict[str, dict[str, int]] = {
    "new": {"remember": 2, "understand": 2, "apply": 1},
    "learning": {"remember": 1, "understand": 2, "apply": 2},
    "known": {"remember": 0, "understand": 2, "apply": 3},
}


def _log_reviews(conn: Any) -> None:
    """The reviews behind every question with 3 repetitions: what makes it a remembered one (CONTRACT C29)."""
    for day in ("2026-12-01", "2026-12-08"):
        conn.execute(
            """INSERT INTO review_log (event_id, user_id, subject_id, question_id, result, mode, format, quality, local_date, answered_at, source)
               SELECT lower(hex(randomblob(16))), user_id, subject_id, id, 'correct', 'daily', 'quiz', 4, ?, ? || 'T05:00:00+00:00', 'live'
               FROM questions WHERE repetitions = 3""",
            (day, day),
        )


@pytest.fixture
def isolated_c24_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ai_guard.reset_breakers()
    ai_guard.reset_ollama_think_cache()
    db_path = tmp_path / "c24.db"
    backup_dir = tmp_path / "backups"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(jobs, "UPLOAD_DIR", upload_dir)
    database.init_db()
    with db_session(mode="immediate") as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-0', 'alice', 'h0')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash) VALUES ('user-1', 'bob', 'h1')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-0', 50, 10)"
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_settings (user_id, daily_gen_limit, questions_per_session) VALUES ('user-1', 50, 10)"
        )
    return db_path


def _auth_header_for(user_id: str) -> dict[str, str]:
    token = generate_token()
    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO auth_tokens (id, user_id, token_hash, device_name, created_at, expires_at, revoked)
            VALUES (?, ?, ?, 'C24Test', datetime('now'), ?, 0)
            """,
            (str(uuid.uuid4()), user_id, hash_token(token), get_token_expiration()),
        )
    return {"Authorization": f"Bearer {token}"}


def _patch_mock_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Any,
    *,
    captured_timeouts: list[Any] | None = None,
) -> None:
    real_async_client = httpx.AsyncClient

    def _factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        if captured_timeouts is not None:
            captured_timeouts.append(kwargs.get("timeout"))
        if "transport" not in kwargs:
            kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(ai_service.httpx, "AsyncClient", _factory)


def _valid_raw_item(chunk_id: int, **overrides: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "chunk_id": chunk_id,
        "bloom": "understand",
        "question": "Tìm kiếm nhị phân có độ phức tạp thời gian là bao nhiêu?",
        "options": ["O(1)", "O(log n)", "O(n)", "O(n^2)"],
        "correct_index": 1,
        "explanation": "Mỗi bước chia đôi không gian tìm kiếm nên số bước tỉ lệ với log2(n).",
        "why_wrong": [
            "Chỉ truy cập mảng theo chỉ số mới đạt O(1).",
            "",
            "O(n) là độ phức tạp của tìm kiếm tuần tự.",
            "Tìm kiếm không dùng hai vòng lặp lồng nhau nên không phải O(n^2).",
        ],
        "flashcard_front": "Độ phức tạp của tìm kiếm nhị phân?",
        "flashcard_back": "O(log n) trên mảng đã sắp xếp.",
        "source_excerpt": "độ phức tạp O(log n)",
    }
    item.update(overrides)
    return item


# ---------------------------------------------------------------------------
# 1. Pure question_mix & learning_config schema
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bloom", "expected"),
    [
        ("remember", "remember"),
        ("understand", "understand"),
        ("apply", "apply"),
        ("analyze", "apply"),
        ("evaluate", "apply"),
        ("create", "apply"),
        ("  Analyze ", "apply"),
        ("REMEMBER", "remember"),
        ("unknown", None),
        (None, None),
    ],
)
def test_level_of_bloom(bloom: str | None, expected: str | None) -> None:
    assert question_mix.level_of(bloom) == expected


@pytest.mark.parametrize(
    ("stats", "known_pct", "expected_stage"),
    [
        (None, 60, "new"),
        ({"name": "Ch1", "known": 0, "learning": 0, "total": 0}, 60, "new"),
        ({"name": "Ch1", "known": 0, "learning": 0, "total": 5}, 60, "new"),
        ({"name": "Ch1", "known": 0, "learning": 1, "total": 5}, 60, "learning"),
        ({"name": "Ch1", "known": 2, "learning": 0, "total": 5}, 60, "learning"),  # 40%
        ({"name": "Ch1", "known": 1, "learning": 0, "total": 2}, 60, "learning"),  # 50%
        ({"name": "Ch1", "known": 3, "learning": 0, "total": 5}, 60, "known"),     # 60%
        ({"name": "Ch1", "known": 59, "learning": 1, "total": 100}, 60, "learning"),
        ({"name": "Ch1", "known": 60, "learning": 0, "total": 100}, 60, "known"),
        ({"name": "Ch1", "known": 2, "learning": 1, "total": 4}, 50, "known"),     # 50% >= 50
        # Half goes up: 119 / 200 = 59.5% -> 60%
        ({"name": "Ch1", "known": 119, "learning": 0, "total": 200}, 60, "known"),
    ],
)
def test_stage_of_chapter(
    stats: dict[str, Any] | None, known_pct: int, expected_stage: str
) -> None:
    assert question_mix.stage_of_chapter(stats, known_chapter_pct=known_pct) == expected_stage


@pytest.mark.parametrize(
    ("stage", "count", "expected"),
    [
        # new (2/2/1), tie-break: understand > apply > remember
        ("new", 0, {"remember": 0, "understand": 0, "apply": 0}),
        ("new", 1, {"remember": 0, "understand": 1, "apply": 0}),
        ("new", 2, {"remember": 1, "understand": 1, "apply": 0}),
        ("new", 3, {"remember": 1, "understand": 1, "apply": 1}),
        ("new", 4, {"remember": 1, "understand": 2, "apply": 1}),
        ("new", 5, {"remember": 2, "understand": 2, "apply": 1}),
        ("new", 6, {"remember": 2, "understand": 3, "apply": 1}),
        ("new", 7, {"remember": 3, "understand": 3, "apply": 1}),
        # learning (1/2/2)
        ("learning", 0, {"remember": 0, "understand": 0, "apply": 0}),
        ("learning", 1, {"remember": 0, "understand": 1, "apply": 0}),
        ("learning", 2, {"remember": 0, "understand": 1, "apply": 1}),
        ("learning", 3, {"remember": 1, "understand": 1, "apply": 1}),
        ("learning", 4, {"remember": 1, "understand": 2, "apply": 1}),
        ("learning", 5, {"remember": 1, "understand": 2, "apply": 2}),
        ("learning", 6, {"remember": 1, "understand": 3, "apply": 2}),
        ("learning", 7, {"remember": 1, "understand": 3, "apply": 3}),
        # known (0/2/3)
        ("known", 0, {"remember": 0, "understand": 0, "apply": 0}),
        ("known", 1, {"remember": 0, "understand": 0, "apply": 1}),
        ("known", 2, {"remember": 0, "understand": 1, "apply": 1}),
        ("known", 3, {"remember": 0, "understand": 1, "apply": 2}),
        ("known", 4, {"remember": 0, "understand": 2, "apply": 2}),
        ("known", 5, {"remember": 0, "understand": 2, "apply": 3}),
        ("known", 6, {"remember": 0, "understand": 2, "apply": 4}),
        ("known", 7, {"remember": 0, "understand": 3, "apply": 4}),
    ],
)
def test_split_levels_table_0_to_7(
    stage: str, count: int, expected: dict[str, int]
) -> None:
    actual = question_mix.split_levels(count, DEFAULT_MIXES[stage])
    assert actual == expected
    assert sum(actual.values()) == count


def test_plan_round_robin_across_chapters_and_sums_by_stage() -> None:
    # Chunk chapters in chunk order: Ch1, Ch2, Ch1 (duplicate), Ch3
    # Distinct chapters in order: Ch1, Ch2, Ch3
    # count = 5 -> Ch1:2, Ch2:2, Ch3:1
    stages = {"Ch1": "new", "Ch2": "learning", "Ch3": "known"}
    result = question_mix.plan(
        5,
        ["Ch1", "Ch2", "Ch1", "Ch3"],
        stages,
        mixes=DEFAULT_MIXES,
    )
    assert result == {
        "new": {"remember": 1, "understand": 1, "apply": 0},
        "learning": {"remember": 0, "understand": 1, "apply": 1},
        "known": {"remember": 0, "understand": 0, "apply": 1},
    }

    # Unknown chapters default to "new": ChX + ChY -> 5 questions in stage "new" -> 2/2/1
    assert question_mix.plan(5, ["ChX", "ChY"], {}, mixes=DEFAULT_MIXES) == {
        "new": {"remember": 2, "understand": 2, "apply": 1}
    }
    assert question_mix.plan(0, ["Ch1"], stages, mixes=DEFAULT_MIXES) == {}
    assert question_mix.plan(5, [], stages, mixes=DEFAULT_MIXES) == {}


def test_learning_config_c24_keys_and_schema(tmp_path: Path) -> None:
    cfg = learning_config.load_learning_config()
    assert cfg["known_chapter_pct"] == 60
    assert cfg["question_mix_new"] == {"remember": 2, "understand": 2, "apply": 1}
    assert cfg["question_mix_learning"] == {"remember": 1, "understand": 2, "apply": 2}
    assert cfg["question_mix_known"] == {"remember": 0, "understand": 2, "apply": 3}
    assert cfg["ai_max_output_tokens"] == {
        "generate_questions": 6144,
        "check_questions": 2048,
        "test_connection": 2,
    }

    # Sum of mix weights must be >= 1
    bad_sum = copy.deepcopy(cfg)
    bad_sum["question_mix_new"] = {"remember": 0, "understand": 0, "apply": 0}
    p = tmp_path / "bad_sum.json"
    p.write_text(json.dumps(bad_sum), encoding="utf-8")
    with pytest.raises(learning_config.LearningConfigError, match="question_mix_new"):
        learning_config.load_learning_config(p)

    # Negative weight rejected
    bad_neg = copy.deepcopy(cfg)
    bad_neg["question_mix_known"]["apply"] = -1
    p_neg = tmp_path / "bad_neg.json"
    p_neg.write_text(json.dumps(bad_neg), encoding="utf-8")
    with pytest.raises(learning_config.LearningConfigError, match="question_mix_known.apply"):
        learning_config.load_learning_config(p_neg)

    # known_chapter_pct bounds & type
    bad_pct = copy.deepcopy(cfg)
    bad_pct["known_chapter_pct"] = 101
    p_pct = tmp_path / "bad_pct.json"
    p_pct.write_text(json.dumps(bad_pct), encoding="utf-8")
    with pytest.raises(learning_config.LearningConfigError, match="known_chapter_pct"):
        learning_config.load_learning_config(p_pct)


# ---------------------------------------------------------------------------
# 2. qvalidate: asks_about_document, why_wrong, explanation format, caps
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Theo tài liệu, TCP hoạt động ở tầng nào?",
        "  THEO   tài\nliệu   trên thì giao thức nào nhanh hơn?",
        unicodedata.normalize("NFD", "Theo tài liệu, độ phức tạp là gì?"),
        "Trong tài liệu này, khái niệm nào đúng?",
        "Trong tài liệu, thuật toán nào được dùng?",
        "Nội dung tài liệu trình bày phương pháp nào?",
        "Đoạn trích trên nói về chủ đề gì?",
        "Khái niệm nào được nhắc đến ở đây?",
        "Ý nào dưới đây được đề cập?",
        "Quy trình được mô tả gồm bao nhiêu bước?",
        "Tác giả nói gì về bộ nhớ đệm?",
        "Theo tác giả, nguyên nhân chính là gì?",
        "Theo trang 12, hàng đợi là gì?",
        "Theo slide 3, hàng đợi là gì?",
        "Tài liệu trình bày những thuật toán nào?",
        "Tài liệu này nêu mấy bước?",
        "Bài giảng đề cập đến những loại hàng đợi nào?",
        "Thuật toán nào mà tài liệu đã giới thiệu các bước?",
        "Tài liệu mô tả những thành phần nào của CPU?",
        "Chương này nói về chủ đề gì?",
        "Quy trình nào được mô tả trong slide 4?",
        "Theo bài giảng, vì sao cần cân bằng cây?",
        "Dựa vào tài liệu, hãy chọn phát biểu đúng.",
        "Dựa trên nội dung bài học, đâu là nhược điểm của mảng?",
        "Căn cứ vào đoạn văn, bước tiếp theo là gì?",
        "Trong bài giảng, ví dụ nào minh hoạ cho đệ quy?",
        "Văn bản nói về vấn đề gì?",
        "Tài liệu giới thiệu thuật toán nào?",
        "Bài giảng giải thích cấu trúc dữ liệu nào?",
        "The document presents which algorithms?",
        "Which algorithms does the document present?",
        "According to the document, what is ACID?",
        "As mentioned in the passage, why use an index?",
        "What does the author say about caching?",
        "Based on the excerpt, which option is correct?",
        "Described in the document as a stateless protocol?",
    ],
)
def test_asks_about_document_refuses_meta_questions(text: str) -> None:
    assert qvalidate.asks_about_document(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "Trong tài liệu HTML, thẻ nào dùng để tạo tiêu đề lớn nhất?",
        "Viết hàm đếm số từ trong văn bản tiếng Việt.",
        "Tài liệu thiết kế dùng để làm gì trong quy trình phần mềm?",
        "Câu nào mô tả đúng nguyên lý hoạt động của hàng đợi?",
        "Trong tài liệu XML, phần tử gốc có vai trò gì?",
        "Cấp phát bộ nhớ theo trang có ưu điểm gì so với theo đoạn?",
        "Khi trang này không có trong RAM, hệ điều hành làm gì?",
        "Chuyển động thẳng đều được mô tả bằng phương trình nào?",
        "Trạng thái của hệ lượng tử được mô tả bởi hàm nào?",
        "Tài liệu mô tả yêu cầu phần mềm gồm những phần nào?",
        "Tài liệu mô tả giao diện lập trình được gọi là gì?",
        "Tài liệu mô tả kiến trúc thuộc loại tài liệu nào?",
        "Khi soạn tài liệu trình bày phương án thiết kế, cần có mục nào?",
        "Chương trình bày kết quả sai khi biến chưa khởi tạo vì sao?",
        "Dựa vào đoạn mã sau, biến x có giá trị bao nhiêu?",
        "Dựa trên bảng băm, thao tác tìm kiếm mất bao lâu?",
        "Trong bài toán cái túi, vì sao tham lam không luôn tối ưu?",
        "Sắp xếp theo chương trình con nào nhanh hơn?",
        "Văn bản được mã hoá UTF-8 dùng mấy byte cho chữ ă?",
        "In MongoDB, how is a document stored?",
        "Thuật toán KMP tìm kiếm chuỗi trong văn bản như thế nào?",
        "So sánh tài liệu đặc tả yêu cầu và tài liệu thiết kế hệ thống.",
        "Which HTML document tag defines the main heading?",
        "How do you count words in a text file using Python?",
        "What is a software design document used for?",
        "Which elements does the document tree contain?",
        "Phép gán b = a với list trong Python tạo ra hiệu ứng gì?",
    ],
)
def test_asks_about_document_allows_domain_questions(text: str) -> None:
    assert qvalidate.asks_about_document(text) is False


# Fish's closed list of 25/12: a question about the document itself goes, a question about the subject stays.
ABOUT_THE_DOCUMENT = (
    "Tài liệu giới thiệu thuật toán nào?",
    "Tài liệu giới thiệu thuật toán nào sau đây?",
    "Tài liệu giới thiệu những thuật toán nào sau đây?",
    "Tài liệu trình bày thuật toán nào dưới đây?",
    "Tài liệu mô tả thuật toán nào trong các lựa chọn sau?",
    "Tài liệu đã giới thiệu cấu trúc dữ liệu nào?",
    "Tài liệu liệt kê mấy bước?",
    "Tài liệu dùng ví dụ nào để minh hoạ?",
    "Tài liệu lấy ví dụ gì về đệ quy?",
    "Bài giảng giải thích khái niệm nào đầu tiên?",
    "Bài giảng phân loại thuật toán sắp xếp thành mấy nhóm?",
    "Giáo trình định nghĩa độ phức tạp như thế nào?",
    "Slide liệt kê những ưu điểm nào của merge sort?",
    "Bài học giới thiệu mấy loại hàng đợi?",
    "Thuật toán nào được tài liệu giới thiệu?",
    "Thuật toán nào được giới thiệu trong tài liệu?",
    "Khái niệm nào được nhắc đến trong bài?",
    "Khái niệm nào xuất hiện trong tài liệu?",
    "Ví dụ nào được tài liệu sử dụng?",
    "Theo tài liệu, độ phức tạp của heap sort là gì?",
    "Dựa vào đoạn trích, kết luận nào đúng?",
    "Tác giả cho rằng điều gì về đệ quy?",
    "Mục đích của tài liệu là gì?",
    "Nội dung chính của bài đọc là gì?",
    "Chủ đề của tài liệu là gì?",
    "Which algorithms does the document present?",
    "Which algorithms did the document present?",
    "Which algorithm is presented in the document?",
    "Which algorithms are covered in this document?",
    "What does the document say about heaps?",
    "What did the text describe as the worst case?",
    "What has the document introduced as the first step?",
    "Which example does the lecture use?",
    "The document lists which steps?",
    "According to the text, what is a heap?",
    "What is the main idea of the passage?",
    "What is the document about?",
    "As mentioned, what is the base case?",
    "Which topics will the lecture cover?",
)
ABOUT_THE_SUBJECT = (
    "Tài liệu đặc tả yêu cầu phần mềm (SRS) dùng để làm gì?",
    "Tài liệu mô tả yêu cầu gồm những phần nào?",
    "Tài liệu thiết kế khác tài liệu yêu cầu ở điểm nào?",
    "Ai chịu trách nhiệm viết tài liệu đặc tả yêu cầu?",
    "Khi nào cần cập nhật tài liệu API?",
    "Trong hợp đồng, văn bản nào có giá trị pháp lý cao nhất?",
    "Văn bản quy phạm pháp luật nào do Quốc hội ban hành?",
    "Quan hệ giữa các bảng được mô tả bằng sơ đồ nào?",
    "Thuật toán nào sắp xếp ổn định?",
    "Thuật toán nào dưới đây có độ phức tạp O(n log n) trong mọi trường hợp?",
    "Lệnh nào liệt kê các tệp trong thư mục?",
    "Hàm nào giới thiệu một biến mới vào phạm vi khối?",
    "Ngôn ngữ nào dùng để mô tả cấu trúc trang web?",
    "Chuyển trang theo trang bộ nhớ (paging) giải quyết vấn đề gì?",
    "Trợ từ nào dùng để nêu chủ đề của câu?",
    "Khái niệm nào mô tả đúng nhất tính đóng gói?",
    "Chế tài nào áp dụng khi vi phạm hành chính?",
    "Đoạn code sau in ra gì?",
    "Bài toán cái túi thuộc lớp nào?",
    "Trong lập trình động, bước nào phải làm trước?",
    "Which HTTP method creates a new document in a REST API?",
    "Which index speeds up a full-text search over a document collection?",
    "What does the DOM represent in a web page?",
    "Which tag introduces a new paragraph of text?",
    "What does the text-align property change?",
    "Which data structure does BFS use?",
    "Which algorithm does the compiler use to allocate registers?",
    "What did Dijkstra's algorithm assume about edge weights?",
    "Which SQL clause lists the columns to return?",
    "What is a design document used for in software engineering?",
)


def _kept(question: str) -> int:
    chunk = {"id": 1, "content": "Tìm kiếm nhị phân có độ phức tạp O(log n)."}
    return len(qvalidate.validate_ai_questions([_valid_raw_item(1, question=question)], [chunk]))


@pytest.mark.parametrize("text", ABOUT_THE_DOCUMENT)
def test_a_question_about_the_document_is_dropped(text: str) -> None:
    assert _kept(text) == 0


@pytest.mark.parametrize("text", ABOUT_THE_SUBJECT)
def test_a_question_about_the_subject_is_kept(text: str) -> None:
    assert _kept(text) == 1


def test_qvalidate_why_wrong_explanation_format_and_document_fields() -> None:
    chunks = [
        {
            "id": 1,
            "content": "Thuật toán tìm kiếm nhị phân có độ phức tạp O(log n) trên mảng đã sắp xếp.",
        }
    ]
    raw_items = [
        _valid_raw_item(1),
        # Missing why_wrong -> dropped
        {k: v for k, v in _valid_raw_item(1, question="Q missing why_wrong?").items() if k != "why_wrong"},
        # Wrong option missing reason -> dropped
        _valid_raw_item(
            1,
            question="Q empty wrong reason?",
            why_wrong=["", "", "Reason C", "Reason D"],
        ),
        # why_wrong length != 4 -> dropped
        _valid_raw_item(1, question="Q 3 why_wrong?", why_wrong=["A", "", "C"]),
        # Document reference in option -> dropped
        _valid_raw_item(
            1,
            question="Hàng đợi hoạt động ra sao?",
            options=["FIFO", "LIFO theo tài liệu", "LRU", "Random"],
            correct_index=0,
        ),
        # Document reference in flashcard_front -> dropped
        _valid_raw_item(
            1,
            question="Ngăn xếp hoạt động theo nguyên tắc nào?",
            flashcard_front="Theo đoạn trích, ngăn xếp là gì?",
        ),
        # Document reference in flashcard_back -> dropped
        _valid_raw_item(
            1,
            question="Cây nhị phân có tính chất gì?",
            flashcard_back="Được mô tả là cây bậc 2.",
        ),
    ]

    valid = qvalidate.validate_ai_questions(raw_items, chunks)
    assert len(valid) == 1
    expected_expl = (
        "Mỗi bước chia đôi không gian tìm kiếm nên số bước tỉ lệ với log2(n).\n\n"
        "Vì sao các lựa chọn khác sai:\n"
        "- O(1): Chỉ truy cập mảng theo chỉ số mới đạt O(1).\n"
        "- O(n): O(n) là độ phức tạp của tìm kiếm tuần tự.\n"
        "- O(n^2): Tìm kiếm không dùng hai vòng lặp lồng nhau nên không phải O(n^2)."
    )
    assert valid[0]["explanation"] == expected_expl


def test_qvalidate_caps_per_stage_and_level_keeping_order() -> None:
    chunks = [
        {"id": 1, "content": "Kiến thức chương 1 về cấu trúc dữ liệu cơ bản."},
        {"id": 2, "content": "Kiến thức chương 2 về thuật toán sắp xếp nâng cao."},
    ]
    raw_items = [
        _valid_raw_item(1, question="N-R1?", bloom="remember", source_excerpt="Kiến thức chương 1"),
        _valid_raw_item(1, question="N-R2?", bloom="remember", source_excerpt="Kiến thức chương 1"),
        _valid_raw_item(1, question="N-U1?", bloom="understand", source_excerpt="Kiến thức chương 1"),
        _valid_raw_item(2, question="K-R1?", bloom="remember", source_excerpt="Kiến thức chương 2"),
        _valid_raw_item(2, question="K-A1?", bloom="analyze", source_excerpt="Kiến thức chương 2"),
        _valid_raw_item(2, question="K-A2?", bloom="evaluate", source_excerpt="Kiến thức chương 2"),
        _valid_raw_item(2, question="K-A3?", bloom="create", source_excerpt="Kiến thức chương 2"),
    ]
    caps = {
        "new": {"remember": 1, "understand": 1, "apply": 0},
        "known": {"remember": 0, "understand": 0, "apply": 2},
    }
    chunk_stages = {1: "new", 2: "known"}

    valid = qvalidate.validate_ai_questions(
        raw_items,
        chunks,
        stage_level_caps=caps,
        chunk_stages=chunk_stages,
    )
    assert [it["question"] for it in valid] == ["N-R1?", "N-U1?", "K-A1?", "K-A2?"]


# ---------------------------------------------------------------------------
# 3. Stages from progress_page.chapters_by_subject + CÂU CẦN TẠO + estimate
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_prompt_stages_from_progress_page_regen_and_estimate(
    isolated_c24_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with db_session(mode="immediate") as conn:
        s_cur = conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-0', 'DSA')")
        subj_id = int(s_cur.lastrowid)
        d_cur = conn.execute(
            "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type) VALUES ('user-0', ?, 'dsa.txt', '/tmp/dsa.txt', 'txt')",
            (subj_id,),
        )
        doc_id = int(d_cur.lastrowid)
        c1 = int(
            conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 0, 'Ch1', 'H1', 'Nội dung chương 1 về mảng.')",
                (subj_id, doc_id),
            ).lastrowid
        )
        c2 = int(
            conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 1, 'Ch2', 'H2', 'Nội dung chương 2 về cây.')",
                (subj_id, doc_id),
            ).lastrowid
        )
        c3 = int(
            conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 2, 'Ch3', 'H3', 'Nội dung chương 3 về đồ thị.')",
                (subj_id, doc_id),
            ).lastrowid
        )
        # Ch1 -> 0 learning, 0 known (new); Ch2 -> learning (rep=1); Ch3 -> known (3/4 = 75% >= 60%)
        conn.execute(
            "INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, repetitions) VALUES ('user-0', ?, ?, 'Ch2 Q1', '[\"A\",\"B\",\"C\",\"D\"]', 0, 'E', 'F', 'B', 1)",
            (subj_id, c2),
        )
        for idx in range(4):
            rep = 3 if idx < 3 else 0
            conn.execute(
                "INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, repetitions) VALUES ('user-0', ?, ?, ?, '[\"A\",\"B\",\"C\",\"D\"]', 0, 'E', 'F', 'B', ?)",
                (subj_id, c3, f"Ch3 Q{idx}", rep),
            )
        _log_reviews(conn)
        # Other user's data must not interfere
        s_other = int(conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-1', 'DSA')").lastrowid)
        conn.execute(
            "INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, repetitions) VALUES ('user-1', ?, ?, 'Other Q', '[\"A\",\"B\",\"C\",\"D\"]', 0, 'E', 'F', 'B', 3)",
            (s_other, c1),
        )

    chunks = [
        {"id": c1, "chapter": "Ch1", "heading": "H1", "content": "Nội dung chương 1 về mảng."},
        {"id": c2, "chapter": "Ch2", "heading": "H2", "content": "Nội dung chương 2 về cây."},
        {"id": c3, "chapter": "Ch3", "heading": "H3", "content": "Nội dung chương 3 về đồ thị."},
        {"id": 99999, "chapter": "ChUnknown", "heading": "HX", "content": "Chunk chưa lưu DB."},
    ]

    # count=6 across 4 chapters (Ch1=new, Ch2=learning, Ch3=known, ChUnknown=new):
    # RR: Ch1(+1 new), Ch2(+1 learning), Ch3(+1 known), ChUnknown(+1 new), Ch1(+1 new), Ch2(+1 learning)
    # totals: new=3 -> 1/1/1, learning=2 -> 0/1/1, known=1 -> 0/0/1
    captured_prompts: list[str] = []
    captured_prompt_chars: list[int] = []

    orig_run_ai_call = ai_guard.run_ai_call

    async def spy_run_ai_call(**kwargs: Any) -> Any:
        captured_prompt_chars.append(kwargs["prompt_chars"])
        return await orig_run_ai_call(**kwargs)

    monkeypatch.setattr(ai_guard, "run_ai_call", spy_run_ai_call)

    call_idx = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_idx
        call_idx += 1
        body = json.loads(request.content.decode("utf-8"))
        text = body["contents"][0]["parts"][0]["text"]
        captured_prompts.append(text)
        if call_idx == 1:
            # Truncated generation -> triggers regeneration with reduced count max(1, 6 // 3) = 2
            return httpx.Response(
                200,
                json={"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "["}]}}]},
            )
        # Regeneration (count=2 -> RR Ch1(new=1), Ch2(learning=1) -> new: 0/1/0, learning: 0/1/0)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        [
                                            _valid_raw_item(
                                                c1,
                                                bloom="understand",
                                                question="Mảng có tính chất gì?",
                                                source_excerpt="Nội dung chương 1 về mảng",
                                            )
                                        ]
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    _patch_mock_transport(monkeypatch, handler)

    expected_chars = ai_service.estimate_generation_prompt_chars("DSA", chunks, 6, None)
    items, source, err = await ai_service.generate_questions_from_chunks(
        "DSA",
        chunks,
        6,
        ai_config={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake"},
    )
    assert err is None
    assert source == "gemini:gemini-3.5-flash-lite"
    assert len(items) == 1
    assert call_idx == 2  # gen -> truncated -> regen (no apply items -> no cross-check)

    assert captured_prompt_chars[0] == expected_chars
    gen_prompt = captured_prompts[0]
    assert "CÂU CẦN TẠO" in gen_prompt
    assert f"{c1}, 99999" in gen_prompt
    assert "1 câu nhớ, 1 câu hiểu, 1 câu vận dụng" in gen_prompt
    assert "0 câu nhớ, 1 câu hiểu, 1 câu vận dụng" in gen_prompt
    assert "0 câu nhớ, 0 câu hiểu, 1 câu vận dụng" in gen_prompt

    regen_prompt = captured_prompts[1]
    assert "CÂU CẦN TẠO" in regen_prompt
    assert "0 câu nhớ, 1 câu hiểu, 0 câu vận dụng" in regen_prompt
    assert captured_prompt_chars[1] == ai_service.estimate_generation_prompt_chars("DSA", chunks, 2, None)
    assert len(question_prompts.GENERATE_PROMPT) > 0


# ---------------------------------------------------------------------------
# 4. Cross-check payloads (all 3 providers), timeouts, and all outcomes
# ---------------------------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize("provider", ["gemini", "openai", "ollama"])
async def test_crosscheck_payload_all_3_providers_temp0_no_leaks_and_timeouts(
    isolated_c24_db: Path, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    chunks = [
        {"id": 1, "chapter": "Ch1", "content": "Phép gán trong Python tạo tham chiếu tới cùng đối tượng."}
    ]
    requests_seen: list[dict[str, Any]] = []
    timeouts_seen: list[Any] = []

    secret_explanation = "SECRET_EXPL_SHOULD_NOT_BE_SENT"
    secret_why_wrong = ["SECRET_WW_0", "", "SECRET_WW_2", "SECRET_WW_3"]
    secret_front = "SECRET_CARD_FRONT"
    secret_back = "SECRET_CARD_BACK"
    secret_excerpt = "Phép gán trong Python tạo tham chiếu"

    gen_items = [
        _valid_raw_item(
            1,
            bloom="remember",
            question="Câu nhớ không cần kiểm chéo?",
            source_excerpt=secret_excerpt,
        ),
        _valid_raw_item(
            1,
            bloom="apply",
            question="Đoạn code a=[1]; b=a; b.append(2); print(len(a)) in ra gì?",
            options=["1", "2", "3", "Lỗi"],
            correct_index=1,
            explanation=secret_explanation,
            why_wrong=secret_why_wrong,
            flashcard_front=secret_front,
            flashcard_back=secret_back,
            source_excerpt=secret_excerpt,
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        requests_seen.append(body)
        is_gen = len(requests_seen) == 1
        text = json.dumps(gen_items if is_gen else [{"id": 1, "steps": "b trỏ cùng list với a", "answer": 1}])
        if provider == "gemini":
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": text}]}}],
                    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 40},
                },
            )
        if provider == "openai":
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": text}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 40},
                },
            )
        return httpx.Response(
            200,
            json={"message": {"content": text}, "prompt_eval_count": 100, "eval_count": 40},
        )

    _patch_mock_transport(monkeypatch, handler, captured_timeouts=timeouts_seen)

    cfg = {
        "provider": provider,
        "model": "gpt-4o-mini" if provider == "openai" else ("qwen2.5:7b" if provider == "ollama" else "gemini-3.5-flash-lite"),
        "base_url": "https://api.openai.com/v1" if provider == "openai" else ("http://localhost:11434" if provider == "ollama" else None),
        "api_key": "fake-key",
    }
    items, _source, err = await ai_service.generate_questions_from_chunks(
        "Python", chunks, 5, ai_config=cfg, today="2026-12-24"
    )
    assert err is None
    assert len(items) == 2
    assert len(requests_seen) == 2

    # Timeouts: gen 90 (Ollama 180), check 45 (Ollama 60)
    expected_timeouts = [180.0, 60.0] if provider == "ollama" else [90.0, 45.0]
    assert timeouts_seen == expected_timeouts

    check_req = requests_seen[1]
    serialized = json.dumps(check_req, ensure_ascii=False)
    for forbidden in (
        secret_explanation,
        "SECRET_WW_0",
        "SECRET_WW_2",
        secret_front,
        secret_back,
        secret_excerpt,
        "correct_index",
        "why_wrong",
        "flashcard",
        "source_excerpt",
    ):
        assert forbidden not in serialized

    if provider == "gemini":
        assert check_req["generationConfig"]["temperature"] == 0
        assert check_req["generationConfig"]["maxOutputTokens"] == 2048
        assert question_prompts.CHECK_PROMPT in check_req["contents"][0]["parts"][0]["text"]
        assert requests_seen[0]["generationConfig"]["maxOutputTokens"] == 6144
    elif provider == "openai":
        assert check_req["temperature"] == 0
        assert check_req["max_completion_tokens"] == 2048
        assert check_req["messages"][0]["content"] == question_prompts.CHECK_PROMPT
        assert requests_seen[0]["max_completion_tokens"] == 6144
    else:
        assert check_req["options"]["temperature"] == 0
        assert check_req["options"]["num_predict"] == 2048
        assert check_req["messages"][0]["content"] == question_prompts.CHECK_PROMPT
        assert requests_seen[0]["options"]["num_predict"] == 6144

    with db_session() as conn:
        rows = conn.execute("SELECT task_type FROM ai_usage ORDER BY id").fetchall()
    assert [r["task_type"] for r in rows] == ["generate_questions", "check_questions"]


@pytest.mark.parametrize(
    "text",
    [
        'I cannot solve this. Example only: [{"id": 1, "answer": 2}]',
        '[{"id": 1, "answer": 2}] là ví dụ, tôi không giải được.',
        '```json\n[{"id": 1, "answer": 2}]\n``` Tôi không chắc.',
        '{"error": "refused", "examples": [{"id": 1, "answer": 2}]}',
        '{"id": 1, "answer": 2}',
        '{"example": [{"id": 1, "answer": 2}]}',
        '["Example only, I cannot solve this.", {"id": 1, "answer": 2}]',
        '[{"id": 1, "answer": 2}, null]',
        '[{"id": 1, "answer": 2}, {"note": "chỉ là ví dụ"}]',
        '[{"id": 1, "answer": 2}, {"id": 2, "answer": "không giải được"}]',
        '[{"id": 1, "answer": 2}, {"id": 2, "answer": 4}]',
        '[{"id": 1, "answer": 2, "note": "chỉ là ví dụ, tôi không giải được"}]',
        '[[{"id": 1, "answer": 2}]]',
        "Tôi không trả lời được.",
        "",
    ],
)
def test_crosscheck_reply_with_anything_but_answers_is_no_answer(text: str) -> None:
    with pytest.raises((ValueError, TypeError)):
        ai_service._parse_crosscheck_answers(text)


@pytest.mark.parametrize(
    "text",
    [
        '[{"id": 1, "steps": "ok", "answer": 2}]',
        ' ```json\n[{"id": 1, "steps": "ok", "answer": 2}]\n```\n',
        '{"answers": [{"id": 1, "steps": "ok", "answer": 2}]}',  # a JSON mode that only writes objects
    ],
)
def test_crosscheck_reply_of_answers_only_is_read(text: str) -> None:
    assert ai_service._parse_crosscheck_answers(text) == {1: 2}


@pytest.mark.anyio
@pytest.mark.parametrize("file_a_used_up", [True, False])
async def test_crosscheck_counts_for_the_file_of_its_questions(
    isolated_c24_db: Path, monkeypatch: pytest.MonkeyPatch, file_a_used_up: bool
) -> None:
    """A batch of two files, the application question comes from file A: its check needs room in the limit of A (C17)."""
    text = "Nội dung mẫu về cấu trúc dữ liệu."
    chunks = []
    with db_session(mode="immediate") as conn:
        s_id = int(conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-0', 'DSA')").lastrowid)
        docs = []
        for n in range(2):
            docs.append(int(conn.execute(
                "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type) VALUES ('user-0', ?, ?, '/tmp/d.txt', 'txt')",
                (s_id, f"{n}.txt"),
            ).lastrowid))
            c_id = int(conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 0, 'Ch1', 'H', ?)",
                (s_id, docs[n], text),
            ).lastrowid)
            chunks.append({"id": c_id, "chapter": "Ch1", "content": text})
        if file_a_used_up:
            conn.execute(
                "INSERT INTO ai_usage (user_id, usage_date, document_id, provider, model, input_tokens, output_tokens, estimated) VALUES ('user-0', ?, ?, 'gemini', 'm', 60000, 0, 0)",
                (ai_guard.resolve_usage_date(None), docs[0]),
            )
    gen_items = [
        _valid_raw_item(chunks[1]["id"], bloom="understand", question="Câu hiểu của tài liệu B?", source_excerpt="Nội dung mẫu"),
        _valid_raw_item(chunks[0]["id"], bloom="apply", question="Câu vận dụng của tài liệu A?", correct_index=1, source_excerpt="Nội dung mẫu"),
    ]
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        reply = [{"id": 1, "steps": "ok", "answer": 1}] if sent else gen_items
        sent.append(request.url.path)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]})

    _patch_mock_transport(monkeypatch, handler)
    items, _source, err = await ai_service.generate_questions_from_chunks(
        "DSA", chunks, 5, ai_config={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake"}
    )
    assert err is None
    with db_session() as conn:
        checks = [r["document_id"] for r in conn.execute("SELECT document_id FROM ai_usage WHERE task_type = 'check_questions'")]
    names = [it["question"] for it in items]
    if file_a_used_up:
        assert (len(sent), checks, names) == (1, [], ["Câu hiểu của tài liệu B?"])
    else:
        assert (len(sent), checks, names) == (2, [docs[0]], ["Câu hiểu của tài liệu B?", "Câu vận dụng của tài liệu A?"])


@pytest.mark.anyio
async def test_crosscheck_filtering_right_diff_minus1_missing_duplicate_conflict(
    isolated_c24_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chunks = [{"id": 1, "chapter": "Ch1", "content": "Nội dung mẫu về cấu trúc dữ liệu."}]
    # count=5 on new chapter: remember=2, understand=2, apply=1 -> wait, we need 5 apply questions!
    # Make Ch1 "known" (or test validate + cross-check with count=10 on known -> 0/4/6 -> 6 apply slots!)
    with db_session(mode="immediate") as conn:
        s_id = int(conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-0', 'DSA')").lastrowid)
        d_id = int(
            conn.execute(
                "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type) VALUES ('user-0', ?, 'd.txt', '/tmp/d.txt', 'txt')",
                (s_id,),
            ).lastrowid
        )
        c_id = int(
            conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 0, 'Ch1', 'H1', 'Nội dung mẫu về cấu trúc dữ liệu.')",
                (s_id, d_id),
            ).lastrowid
        )
        conn.execute(
            "INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, repetitions) VALUES ('user-0', ?, ?, 'Seed', '[\"A\",\"B\",\"C\",\"D\"]', 0, 'E', 'F', 'B', 3)",
            (s_id, c_id),
        )
        _log_reviews(conn)
    chunks = [{"id": c_id, "chapter": "Ch1", "content": "Nội dung mẫu về cấu trúc dữ liệu."}]

    gen_items = [
        _valid_raw_item(c_id, bloom="apply", question="Q1 right?", correct_index=1, source_excerpt="Nội dung mẫu"),
        _valid_raw_item(c_id, bloom="analyze", question="Q2 wrong ans?", correct_index=2, source_excerpt="Nội dung mẫu"),
        _valid_raw_item(c_id, bloom="evaluate", question="Q3 minus1?", correct_index=0, source_excerpt="Nội dung mẫu"),
        _valid_raw_item(c_id, bloom="create", question="Q4 missing id?", correct_index=3, source_excerpt="Nội dung mẫu"),
        _valid_raw_item(c_id, bloom="apply", question="Q5 conflict dup?", correct_index=1, source_excerpt="Nội dung mẫu"),
    ]

    check_resp = [
        {"id": 1, "steps": "ok", "answer": 1},        # right -> KEEP
        {"id": 2, "steps": "diff", "answer": 0},      # different -> DROP
        {"id": 3, "steps": "ambig", "answer": -1},    # -1 -> DROP
        # id 4 missing -> DROP
        {"id": 5, "steps": "first", "answer": 1},     # matches...
        {"id": 5, "steps": "second", "answer": 2},    # ...then conflicts -> DROP
    ]

    call_n = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_n
        call_n += 1
        text = json.dumps(gen_items if call_n == 1 else check_resp)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    _patch_mock_transport(monkeypatch, handler)

    items, source, err = await ai_service.generate_questions_from_chunks(
        "DSA",
        chunks,
        10,  # known: 0 remember, 4 understand, 6 apply
        ai_config={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake"},
    )
    assert err is None
    assert source == "gemini:gemini-3.5-flash-lite"
    assert [it["question"] for it in items] == ["Q1 right?"]


@pytest.mark.anyio
async def test_no_application_question_makes_no_crosscheck_call(
    isolated_c24_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chunks = [{"id": 1, "chapter": "Ch1", "content": "Nội dung chương 1 về bộ nhớ."}]
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        [
                                            _valid_raw_item(
                                                1,
                                                bloom="understand",
                                                question="Bộ nhớ đệm hoạt động thế nào?",
                                                source_excerpt="Nội dung chương 1",
                                            )
                                        ]
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    _patch_mock_transport(monkeypatch, handler)
    items, _source, err = await ai_service.generate_questions_from_chunks(
        "OS",
        chunks,
        2,
        ai_config={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake"},
    )
    assert err is None
    assert len(items) == 1
    assert calls == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("failure_kind", "expected_code"),
    [
        ("all_refused", "BAD_OUTPUT"),
        ("broken_json", "BAD_OUTPUT"),
        ("truncated", "TRUNCATED"),
        ("token_budget", "TOKEN_BUDGET"),
        ("breaker_open", "NETWORK"),
        ("ai_busy", "AI_BUSY"),
        ("network_after_send", "NETWORK"),
    ],
)
@pytest.mark.parametrize("has_other_questions", [True, False])
async def test_crosscheck_failure_modes_with_and_without_other_questions(
    isolated_c24_db: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_kind: str,
    expected_code: str,
    has_other_questions: bool,
) -> None:
    with db_session(mode="immediate") as conn:
        s_id = int(conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-0', 'DSA')").lastrowid)
        d_id = int(
            conn.execute(
                "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type) VALUES ('user-0', ?, 'd.txt', '/tmp/d.txt', 'txt')",
                (s_id,),
            ).lastrowid
        )
        c_id = int(
            conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 0, 'Ch1', 'H1', 'Nội dung mẫu về cấu trúc dữ liệu đủ dài để tạo offline fallback khi cần thiết.')",
                (s_id, d_id),
            ).lastrowid
        )
        # Seed known chapter (2/2 = 100%) so apply slots exist
        conn.execute(
            "INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, repetitions) VALUES ('user-0', ?, ?, 'Seed', '[\"A\",\"B\",\"C\",\"D\"]', 0, 'E', 'F', 'B', 3)",
            (s_id, c_id),
        )
        _log_reviews(conn)
    chunks = [
        {
            "id": c_id,
            "chapter": "Ch1",
            "content": "Nội dung mẫu về cấu trúc dữ liệu đủ dài để tạo offline fallback khi cần thiết.",
        }
    ]

    gen_items = [
        _valid_raw_item(
            c_id,
            bloom="apply",
            question="Câu vận dụng duy nhất?",
            correct_index=1,
            source_excerpt="Nội dung mẫu về cấu trúc dữ liệu",
        )
    ]
    if has_other_questions:
        gen_items.insert(
            0,
            _valid_raw_item(
                c_id,
                bloom="understand",
                question="Câu hiểu giữ lại được?",
                source_excerpt="Nội dung mẫu về cấu trúc dữ liệu",
            ),
        )

    call_n = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_n
        call_n += 1
        if call_n == 1:
            if failure_kind == "breaker_open":
                ai_guard.open_breaker("generativelanguage.googleapis.com:443", 60.0)
            elif failure_kind == "token_budget":
                # Consume almost all daily budget right before check_questions runs
                base = copy.deepcopy(learning_config.load_learning_config())
                base["token_cap_day"] = 100
                monkeypatch.setattr(learning_config, "load_learning_config", lambda path=None: copy.deepcopy(base))
                return httpx.Response(
                    200,
                    json={
                        "candidates": [{"content": {"parts": [{"text": json.dumps(gen_items)}]}}],
                        "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 40},
                    },
                )
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": json.dumps(gen_items)}]}}],
                    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 40},
                },
            )

        if failure_kind == "all_refused":
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps([{"id": 1, "steps": "wrong", "answer": 0}])}]}}]},
            )
        if failure_kind == "broken_json":
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "not json at all"}]}}]},
            )
        if failure_kind == "truncated":
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": "MAX_TOKENS",
                            "content": {"parts": [{"text": json.dumps([{"id": 1, "steps": "ok", "answer": 1}])}]},
                        }
                    ]
                },
            )
        if failure_kind == "network_after_send":
            raise httpx.ReadTimeout("timeout after sending", request=request)
        raise AssertionError(f"Unexpected HTTP call for {failure_kind}")

    _patch_mock_transport(monkeypatch, handler)

    if failure_kind == "ai_busy":
        orig_run = ai_guard.run_ai_call

        async def busy_on_check(**kwargs: Any) -> Any:
            if kwargs.get("task_type") == "check_questions":
                raise ai_guard.AIBusyError()
            return await orig_run(**kwargs)

        monkeypatch.setattr(ai_guard, "run_ai_call", busy_on_check)

    items, source, err = await ai_service.generate_questions_from_chunks(
        "DSA",
        chunks,
        5,
        ai_config={"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake"},
        today="2026-12-24",
    )

    if has_other_questions:
        assert err is None
        assert source == "gemini:gemini-3.5-flash-lite"
        assert [it["question"] for it in items] == ["Câu hiểu giữ lại được?"]
    else:
        assert source == "offline-fallback"
        assert err is not None
        assert err["code"] == expected_code
        assert all(it.get("bloom") != "apply" for it in items)
        # The questions were paid for, whatever happened to the check: a job counts an attempt and is not postponed (C17).
        meta = ai_guard.get_last_call_meta()
        assert meta is not None and meta.after_send is True and meta.postponed_host is None


def test_job_with_only_apply_questions_crosscheck_failure_follows_c17(
    isolated_c24_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with db_session(mode="immediate") as conn:
        s_id = int(conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-0', 'DSA')").lastrowid)
        d_id = int(
            conn.execute(
                "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count) VALUES ('user-0', ?, 'd.txt', '/tmp/d.txt', 'txt', 100, 1)",
                (s_id,),
            ).lastrowid
        )
        c_id = int(
            conn.execute(
                "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 0, 'Ch1', 'H1', 'Nội dung mẫu về cấu trúc dữ liệu đủ dài để kiểm thử.')",
                (s_id, d_id),
            ).lastrowid
        )
        conn.execute(
            "INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, repetitions) VALUES ('user-0', ?, ?, 'Seed', '[\"A\",\"B\",\"C\",\"D\"]', 0, 'E', 'F', 'B', 3)",
            (s_id, c_id),
        )
        _log_reviews(conn)
        conn.execute(
            "INSERT INTO ai_config (user_id, provider, model, encrypted_key) VALUES ('user-0', 'gemini', 'gemini-3.5-flash-lite', '')"
        )

    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake", "base_url": None},
    )

    async def fake_tcp_ok(*args: Any, **kwargs: Any) -> bool:
        return True

    monkeypatch.setattr(ai_guard, "check_tcp_connectivity", fake_tcp_ok)

    gen_items = [
        _valid_raw_item(
            c_id,
            bloom="apply",
            question="Câu vận dụng duy nhất?",
            correct_index=1,
            source_excerpt="Nội dung mẫu về cấu trúc dữ liệu",
        )
    ]

    call_n = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_n
        call_n += 1
        if call_n == 1:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(gen_items)}]}}]})
        # Cross-check refuses -> BAD_OUTPUT
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps([{"id": 1, "steps": "no", "answer": -1}])}]}}]},
        )

    _patch_mock_transport(monkeypatch, handler)

    pf_id, _, _ = jobs.create_job_record(
        user_id="user-0",
        subject_id=s_id,
        job_type="prefetch",
        filename="pf",
        stored_path="1",
        upload_id=str(uuid.uuid4()),
    )
    asyncio.run(jobs.execute_job(pf_id))
    job = jobs.get_job_by_id(pf_id, "user-0")
    # C17: BAD_OUTPUT from after-send failure triggers retry / failed, never saves unchecked apply question
    assert job is not None
    assert job["error"]["code"] == "BAD_OUTPUT"
    assert job["status"] in ("received", "failed")
    with db_session() as conn:
        saved = conn.execute("SELECT COUNT(*) FROM questions WHERE bloom = 'apply'").fetchone()[0]
    assert saved == 0


@pytest.fixture
def apply_only_job(isolated_c24_db: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """A prefetch job whose generation returns one application question; ``run(reply_to_check)`` executes the job once."""
    content = "Nội dung mẫu về cấu trúc dữ liệu đủ dài để kiểm thử."
    with db_session(mode="immediate") as conn:
        s_id = int(conn.execute("INSERT INTO subjects (user_id, name) VALUES ('user-0', 'DSA')").lastrowid)
        d_id = int(conn.execute(
            "INSERT INTO documents (user_id, subject_id, filename, stored_path, file_type, char_count, chunk_count) VALUES ('user-0', ?, 'd.txt', '/tmp/d.txt', 'txt', 100, 1)",
            (s_id,),
        ).lastrowid)
        c_id = int(conn.execute(
            "INSERT INTO chunks (user_id, subject_id, document_id, chunk_index, chapter, heading, content) VALUES ('user-0', ?, ?, 0, 'Ch1', 'H1', ?)",
            (s_id, d_id, content),
        ).lastrowid)
        conn.execute(
            "INSERT INTO questions (user_id, subject_id, chunk_id, question, options_json, correct_index, explanation, flashcard_front, flashcard_back, repetitions) VALUES ('user-0', ?, ?, 'Seed', '[\"A\",\"B\",\"C\",\"D\"]', 0, 'E', 'F', 'B', 3)",
            (s_id, c_id),
        )
        _log_reviews(conn)
        conn.execute("INSERT INTO ai_config (user_id, provider, model, encrypted_key) VALUES ('user-0', 'gemini', 'gemini-3.5-flash-lite', '')")
    monkeypatch.setattr(
        "backend.app.ai_config.get_active_ai_config",
        lambda conn, uid="user-0": {"provider": "gemini", "model": "gemini-3.5-flash-lite", "api_key": "fake", "base_url": None},
    )

    async def reachable(*args: Any, **kwargs: Any) -> bool:
        return True

    monkeypatch.setattr(ai_guard, "check_tcp_connectivity", reachable)
    item = _valid_raw_item(c_id, bloom="apply", question="Câu vận dụng duy nhất?", correct_index=1, source_excerpt="Nội dung mẫu về cấu trúc dữ liệu")
    calls: list[str] = []
    reply: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        asked = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        calls.append("check" if question_prompts.CHECK_PROMPT in asked else "generate")
        if calls[-1] == "generate":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps([item])}]}}]})
        if reply["parts"] is None:
            raise httpx.ConnectError("no connection", request=request)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": reply["parts"]}}]})

    _patch_mock_transport(monkeypatch, handler)
    job_id, _, _ = jobs.create_job_record(
        user_id="user-0", subject_id=s_id, job_type="prefetch", filename="pf", stored_path="1", upload_id=str(uuid.uuid4()),
    )

    def run(parts: list[dict[str, Any]] | None) -> tuple[dict[str, Any], list[str], int]:
        reply["parts"] = parts
        asyncio.run(jobs.execute_job(job_id))
        with db_session() as conn:
            row = dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())
            stored = conn.execute("SELECT COUNT(*) FROM questions WHERE bloom = 'apply'").fetchone()[0]
        return row, calls, stored

    return run


def test_check_that_says_more_than_the_answers_stores_nothing(apply_only_job: Any) -> None:
    row, calls, stored = apply_only_job([{"text": '["Example only, I cannot solve this.", {"id": 1, "answer": 1}]'}])
    assert (calls, stored, row["error_code"]) == (["generate", "check"], 0, "BAD_OUTPUT")


def test_check_that_refuses_in_its_second_part_stores_nothing(apply_only_job: Any) -> None:
    row, calls, stored = apply_only_job([{"text": '[{"id": 1, "answer": 1}]'}, {"text": " Đây chỉ là ví dụ, tôi không giải được."}])
    assert (calls, stored, row["error_code"]) == (["generate", "check"], 0, "BAD_OUTPUT")


def test_check_written_in_several_parts_is_read_whole(apply_only_job: Any) -> None:
    row, calls, stored = apply_only_job([{"text": "Nghĩ trước đã.", "thought": True}, {"text": '[{"id": 1, "steps": "ok",'}, {"text": ' "answer": 1}]'}])
    assert (calls, stored, row["status"]) == (["generate", "check"], 1, "ready")


def test_check_without_connection_counts_as_an_attempt(apply_only_job: Any) -> None:
    """The questions are paid for by then: one retry for the whole job (C17), however often the connection drops."""
    for _ in range(5):
        ai_guard.close_breaker("generativelanguage.googleapis.com:443")  # as if its 60 seconds were over
        row, calls, stored = apply_only_job(None)
        if row["status"] != "received":
            break
    assert (calls, stored) == (["generate", "check"] * 2, 0)
    assert (row["status"], row["attempts"], row["error_code"]) == ("failed", 2, "NETWORK")


# ---------------------------------------------------------------------------
# 5. Migration v14 (idempotent, v13 before or after) + GET /usage ai_tokens_today
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("missing", [14, 13], ids=["after_v13", "before_v13"])
def test_migration_v14_idempotent_and_compatible_with_v13_before_or_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: int
) -> None:
    """A database of the release has v13 without v14; one of this branch before the merge had v14 without v13."""
    db_path = tmp_path / "mig14.db"
    for module in (config, database):
        monkeypatch.setattr(module, "DB_PATH", db_path)
        monkeypatch.setattr(module, "BACKUP_DIR", tmp_path / "backups")

    def applied() -> set[int]:
        with db_session() as conn:
            return {r[0] for r in conn.execute("SELECT version FROM schema_version").fetchall()}

    with monkeypatch.context() as older:
        older.setattr(database, "MIGRATIONS", [m for m in database.MIGRATIONS if m[0] != missing])
        database.init_db()
        assert missing not in applied()

    database.init_db()
    assert {13, 14} <= applied()
    migrate_v14 = next(fn for ver, _, fn in database.MIGRATIONS if ver == 14)
    with db_session() as conn:
        migrate_v14(conn)
    database.init_db()
    with db_session() as conn:
        cols = {r[1]: r for r in conn.execute("PRAGMA table_info(ai_usage)").fetchall()}
        assert cols["task_type"]["notnull"] == 0  # nullable
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'boss_battles'").fetchone()


def test_get_usage_ai_tokens_today_isolates_user_and_maps_null_to_generate(
    isolated_c24_db: Path,
) -> None:
    today_local = datetime.now().strftime("%Y-%m-%d")
    yesterday_local = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    with db_session(mode="immediate") as conn:
        conn.execute(
            """
            INSERT INTO ai_usage (user_id, usage_date, provider, model, input_tokens, output_tokens, estimated, task_type)
            VALUES
                ('user-0', ?, 'gemini', 'm', 100, 50, 0, 'generate_questions'),
                ('user-0', ?, 'gemini', 'm', 30, 20, 0, NULL),
                ('user-0', ?, 'gemini', 'm', 10, 5, 0, ''),
                ('user-0', ?, 'gemini', 'm', 40, 10, 0, 'check_questions'),
                ('user-0', ?, 'gemini', 'm', 3, 2, 0, 'test_connection'),
                ('user-0', ?, 'gemini', 'm', 999, 999, 0, 'generate_questions'),
                ('user-1', ?, 'gemini', 'm', 500, 500, 0, 'check_questions')
            """,
            (
                today_local,
                today_local,
                today_local,
                today_local,
                today_local,
                yesterday_local,
                today_local,
            ),
        )

    headers_0 = _auth_header_for("user-0")
    with TestClient(app) as client:
        for path in ("/api/usage", "/usage"):
            res = client.get(path, headers=headers_0)
            assert res.status_code == 200
            data = res.json()
            assert data["ai_tokens_today"] == {
                "generate_questions": 215,
                "check_questions": 50,
                "test_connection": 5,
                "total": 270,
            }
