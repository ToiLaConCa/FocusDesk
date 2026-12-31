"""Module dọn dẹp dữ liệu định kỳ theo CONTRACT C11:
- Xóa câu đã bị report (is_reported = 1)
- Gộp study_logs cũ hơn 180 ngày thành thống kê theo ngày (daily_study_stats)
- Xóa file upload mồ côi (file trên disk không nằm trong documents.stored_path)
- Xóa job ready/failed cũ hơn 30 ngày (chuẩn bị cho worker M6 khi bảng jobs xuất hiện)
"""
import logging
from pathlib import Path
from typing import Any, Dict

from .config import UPLOAD_DIR
from .database import db_session
from .logic.question_kinds import DROPPED

logger = logging.getLogger(__name__)


def run_cleanup() -> Dict[str, Any]:
    """Thực thi tác vụ dọn dẹp theo CONTRACT C11.
    Trả về từ điển thống kê kết quả dọn dẹp.
    """
    stats = {
        "deleted_reported_questions": 0,
        "aggregated_study_logs": 0,
        "deleted_old_study_logs": 0,
        "deleted_orphan_files": 0,
        "deleted_old_jobs": 0,
    }

    with db_session(mode="immediate") as conn:
        # 1. Xóa câu đã bị report. Câu người học bỏ ở màn xem lại (C30) thì giữ để lấy lại được.
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        if "questions" in tables:
            rep_rows = conn.execute("SELECT id, user_id FROM questions WHERE is_reported = 1 AND COALESCE(report_reason, '') != ?", (DROPPED,)).fetchall()
            for r in rep_rows:
                conn.execute(
                    "INSERT INTO change_log (user_id, entity, entity_id, op) VALUES (?, 'question', ?, 'delete')",
                    (r["user_id"], str(r["id"])),
                )
            cur_q = conn.execute("DELETE FROM questions WHERE is_reported = 1 AND COALESCE(report_reason, '') != ?", (DROPPED,))
            stats["deleted_reported_questions"] = cur_q.rowcount

        # 2. Gộp study_logs cũ hơn 180 ngày thành thống kê theo ngày
        if "study_logs" in tables:
            # Đảm bảo bảng daily_study_stats luôn tồn tại
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_study_stats (
                    user_id TEXT NOT NULL,
                    subject_id INTEGER NOT NULL,
                    study_date TEXT NOT NULL,
                    total_attempts INTEGER NOT NULL DEFAULT 0,
                    correct_attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    PRIMARY KEY (user_id, subject_id, study_date)
                );
                """
            )

            old_logs_row = conn.execute(
                "SELECT COUNT(*) FROM study_logs WHERE created_at < datetime('now', '-180 days')"
            ).fetchone()
            old_logs_count = old_logs_row[0] if old_logs_row else 0

            if old_logs_count > 0:
                conn.execute(
                    """
                    INSERT INTO daily_study_stats (user_id, subject_id, study_date, total_attempts, correct_attempts)
                    SELECT user_id, subject_id, study_date, COUNT(*), COALESCE(SUM(is_correct), 0)
                    FROM study_logs
                    WHERE created_at < datetime('now', '-180 days')
                    GROUP BY user_id, subject_id, study_date
                    ON CONFLICT(user_id, subject_id, study_date) DO UPDATE SET
                        total_attempts = daily_study_stats.total_attempts + excluded.total_attempts,
                        correct_attempts = daily_study_stats.correct_attempts + excluded.correct_attempts;
                    """
                )
                del_logs = conn.execute("DELETE FROM study_logs WHERE created_at < datetime('now', '-180 days')")
                stats["aggregated_study_logs"] = old_logs_count
                stats["deleted_old_study_logs"] = del_logs.rowcount

        # 3. Xóa job ready/failed cũ hơn 30 ngày (sẵn sàng khi M6 tạo bảng jobs)
        if "jobs" in tables:
            cur_jobs = conn.execute(
                "DELETE FROM jobs WHERE status IN ('ready', 'failed') AND created_at < datetime('now', '-30 days')"
            )
            stats["deleted_old_jobs"] = cur_jobs.rowcount

        # 4. Thu thập đường dẫn tài liệu hợp lệ trong DB để so sánh file mồ côi
        valid_stored_paths = set()
        if "documents" in tables:
            doc_rows = conn.execute("SELECT stored_path FROM documents").fetchall()
            for r in doc_rows:
                p_str = r["stored_path"]
                if p_str:
                    valid_stored_paths.add(str(Path(p_str).resolve()))

        if "jobs" in tables:
            job_rows = conn.execute("SELECT stored_path FROM jobs WHERE stored_path IS NOT NULL").fetchall()
            for r in job_rows:
                p_str = r["stored_path"]
                if p_str:
                    valid_stored_paths.add(str(Path(p_str).resolve()))

    # 3b. Xóa file upload mồ côi trên hệ thống tệp
    deleted_files_count = 0
    if UPLOAD_DIR.exists():
        for file_path in UPLOAD_DIR.rglob("*"):
            if file_path.is_file():
                resolved = str(file_path.resolve())
                if resolved not in valid_stored_paths:
                    try:
                        file_path.unlink()
                        deleted_files_count += 1
                    except OSError as err:
                        logger.warning("Không thể xóa file mồ côi %s: %s", file_path, err)
    stats["deleted_orphan_files"] = deleted_files_count

    return stats
