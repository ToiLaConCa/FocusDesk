"""Dự đoán xác suất trả lời đúng và độ suy giảm trí nhớ cho động cơ chọn câu (M9)."""

from collections.abc import Mapping
from typing import Any


def recall(
    days_since: float,
    interval_days: float,
    config: Mapping[str, Any],
) -> float:
    """Tính khả năng nhớ lại ước tính sau ``days_since`` ngày với khoảng ôn ``interval_days``.

    Các khóa cấu hình sử dụng từ ``config`` (xem ``backend/app/learning_config.json``):
    - ``recall_base`` (mặc định ``0.9``): cơ số suy giảm trí nhớ khi đến đúng hạn
      (``days_since == interval_days``).

    Công thức:
    ``recall_base ** (max(days_since, 0) / max(interval_days, 1))``

    Quy tắc chi tiết & biên:
    - Nếu ``days_since <= 0``: số mũ bằng ``0`` nên trả về ``1.0``.
    - ``interval_days`` được chặn dưới ở ``1`` (``max(interval_days, 1)``) để tránh chia cho 0
      và xử lý các thẻ mới/khoảng ôn nhỏ hơn 1 ngày.
    - Khi ``days_since == interval_days >= 1``: kết quả đúng bằng ``float(config["recall_base"])``.
    """
    raise NotImplementedError


def probability(
    level_gap: int,
    days_since: float,
    interval_days: float,
    config: Mapping[str, Any],
) -> float:
    """Dự đoán xác suất trả lời đúng ``p`` của câu hỏi cho khái niệm hiện tại.

    Tham số:
    - ``level_gap``: độ lệch bậc giữa câu hỏi và khái niệm
      (``question_level - concept_level``).
    - ``days_since``: số ngày từ lần ôn gần nhất.
    - ``interval_days``: khoảng ôn hiện tại (ngày).
    - ``config``: từ điển cấu hình đã xác thực theo ``learning_config.py``.

    Các khóa cấu hình sử dụng từ ``config``:
    - ``recall_base`` (mặc định ``0.9``): truyền vào ``recall(days_since, interval_days, config)``.
    - ``p_base`` (mặc định ``{"-1": 0.95, "0": 0.9, "1": 0.7, "2": 0.5, "3": 0.35}``):
      xác suất nền theo ``level_gap`` (khóa chuỗi ``"-1"`` .. ``"3"``).
    - ``p_clamp_min`` (mặc định ``0.05``): cận dưới của xác suất trả về.
    - ``p_clamp_max`` (mặc định ``0.95``): cận trên của xác suất trả về.

    Công thức & quy tắc:
    1. Kẹp ``level_gap`` vào đoạn ``[-1, 3]``:
       ``clipped_gap = max(-1, min(3, int(level_gap)))``.
    2. Tra ``base = float(p_base[str(clipped_gap)])`` (nếu caller truyền khóa ``int`` thì hỗ trợ
       tra ``clipped_gap`` khi thiếu khóa chuỗi).
    3. Tính ``raw_p = base * recall(days_since, interval_days, config)``.
    4. Kẹp kết quả vào ``[float(config["p_clamp_min"]), float(config["p_clamp_max"])]``.
    """
    raise NotImplementedError
