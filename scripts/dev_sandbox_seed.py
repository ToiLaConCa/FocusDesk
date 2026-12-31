"""Seed a freshly migrated FocusDesk sandbox."""

import json
import os
import secrets
import sqlite3
import sys
from datetime import date
from pathlib import Path

QUESTIONS = (
    ("Lệnh nào dùng để đọc dữ liệu?", ["SELECT", "INSERT", "UPDATE"], 0,
     "SELECT trả về các hàng và cột được yêu cầu."),
    ("Mệnh đề nào lọc từng hàng trước khi nhóm?", ["ORDER BY", "WHERE", "HAVING"], 1,
     "WHERE lọc hàng trước GROUP BY, còn HAVING lọc nhóm."),
    ("Muốn xếp điểm từ cao xuống thấp, dùng cú pháp nào?",
     ["ORDER BY diem ASC", "GROUP BY diem", "ORDER BY diem DESC"], 2,
     "DESC sắp xếp theo thứ tự giảm dần."),
    ("Cột email có 5 hàng, trong đó 2 giá trị NULL. COUNT(email) trả về bao nhiêu?",
     ["2", "3", "5"], 1, "COUNT(email) chỉ đếm ba giá trị khác NULL."),
    ("Phép nối nào giữ mọi hàng bên trái kể cả khi không có hàng khớp bên phải?",
     ["LEFT JOIN", "INNER JOIN", "CROSS JOIN"], 0,
     "LEFT JOIN bổ sung NULL cho các cột bên phải khi không có hàng khớp."),
)
# Every card also needs a valid quiz representation in the shared questions table.
CARDS = (
    ("Khóa chính dùng để làm gì?", ["Sắp xếp bảng", "Xác định duy nhất từng hàng"], 1,
     "Khóa chính xác định duy nhất từng hàng và không được chứa NULL."),
    ("ROLLBACK có tác dụng gì?", ["Hủy thay đổi chưa xác nhận", "Lưu giao dịch"], 0,
     "ROLLBACK hủy các thay đổi chưa được xác nhận trong giao dịch."),
)


def seed(conn: sqlite3.Connection) -> str | None:
    """Return the plaintext password only when creating the demo user."""
    from backend.app.auth import hash_password
    from backend.app.sync import record_change

    user_id = "user-0"
    if conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
        return None

    password = secrets.token_urlsafe(18)
    conn.execute(
        "INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
        (user_id, "demo", hash_password(password)),
    )
    conn.execute(
        """INSERT INTO user_settings (user_id, ai_provider) VALUES (?, ?)
           ON CONFLICT(user_id) DO UPDATE SET ai_provider = excluded.ai_provider""",
        (user_id, "offline"),
    )
    subject_id = conn.execute(
        "INSERT INTO subjects (user_id, name) VALUES (?, ?)", (user_id, "Demo: Cơ sở dữ liệu")
    ).lastrowid
    record_change(conn, user_id, "subject", subject_id, "create")
    today = date.today().isoformat()
    session_id = conn.execute(
        """INSERT INTO daily_sessions
           (user_id, subject_id, day_number, session_date, total_questions, status)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (user_id, subject_id, 0, today, len(QUESTIONS) + len(CARDS), "active"),
    ).lastrowid
    record_change(conn, user_id, "session", session_id, "create")
    for index, (prompt, options, correct, explanation) in enumerate(QUESTIONS + CARDS):
        back = explanation if index >= len(QUESTIONS) else f"{options[correct]} — {explanation}"
        question_id = conn.execute(
            """INSERT INTO questions
               (user_id, subject_id, session_id, question, options_json, correct_index,
                explanation, flashcard_front, flashcard_back, gen_source, next_review_date)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, subject_id, session_id, prompt, json.dumps(options, ensure_ascii=False),
             correct, explanation, prompt, back, "offline", today),
        ).lastrowid
        record_change(conn, user_id, "question", question_id, "create")
    return password


def main() -> None:
    sandbox = Path(sys.argv[1]).resolve()
    if (not sandbox.name.startswith("focusdesk-sandbox.")
            or Path(os.environ["DATA_DIR"]).resolve() != sandbox
            or Path(os.environ["BACKUP_DIR"]).resolve() != sandbox / "backups"):
        print("DATA_DIR hoặc BACKUP_DIR nằm ngoài thư mục tạm.", file=sys.stderr)
        sys.exit(2)

    from backend.app import database

    database.init_db()
    with database.db_session(mode="immediate") as conn:
        password = seed(conn)
    if password:
        print(f"Tài khoản: demo\nMật khẩu: {password}")


if __name__ == "__main__":
    main()
