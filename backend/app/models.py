from typing import Annotated, Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool, StrictInt, ValidationInfo, field_validator

from .logic.grading import SELF_GRADES


class MoodSubmit(BaseModel):
    mood: Literal["tired", "normal", "hyped"]


class QuestionReport(BaseModel):
    reason: Literal["wrong", "unclear", "offtopic"]


class SubjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=300)
    icon: str = Field(default="📘", max_length=10)
    color: str = Field(default="#6366f1", max_length=20)


class SubjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=300)
    icon: Optional[str] = Field(default=None, max_length=10)
    color: Optional[str] = Field(default=None, max_length=20)


PartIds = Annotated[list[StrictInt], Field(min_length=1, max_length=500)]


class QuestionWrite(BaseModel):
    """A question as the student types it (C30). The limits of its texts: logic/question_edit.py."""

    question: str = Field(max_length=5000)
    options: list[Annotated[str, Field(max_length=5000)]] = Field(max_length=20)
    correct_index: StrictInt = 0
    explanation: str = Field(default="", max_length=5000)
    source_excerpt: str = Field(default="", max_length=5000)


class QuestionCreate(QuestionWrite):
    client_id: UUID
    dang: Literal["trac_nghiem", "tu_go", "lat_the", "liet_ke"]
    phan_id: Optional[StrictInt] = None


class QuestionUpdate(BaseModel):
    question: Optional[str] = Field(default=None, max_length=5000)
    options: Optional[list[Annotated[str, Field(max_length=5000)]]] = Field(default=None, max_length=20)
    correct_index: Optional[StrictInt] = None
    explanation: Optional[str] = Field(default=None, max_length=5000)
    source_excerpt: Optional[str] = Field(default=None, max_length=5000)


class QuestionIds(BaseModel):
    ids: list[StrictInt] = Field(min_length=1, max_length=200)


class GeneratePartsRequest(BaseModel):
    phan_ids: PartIds


class GenerateSessionRequest(BaseModel):
    count: Optional[int] = Field(default=None, ge=1, le=30)
    day_number: Optional[int] = Field(default=None, ge=0)
    mood: Optional[Literal["tired", "normal", "hyped"]] = None
    phan_ids: Optional[PartIds] = None  # only questions of these parts (C28)
    again: bool = False  # nothing new and nothing due: go over learned ones all the same (C15)


SessionStartRequest = GenerateSessionRequest


class AnswerGrading(BaseModel):
    mode: Literal["quiz", "flashcard"] = "quiz"
    confidence: Literal["sure", "guess"] | None = None
    dont_know: StrictBool = False
    quality: StrictInt | None = None
    response_ms: StrictInt | None = Field(default=None, ge=0, le=3_600_000)
    answer_text: str | None = Field(default=None, max_length=300)
    used_hint: StrictBool = False

    @field_validator("mode", mode="before")
    @classmethod
    def default_mode(cls, value: Any) -> Any:
        return "quiz" if value is None or value == "" else value

    @field_validator("quality", mode="before")
    @classmethod
    def validate_quality(cls, value: Any, info: ValidationInfo) -> int | None:
        if value is None or info.data.get("mode") == "quiz":
            return None
        if type(value) is not int or value not in SELF_GRADES:
            raise ValueError("Mức đánh giá thẻ không hợp lệ.")
        return value


class AnswerSubmit(AnswerGrading):
    selected_index: Optional[int] = None
    session_id: Optional[int] = None


class NoteCreate(BaseModel):
    subject_id: int
    title: str = Field(..., min_length=1, max_length=200)
    content_md: str = Field(default="")
    source_question_id: Optional[int] = None
    client_id: str | None = Field(default=None, max_length=100)


class NoteUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    content_md: Optional[str] = None


class SettingsUpdate(BaseModel):
    daily_gen_limit: Optional[int] = Field(default=None, ge=5, le=100)
    questions_per_session: Optional[int] = Field(default=None, ge=3, le=30)
    lesson_size: Optional[int] = Field(default=None, ge=3, le=30)
    sound_on: Optional[bool] = None
    sound_volume: Optional[float] = Field(default=None, ge=0, le=1)
    music_on: Optional[bool] = None
    music_volume: Optional[float] = Field(default=None, ge=0, le=1)


class AiConfigUpdate(BaseModel):
    provider: str = Field(..., pattern="^(gemini|openai|ollama|offline)$")
    model: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    clear_key: Optional[bool] = False


class AiConfigTestRequest(BaseModel):
    provider: Optional[str] = Field(default=None, pattern="^(gemini|openai|ollama|offline)$")
    model: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None


class AuthSetupRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(...)


class AuthLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(...)
    device_name: Optional[str] = Field(default=None, max_length=100)


class ChangePasswordRequest(BaseModel):
    old: str = Field(...)
    new: str = Field(...)


class PrimaryDeviceRequest(BaseModel):
    device_id: Any = None
    password: Optional[str] = None


class PrefetchRequest(BaseModel):
    days_ahead: int = Field(default=1, ge=1, le=7)


class SyncEventItem(BaseModel):
    event_id: str = Field(...)
    type: str = Field(...)
    payload: Dict[str, Any] = Field(default_factory=dict)
    client_ts: Optional[str] = Field(default=None)


class SyncPushRequest(BaseModel):
    device_id: str = Field(...)
    events: List[SyncEventItem] = Field(default_factory=list)


class BossBattleCreate(BaseModel):
    subject_id: int
    cards: list[Any] | None = Field(default_factory=list)
