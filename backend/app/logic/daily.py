"""Pure selection logic for building a new day's study session (P3-D)."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from .. import clock
from .organize import DEFAULT_CHAPTER, resolve_chapter
from .practice import is_answered_question, is_reported_question, one_per_idea
from .question_kinds import BY_RULES

DEFAULT_MOOD = "normal"

# Section 4.4 of the outline: due reviews first, new questions fill the rest of the lesson.
LESSON_SIZE_BY_MOOD: dict[str, int] = {
    "tired": 8,
    "normal": 12,
    "hyped": 16,
}


def lesson_sizes(normal: int = LESSON_SIZE_BY_MOOD[DEFAULT_MOOD]) -> dict[str, int]:
    """The size of a lesson for each mood when a normal one has ``normal`` questions, in the proportions of the table."""
    base = LESSON_SIZE_BY_MOOD[DEFAULT_MOOD]
    return {mood: (2 * size * normal + base) // (2 * base) for mood, size in LESSON_SIZE_BY_MOOD.items()}


@dataclass(frozen=True)
class DailySelection:
    """Result of selecting due reviews and new questions for a day.

    ``wrong``: once answered wrong, not due. They only fill places that new questions leave empty.
    """

    due: list[dict[str, Any]]
    wrong: list[dict[str, Any]]
    new: list[dict[str, Any]]
    questions: list[dict[str, Any]]
    mood: str
    size: int
    new_target: int
    shortfall: int


@dataclass(frozen=True)
class ReopenSelection:
    """Result of selecting remaining questions when reopening an unfinished day."""

    own: list[dict[str, Any]]
    due: list[dict[str, Any]]
    wrong: list[dict[str, Any]]
    questions: list[dict[str, Any]]
    adjusted_total: int
    should_complete: bool


def _resolve_today(today: date | datetime | str | None) -> date:
    if today is None:
        return clock.today()
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, date):
        return today
    if isinstance(today, str):
        return date.fromisoformat(today.strip()[:10])
    raise TypeError(f"Unsupported today value: {today!r}")


def _parse_review_date(raw_value: Any) -> date | None:
    if isinstance(raw_value, datetime):
        return raw_value.date()
    if isinstance(raw_value, date):
        return raw_value
    if not isinstance(raw_value, str):
        return None
    text = raw_value.strip()
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _normalize_mood(mood: str | None) -> str:
    if isinstance(mood, str):
        cleaned = mood.strip().lower()
        if cleaned in LESSON_SIZE_BY_MOOD:
            return cleaned
    return DEFAULT_MOOD


def _question_chapter(question: Mapping[str, Any]) -> str:
    raw_ch = question.get("chapter") or question.get("chunk_chapter")
    return resolve_chapter(raw_ch if isinstance(raw_ch, str) else None)


def _chunk_chapter(chunk: Mapping[str, Any]) -> str:
    raw_ch = chunk.get("chapter")
    return resolve_chapter(raw_ch if isinstance(raw_ch, str) else None)


def _oldest_key(item: Mapping[str, Any]) -> tuple[str, int]:
    raw_ts = item.get("created_at") or ""
    norm_ts = str(raw_ts).strip().replace("T", " ")
    q_id = int(item.get("id") or 0)
    return (norm_ts, q_id)


def _round_robin_by_chapter(
    items: Iterable[dict[str, Any]],
    chapter_getter: Callable[[Mapping[str, Any]], str],
    limit: int,
) -> list[dict[str, Any]]:
    if limit <= 0:
        return []

    queues: dict[str, deque[dict[str, Any]]] = {}
    for item in items:
        ch = chapter_getter(item)
        if ch not in queues:
            queues[ch] = deque()
        queues[ch].append(item)

    if not queues:
        return []

    ordered_chapters = [ch for ch in queues if ch != DEFAULT_CHAPTER]
    if DEFAULT_CHAPTER in queues:
        ordered_chapters.append(DEFAULT_CHAPTER)

    picked: list[dict[str, Any]] = []
    while len(picked) < limit:
        made_progress = False
        for ch in ordered_chapters:
            bucket = queues[ch]
            if bucket:
                picked.append(bucket.popleft())
                made_progress = True
                if len(picked) >= limit:
                    break
        if not made_progress:
            break
    return picked


def select_chunks_round_robin(
    chunks: Iterable[Mapping[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    """Select up to `limit` chunks spread round-robin across chapters, least-used first."""
    if limit <= 0:
        return []
    ordered = sorted(
        (dict(c) for c in chunks),
        key=lambda c: (int(c.get("times_used") or 0), int(c.get("id") or 0)),
    )
    return _round_robin_by_chapter(ordered, _chunk_chapter, limit)


def select_daily_questions(
    questions: Iterable[Mapping[str, Any]],
    mood: str | None = DEFAULT_MOOD,
    today: date | datetime | str | None = None,
    *,
    new_count_override: int | None = None,
    bank_only_new: bool = False,
    review_cap_override: int | None = None,
    taken: Iterable[str] = (),
    normal_size: int = LESSON_SIZE_BY_MOOD[DEFAULT_MOOD],
) -> DailySelection:
    """Build a day's question selection: SM-2 due reviews, most urgent first, then new ones up to the size of the lesson.

    ``new_count_override`` asks for that many new ones on top of the reviews, whatever the size.
    ``taken``: sentences the lesson has asked about already (practice.one_per_idea).
    ``normal_size``: what the learner set for a lesson in a normal mood.
    """
    today_date = _resolve_today(today)
    norm_mood = _normalize_mood(mood)
    review_cap = (
        max(0, int(review_cap_override))
        if review_cap_override is not None
        else lesson_sizes(normal_size)[norm_mood]
    )

    unique_candidates: list[dict[str, Any]] = []
    seen_input_ids: set[int] = set()
    for raw in questions:
        raw_id = raw.get("id")
        if raw_id is None or isinstance(raw_id, bool):
            continue
        q_id = int(raw_id)
        if q_id in seen_input_ids or is_reported_question(raw):
            continue
        seen_input_ids.add(q_id)
        unique_candidates.append(dict(raw))

    due_candidates: list[tuple[tuple[int, date, int], dict[str, Any]]] = []
    for item in unique_candidates:
        if not is_answered_question(item):
            continue
        rev_date = _parse_review_date(item.get("next_review_date"))
        if rev_date is not None and rev_date <= today_date:
            sort_key = (-int(item.get("wrong_count") or 0), rev_date, int(item["id"]))
            due_candidates.append((sort_key, item))

    due_candidates.sort(key=lambda pair: pair[0])
    due_picked = one_per_idea((item for _, item in due_candidates), set(taken))[:review_cap]
    ideas = set(taken)
    one_per_idea(due_picked, ideas)
    picked_ids: set[int] = {int(item["id"]) for item in due_picked}

    remaining_review_cap = max(0, review_cap - len(due_picked))
    new_target = max(0, int(new_count_override)) if new_count_override is not None else remaining_review_cap
    wrong_candidates: list[dict[str, Any]] = [
        item
        for item in unique_candidates
        if int(item["id"]) not in picked_ids and int(item.get("wrong_count") or 0) > 0
        and not item.get("right_today")  # Put right today: it waits for its day.
    ]
    wrong_candidates.sort(key=lambda q: (-int(q.get("wrong_count") or 0), *_oldest_key(q)))
    wrong_picked = wrong_candidates[:remaining_review_cap]
    picked_ids.update(int(item["id"]) for item in wrong_picked)

    new_candidates: list[dict[str, Any]] = [
        item
        for item in unique_candidates
        if int(item["id"]) not in picked_ids
        and not is_answered_question(item)
        and (not bank_only_new or item.get("session_id") is None)
    ]
    # The questions of the rule generator first (CONTRACT C27).
    by_rules = [item for item in new_candidates if item.get("origin") == BY_RULES]
    by_rules = one_per_idea(by_rules, set(ideas))
    others = [item for item in new_candidates if item.get("origin") != BY_RULES]
    new_picked = _round_robin_by_chapter(by_rules, _question_chapter, new_target)
    new_picked += _round_robin_by_chapter(others, _question_chapter, new_target - len(new_picked))

    one_per_idea(new_picked, ideas)
    wrong_picked = one_per_idea(wrong_candidates, ideas)[:remaining_review_cap]

    shortfall = max(0, new_target - len(new_picked))
    combined = [*due_picked, *wrong_picked, *new_picked]
    return DailySelection(
        due=due_picked,
        wrong=wrong_picked,
        new=new_picked,
        questions=combined,
        mood=norm_mood,
        size=len(due_picked) + new_target if new_count_override is not None else review_cap,
        new_target=new_target,
        shortfall=shortfall,
    )


def select_reopen_questions(
    questions: Iterable[Mapping[str, Any]],
    *,
    session_id: int,
    total_questions: int,
    completed_questions: int,
    answered_since_ids: Iterable[int] = (),
    mood: str | None = DEFAULT_MOOD,
    today: date | datetime | str | None = None,
) -> ReopenSelection:
    """Select remaining questions for reopening an unfinished day: own unanswered, due, wrong."""
    completed = max(0, int(completed_questions or 0))
    total = max(0, int(total_questions or 0))
    remaining_needed = max(0, total - completed)
    if remaining_needed == 0:
        return ReopenSelection(
            own=[],
            due=[],
            wrong=[],
            questions=[],
            adjusted_total=completed,
            should_complete=True,
        )

    skip_ids: set[int] = {int(qid) for qid in answered_since_ids}
    filtered: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    ideas: set[str] = set()
    for raw in questions:
        raw_id = raw.get("id")
        if raw_id is None or isinstance(raw_id, bool):
            continue
        q_id = int(raw_id)
        if q_id in skip_ids:
            one_per_idea([dict(raw)], ideas)
        if q_id in seen_ids or q_id in skip_ids or is_reported_question(raw):
            continue
        seen_ids.add(q_id)
        filtered.append(dict(raw))

    own_candidates = [
        item
        for item in filtered
        if item.get("session_id") == session_id and not is_answered_question(item)
    ]
    own_candidates.sort(key=lambda q: int(q["id"]))
    own_picked = own_candidates[:remaining_needed]
    own_ids = {int(item["id"]) for item in own_picked}

    still_needed = remaining_needed - len(own_picked)
    if still_needed > 0:
        one_per_idea(own_picked, ideas)
        rev_sel = select_daily_questions(
            [item for item in filtered if int(item["id"]) not in own_ids],
            mood=mood,
            today=today,
            new_count_override=0,
            review_cap_override=still_needed,
            taken=ideas,
        )
        due_picked = rev_sel.due
        wrong_picked = rev_sel.wrong
    else:
        due_picked = []
        wrong_picked = []

    combined = [*own_picked, *due_picked, *wrong_picked]
    available = len(combined)
    adjusted_total = completed + available if available < remaining_needed else total
    return ReopenSelection(
        own=own_picked,
        due=due_picked,
        wrong=wrong_picked,
        questions=combined,
        adjusted_total=adjusted_total,
        should_complete=(available == 0),
    )


@dataclass(frozen=True)
class Candidate:
    """Ứng viên câu hỏi đầu vào cho bộ chọn phiên học theo xác suất (M9)."""

    question_id: int
    concept_id: int | str | None
    chapter: str | None
    p: float
    due: bool = False
    days_overdue: float = 0.0
    misconception: bool = False
    recent_wrong: bool = False
    guessed_correct: bool = False
    is_new: bool = False


def select_session(
    candidates: Iterable[Candidate],
    mood: str,
    config: Mapping[str, Any],
) -> list[Candidate]:
    """Chọn danh sách câu hỏi cho một phiên học từ tập ứng viên ``Candidate`` (M9).

    Các khóa cấu hình sử dụng từ ``config`` (xem ``backend/app/learning_config.json``):
    - ``session_size`` (theo mood ``tired`` / ``normal`` / ``hyped``): cỡ buổi mục tiêu.
    - ``session_cap`` (mặc định ``20``): trần cứng tổng số câu trong buổi.
    - ``new_per_session`` (theo mood): số câu mới tối đa trong buổi.
    - ``max_new_per_chapter`` (mặc định ``2``): số câu mới tối đa cho mỗi chương khi còn đủ chương.
    - ``p_target_min``, ``p_target_max`` (mặc định ``0.70``, ``0.85``): vùng xác suất vừa sức (bao gồm hai đầu mút).

    Quy tắc chi tiết:
    1. **Giới hạn tổng số câu**: tối đa ``min(config["session_size"][norm_mood], config["session_cap"])`` câu.
       Nếu ``mood`` khác hoa/thường hoặc có khoảng trắng thì chuẩn hóa ``strip().lower()``;
       nếu không khớp ``session_size`` thì dùng ``"normal"``.
    2. **Khử trùng theo ``question_id`` và ``concept_id``**:
       - Mỗi ``question_id`` chỉ giữ tối đa 1 ứng viên.
       - Mỗi ``concept_id`` khác ``None`` chỉ giữ tối đa 1 ứng viên (các câu có ``concept_id is None``
         không bị gộp chung với nhau).
       - Khi trùng ``question_id`` hoặc ``concept_id``, giữ ứng viên có ``p`` nằm trong
         ``[p_target_min, p_target_max]`` (khoảng cách tới đoạn bằng ``0``), hoặc gần đoạn này nhất.
         Nếu bằng khoảng cách thì ưu tiên ứng viên có bậc ưu tiên cao hơn, rồi ``days_overdue`` lớn hơn,
         rồi ``question_id`` nhỏ hơn.
    3. **Ba tầng ưu tiên** (các câu ôn tập ở tầng 1–2 không bao giờ bị câu mới ở tầng 3 đẩy ra):
       - **Tầng 1**: ``misconception`` trước, rồi đến ``due`` (``c.misconception or c.due``).
       - **Tầng 2**: ``recent_wrong`` hoặc ``guessed_correct`` (``c.recent_wrong or c.guessed_correct``).
       - **Tầng 3**: ``is_new`` (``c.is_new``).
       - Ứng viên không thuộc tầng nào (cả 5 cờ đều ``False``) không được chọn.
    4. **Thứ tự trong cùng một tầng**:
       - ``p`` nằm trong ``[p_target_min, p_target_max]`` đứng trước.
       - Tiếp theo: ``days_overdue`` lớn hơn đứng trước (quá hạn nhiều hơn).
       - Hòa nữa: ``question_id`` nhỏ hơn đứng trước (bảo đảm tính tất định).
       - Riêng tầng 1 luôn xếp nhóm ``misconception`` trước nhóm chỉ có ``due``.
    5. **Hạn mức và rải chương cho tầng 3 (câu mới)**:
       - Tổng câu mới được chọn không vượt quá ``min(remaining_slots, config["new_per_session"][norm_mood])``.
       - Chuẩn hóa tên chương bằng ``resolve_chapter`` (thiếu/rỗng thành ``"Khác"``).
       - Giữ tối đa ``config["max_new_per_chapter"]`` câu mới cho mỗi chương (theo thứ tự ưu tiên trong tầng).
       - Chỉ khi số lượng câu mới lấy được theo trần chương chưa đủ hạn mức câu mới của buổi
         (do có quá ít chương) thì mới lấy bù thêm từ các câu mới còn lại theo thứ tự ưu tiên trong tầng.
    """
    raise NotImplementedError


def order_session(items: Iterable[Candidate]) -> list[Candidate]:
    """Sắp xếp các câu đã chọn cho buổi học từ dễ đến khó và tách câu cùng khái niệm (M9).

    Quy tắc chi tiết:
    1. Nếu ``items`` rỗng hoặc chỉ có 1 phần tử: trả về bản sao danh sách giữ nguyên.
    2. **Thứ tự cơ bản (dễ → khó)**: sắp theo ``p`` giảm dần, nếu ``p`` bằng nhau thì
       ``question_id`` tăng dần (tất định).
    3. **Tách câu cùng khái niệm**: không để hai phần tử liên tiếp có cùng ``concept_id``
       (khi ``concept_id is not None``) nếu tồn tại một cách sắp khác thỏa mãn điều kiện đó
       mà vẫn giữ phần tử có ``p`` thấp nhất ở cuối danh sách.
       Các phần tử có ``concept_id is None`` không được xem là cùng khái niệm với nhau.
       Khi có nhiều cách sắp hợp lệ, chọn cách gần thứ tự cơ bản nhất: lần lượt từng vị trí,
       lấy phần tử đứng sớm nhất trong thứ tự cơ bản mà khác ``concept_id`` với phần tử liền trước
       và vẫn còn cách hoàn tất hợp lệ.
    4. **Kết thúc bằng câu khó nhất**: phần tử cuối cùng của kết quả phải có ``p`` bằng
       ``min(item.p for item in items)``.
    5. Khi không thể tránh hoàn toàn hai câu cùng khái niệm kề nhau (ví dụ một khái niệm chiếm
       quá bán số câu), vẫn trả về đủ tất cả phần tử ban đầu, giữ phần tử ``p`` thấp nhất ở cuối
       và giảm thiểu số cặp kề nhau một cách tất định.
    """
    raise NotImplementedError

