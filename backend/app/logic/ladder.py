"""Thang bậc khái niệm (concept ladder) và phát hiện leech từ lịch sử trả lời."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LadderState:
    """Trạng thái thang bậc hiện tại của một khái niệm đối với người học."""

    level: int = 1
    hits: tuple[tuple[int, str], ...] = ()
    wrong_streak: int = 0
    last_wrong_session: int | str | None = None
    lapses: int = 0
    is_leech: bool = False


@dataclass(frozen=True)
class AnswerEvent:
    """Sự kiện một lần trả lời câu hỏi dùng để cập nhật thang bậc khái niệm."""

    event_id: str
    answered_at: str
    local_date: str
    session_id: int | str | None
    question_id: int
    question_level: int
    result: str
    confidence: str | None
    speed_flag: str | None
    mastered: bool = False


def apply_answer(
    state: LadderState,
    event: AnswerEvent,
    config: Mapping[str, Any],
) -> LadderState:
    """Cập nhật ``LadderState`` sau một sự kiện trả lời theo ngưỡng trong ``config``.

    Các khóa cấu hình sử dụng từ ``config`` (xem ``backend/app/learning_config.json``):
    - ``level_up_distinct_questions`` (mặc định 2): số ``question_id`` khác nhau tối thiểu.
    - ``level_up_distinct_days`` (mặc định 2): số ``local_date`` khác nhau tối thiểu.
    - ``level_down_consecutive_wrong`` (mặc định 2): số buổi sai liên tiếp để tụt bậc.
    - ``leech_lapses`` (mặc định 6): ngưỡng số lần quên câu đã thuộc để thành leech.

    Quy tắc chi tiết:
    1. Thang bậc nằm trong ``1..4`` (1: Nhớ, 2: Hiểu, 3: Vận dụng, 4: Phân tích).
       Không bao giờ giảm xuống dưới 1 hoặc vượt quá 4.
    2. **Hit hợp lệ và lên bậc**:
       - Một lần trả lời được tính là *hit* khi thỏa đồng thời:
         ``event.result == "correct"``,
         ``event.confidence in ("sure", None)``,
         ``event.speed_flag in ("normal", None)``,
         và ``event.question_level == state.level``.
       - Nếu là hit: thêm ``(event.question_id, event.local_date)`` vào ``hits``
         và đặt ``wrong_streak = 0``, ``last_wrong_session = None``.
       - Khi ``state.level < 4`` và tập ``hits`` đạt đồng thời
         số ``question_id`` phân biệt ``>= config["level_up_distinct_questions"]`` và
         số ``local_date`` phân biệt ``>= config["level_up_distinct_days"]``:
         tăng ``level`` thêm 1 (tối đa 4).
       - Khi ở bậc tối đa 4: không đổi bậc (nên giữ ``hits``).
    3. **Trả lời đúng nhưng không phải hit** (ví dụ ``confidence == "guess"`` hoặc
       ``speed_flag in ("rushed", "slow")``):
       - Không thêm vào ``hits`` và không xóa ``hits``.
       - Nếu ``event.question_level == state.level``: đặt ``wrong_streak = 0``,
         ``last_wrong_session = None``.
       - Nếu ``event.question_level != state.level``: bỏ qua hoàn toàn.
    4. **Trả lời sai hoặc không biết ở bậc hiện tại**
       (``event.result in ("wrong", "dont_know")`` và ``event.question_level == state.level``):
       - Xóa sạch ``hits`` (trở thành ``()``).
       - Đếm ``wrong_streak`` tối đa 1 lần cho mỗi ``session_id``: nếu
         ``event.session_id is None`` hoặc ``event.session_id != state.last_wrong_session``
         thì tăng ``wrong_streak`` thêm 1 và gán ``last_wrong_session = event.session_id``.
       - Khi ``wrong_streak >= config["level_down_consecutive_wrong"]``: kích hoạt hạ 1 bậc.
    5. **Quên câu đã thuộc (lapse)** — áp dụng với mọi ``event.question_level``:
       - Nếu ``event.result in ("wrong", "dont_know")`` và ``event.mastered`` là ``True``:
         tăng ``lapses`` thêm 1; nếu ``state.level >= 2`` thì kích hoạt hạ 1 bậc.
       - Lưu ý: nếu ``event.question_level != state.level``, không đụng ``hits`` hay
         ``wrong_streak`` trực tiếp (chỉ xóa khi có đổi bậc ở bước 7).
    6. **Leech (dính vĩnh viễn / sticky)**:
       - ``new_is_leech = state.is_leech or (new_lapses >= config["leech_lapses"])``.
       - Nếu khái niệm *mới trở thành* leech ở lần trả lời này
         (``not state.is_leech and new_is_leech``): kích hoạt hạ 1 bậc.
    7. **Giới hạn hạ bậc và dọn trạng thái khi đổi bậc**:
       - Mỗi lần trả lời chỉ được hạ **tối đa 1 bậc** (dù đồng thời trúng cả
         ``wrong_streak``, lapse và mới thành leech); bậc mới bị chặn dưới ở 1.
       - Bất cứ khi nào ``new_level != state.level`` (lên bậc hoặc hạ bậc):
         xóa ``hits = ()``, đặt ``wrong_streak = 0`` và ``last_wrong_session = None``.
    """
    raise NotImplementedError


def replay(
    events: Iterable[AnswerEvent],
    config: Mapping[str, Any],
    initial: LadderState | None = None,
) -> LadderState:
    """Phát lại chuỗi ``AnswerEvent`` theo ``(answered_at, event_id)``, khử trùng ``event_id``."""
    state = initial if initial is not None else LadderState()
    ordered = sorted(events, key=lambda event: (event.answered_at, event.event_id))
    seen_event_ids: set[str] = set()
    for event in ordered:
        if event.event_id in seen_event_ids:
            continue
        seen_event_ids.add(event.event_id)
        state = apply_answer(state, event, config)
    return state
