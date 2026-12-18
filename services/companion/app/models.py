"""Pydantic schemas for the MORI companion/model service (internal API only).

All field names are snake_case. Timestamps are timezone-aware ISO 8601 strings
produced by the business layer; this service only emits content suggestions.
The system prompt is never derived from request data (see generation.py).

Delivery fix (round 1):
- Memory is a list of scoped items with a business-supplied time-decay weight;
  only items inside `memory_access` may be retrieved.
- Topic candidates carry an index and source so ranking can be reviewed.
- Long-form book has an explicit persisted state with retry breakpoints.
- Voice (transcribe/synthesize) and vision schemas follow the business contract:
  transcription is a draft the user may correct before sending.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Enums — fixed vocabularies shared with the business service contract.
# ---------------------------------------------------------------------------


class Role(str, Enum):
    physical = "physical"
    psychological = "psychological"


class ChatMode(str, Enum):
    physical = "physical"
    psychological = "psychological"
    group = "group"
    watch = "watch"


class Mood(str, Enum):
    """Fictional animation tag only — never a clinical assessment."""

    neutral = "neutral"
    happy = "happy"
    angry = "angry"


class Topic(str, Enum):
    wellbeing = "wellbeing"
    news = "news"
    fiction = "fiction"


class ProviderId(str, Enum):
    mock = "mock"
    # Generic OpenAI-compatible profile (kept for backward compatibility / Qianwen).
    server_configured = "server_configured"
    # Named providers resolved to server-side whitelisted addresses only.
    deepseek = "deepseek"
    doubao = "doubao"


class SourceType(str, Enum):
    wearable = "wearable"
    self_report = "self_report"
    chat_summary = "chat_summary"
    public = "public"
    demo = "demo"


class MemoryScope(str, Enum):
    """Which companion may retrieve a confirmed memory item."""

    physical = "physical"
    psychological = "psychological"
    shared = "shared"


class MoodBasis(str, Enum):
    """Provenance of an animation tag returned for the 小家 (virtual room)."""

    self_report = "self_report"        # authorized user statement
    wearable = "wearable"              # authorized device field,厂商实际尺度
    fictional = "fictional"            # role's own fictional world only
    none = "none"                      # no available reading -> 暂无记录


class DiaryKind(str, Enum):
    ai = "ai"
    physical = "physical"
    psychological = "psychological"


class TaskScope(str, Enum):
    physical = "physical"
    psychological = "psychological"


class TaskHorizon(str, Enum):
    short = "short"
    long = "long"


class TaskStatus(str, Enum):
    pending = "pending"
    completed = "completed"
    skipped = "skipped"


class SummaryKind(str, Enum):
    onboarding = "onboarding"
    diary = "diary"
    report = "report"


class Usecase(str, Enum):
    """Classification of one user turn before choosing a context boundary."""

    body = "body"          # 身体记录 / 生理问题
    mind = "mind"          # 情绪 / 生活感受
    public_topic = "public_topic"   # 有来源的公开话题
    fiction = "fiction"    # 虚构经历 / 角色故事
    general = "general"


# ---------------------------------------------------------------------------
# Shared objects
# ---------------------------------------------------------------------------


class Persona(BaseModel):
    role: Role
    name: str = Field(min_length=1, max_length=40)
    age: int = Field(ge=1, le=120)
    keywords: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("keywords")
    @classmethod
    def _trim_keywords(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v and v.strip()][:12]


class ProviderConfig(BaseModel):
    provider_id: ProviderId
    model: str = Field(min_length=1, max_length=120)
    api_key: Optional[str] = Field(default=None, repr=False)
    # Optional capability models. Doubao handles image / ASR / TTS via its own
    # server-side whitelisted endpoints; these are IDs, never URLs from the client.
    vision_model: Optional[str] = Field(default=None, max_length=120)
    asr_model: Optional[str] = Field(default=None, max_length=120)
    tts_model: Optional[str] = Field(default=None, max_length=120)
    voice: Optional[str] = Field(default=None, max_length=60)

    @field_validator("api_key")
    @classmethod
    def _blank_to_none(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None or not v.strip() else v


class Fact(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=80)
    value: str = Field(max_length=300)
    source: SourceType
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    # Optional previous authorized reading. When present and different from
    # `value`, the physical companion may ask about the change — never conclude.
    previous_value: Optional[str] = Field(default=None, max_length=300)


class BackgroundReading(BaseModel):
    """Wearable background reading assembled by the business layer.

    Only authoritative metric keys are accepted; vendor-only emotion/stress
    fields are never inferred here. The model may ask about a change but may
    not turn it into a health conclusion.
    """

    metric_key: str = Field(min_length=1, max_length=60)
    value: Optional[str] = Field(default=None, max_length=120)
    unit: Optional[str] = Field(default=None, max_length=40)
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    source: str = Field(default="wearable", max_length=60)
    source_name: Optional[str] = Field(default=None, max_length=80)


class MemoryItem(BaseModel):
    """A confirmed memory supplied by the business service.

    `recency_weight` is the time-decay weight already computed by the business
    layer; when absent the model service may apply its own configurable
    exponential decay. `pinned` is the user's active preference.
    """

    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2000)
    scope: MemoryScope = MemoryScope.shared
    source: SourceType = SourceType.chat_summary
    confirmed_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    recency_weight: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    pinned: bool = False
    relevance: float = Field(default=0.0, ge=0.0, le=1.0)
    # Tombstone supplied by the business layer. A deleted item is never
    # retrieved, even if a stale copy still appears in a legacy memory list.
    deleted: bool = False


class TaskObject(BaseModel):
    """Read-only task representation supplied by the business layer."""

    id: str
    scope: TaskScope
    horizon: TaskHorizon
    title: str
    due_date: str
    status: TaskStatus
    confirmed_on: Optional[str] = None
    parent_id: Optional[str] = None


class TopicCandidate(BaseModel):
    """A reviewable topic candidate supplied by the business layer.

    `index` is the position in the business list (0-based) and is validated
    against the list length. Real topics must carry a source and a url;
    demo topics must set `demo=true` and carry no real url.
    """

    id: str = Field(min_length=1, max_length=80)
    title: str
    summary: str = ""
    source: str = ""
    source_name: Optional[str] = None
    url: Optional[str] = None
    published_at: Optional[str] = None
    demo: bool = False
    index: Optional[int] = Field(default=None, ge=0)


class TurnContext(BaseModel):
    recent_messages: list[dict] = Field(default_factory=list, max_length=50)
    approved_memory: list[str] = Field(default_factory=list, max_length=50)
    authorized_summary: Optional[str] = Field(default=None, max_length=2000)
    # The business layer sets this when the user withdraws a previously shared
    # summary. Any cached copy must then be treated as absent.
    withdrawn_summary: bool = False
    facts: list[Fact] = Field(default_factory=list, max_length=100)
    background_readings: list[BackgroundReading] = Field(default_factory=list, max_length=50)
    open_tasks: list[TaskObject] = Field(default_factory=list, max_length=50)
    topic_candidates: list[TopicCandidate] = Field(default_factory=list, max_length=50)
    # Round-1 additions
    memory_items: list[MemoryItem] = Field(default_factory=list, max_length=50)
    memory_access: list[MemoryScope] = Field(default_factory=list, max_length=3)
    memory_half_life_days: float = Field(default=30.0, gt=0, le=3650)
    interest_keywords: list[str] = Field(default_factory=list, max_length=12)
    not_interested: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("interest_keywords", "not_interested")
    @classmethod
    def _trim(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v and v.strip()][:30]


# ---------------------------------------------------------------------------
# POST /internal/v1/turn
# ---------------------------------------------------------------------------


class TurnRequest(BaseModel):
    mode: ChatMode
    text: Optional[str] = Field(default=None, max_length=4000)
    topic: Optional[Topic] = None
    image_base64: Optional[str] = Field(default=None, max_length=8_000_000)
    image_mime: Optional[str] = Field(default=None, max_length=80)
    # Real audio payload only. A text message containing words such as
    # "语音回放" must never be treated as an audio input.
    audio_base64: Optional[str] = Field(default=None, max_length=8_000_000)
    audio_mime: Optional[str] = Field(default=None, max_length=80)
    personas: list[Persona] = Field(min_length=1, max_length=2)
    # Keys may be "physical" / "psychological" or "shared" / "default" for a
    # credential shared by both roles (DeepSeek by default in this round).
    provider_configs: dict[str, ProviderConfig] = Field(default_factory=dict)
    context: TurnContext
    # A topic candidate may also be selected by its reviewed index.
    topic_index: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _check_mode_and_personas(self) -> "TurnRequest":
        roles = {p.role for p in self.personas}
        if self.mode in (ChatMode.group, ChatMode.watch):
            # watch is driven only by `topic`; user text must be ignored.
            if self.mode == ChatMode.watch and self.topic is None:
                raise ValueError("watch mode requires a topic")
            if roles != {Role.physical, Role.psychological}:
                raise ValueError("group and watch modes require both personas")
        elif self.mode.value not in roles:
            raise ValueError(f"private {self.mode.value} chat requires the matching persona")
        return self

    @field_validator("personas")
    @classmethod
    def _unique_roles(cls, values: list[Persona]) -> list[Persona]:
        roles = [p.role for p in values]
        if len(roles) != len(set(roles)):
            raise ValueError("personas must contain unique roles")
        return values


class ModelMessage(BaseModel):
    """A single generated companion message. IDs/timestamps added by business layer."""

    speaker: Literal["physical", "psychological"]
    text: str = Field(min_length=1, max_length=1500)
    mood: Mood = Mood.neutral
    topic_id: Optional[str] = None
    topic_demo: Optional[bool] = None  # 示例/实时 明确区分，供前端标注
    # When the second companion continues the first one's shareable statement
    # in the same round, this points at the speaker being replied to. The
    # Android client uses it to render an independent bubble with a reply cue.
    reply_to: Optional[str] = None


class MoodTag(BaseModel):
    """Animation tag for the virtual room; provenance is always explicit."""

    target: str  # physical / psychological / room
    mood: Mood
    basis: MoodBasis


class DiarySuggestion(BaseModel):
    """A draft only. `kind=ai` is the role's FICTIONAL world diary and must
    never contain user raw text or authorized health facts."""

    kind: DiaryKind
    role: Optional[Role] = None
    title: str = Field(min_length=1, max_length=150)
    body: str = Field(min_length=1, max_length=6000)


class LifeDiaryItem(BaseModel):
    """Previous fictional day used only as continuity context."""

    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    title: str = Field(default="", max_length=150)
    summary: str = Field(default="", max_length=500)
    text: str = Field(default="", max_length=6000)


class LifeDiaryRequest(BaseModel):
    """Generate one fictional diary for a companion's Nth day of existence."""

    role: Role
    role_label: str = Field(default="搭子", max_length=20)
    name: str = Field(min_length=1, max_length=40)
    age: int = Field(ge=1, le=120)
    keywords: list[str] = Field(default_factory=list, max_length=12)
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    day_index: int = Field(ge=0, le=36500)
    previous_diaries: list[LifeDiaryItem] = Field(default_factory=list, max_length=7)
    animal: Optional[dict[str, Any]] = None
    island_signals: dict[str, Any] = Field(default_factory=dict)
    provider_config: Optional[ProviderConfig] = None

    @field_validator("keywords")
    @classmethod
    def _trim_life_keywords(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v and v.strip()][:12]


class LifeDiaryResponse(BaseModel):
    role: Role
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    day_index: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=150)
    summary: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=6000)
    source: Literal["model", "template"] = "model"
    mode_used: Literal["live", "mock"] = "mock"
    model_used: Optional[str] = None


class GoalSuggestion(BaseModel):
    scope: TaskScope
    horizon: TaskHorizon
    title: str = Field(min_length=1, max_length=150)
    due_date: Optional[str] = None


class TurnResponse(BaseModel):
    messages: list[ModelMessage] = Field(default_factory=list)
    diary_suggestions: list[DiarySuggestion] = Field(default_factory=list)
    goal_suggestions: list[GoalSuggestion] = Field(default_factory=list)
    mode_used: Literal["mock", "live"]
    usecase: Usecase = Usecase.general
    mood_tags: list[MoodTag] = Field(default_factory=list)
    degraded_reason: Optional[str] = None
    # Media actually received by this service, never inferred from text words.
    received_media: Literal["text", "image", "audio"] = "text"


# ---------------------------------------------------------------------------
# POST /internal/v1/book  (summary timeline, kept for existing clients)
# ---------------------------------------------------------------------------


class BookRequest(BaseModel):
    role: Role
    name: str = Field(min_length=1, max_length=40)
    age: int = Field(ge=1, le=120)
    keywords: list[str] = Field(default_factory=list, max_length=12)
    max_age: int = Field(ge=18, le=80)
    provider_config: Optional[ProviderConfig] = None

class Chapter(BaseModel):
    age: int = Field(ge=1)
    title: str
    summary: str


class BookResponse(BaseModel):
    role: Role
    status: Literal["ready"] = "ready"
    chapters: list[Chapter]
    mode_used: Literal["mock", "live"] = "mock"


# ---------------------------------------------------------------------------
# Long-form life book (~60k chars per role, resumable)
# ---------------------------------------------------------------------------


class BookStartRequest(BaseModel):
    role: Role
    name: str = Field(min_length=1, max_length=40)
    age: int = Field(ge=1, le=120)
    keywords: list[str] = Field(default_factory=list, max_length=12)
    # 第 08 轮：末龄来自角色卡选择的年龄（可为低龄），不再强制 >=18。
    max_age: int = Field(ge=1, le=80)
    target_chars: int = Field(default=60000, ge=1000, le=200000)
    # Account isolation: two accounts with the SAME persona must not share a book.
    # Optional for backward compatibility with legacy direct callers.
    owner_user_id: Optional[str] = Field(default=None, max_length=128)
    provider_config: Optional[ProviderConfig] = None

    @model_validator(mode="after")
    def _check_age_range(self) -> "BookStartRequest":
        if self.max_age < self.age:
            raise ValueError("max_age must be >= age")
        return self


class CharacterCard(BaseModel):
    role: Role
    name: str
    age: int
    keywords: list[str]
    worldview: str
    base_facts: list[str]
    speaking_style: str


class ImportantPerson(BaseModel):
    name: str
    relation: str
    note: str
    fictional: bool = True


class BookChapter(BaseModel):
    age: int = Field(ge=1)
    title: str
    summary: str
    text: str = ""
    chars: int = 0
    key_facts: list[str] = Field(default_factory=list)
    status: Literal["pending", "done", "failed"] = "pending"
    retry_count: int = 0
    # Stable error code only. Never stores credentials or private text.
    error: Optional[str] = Field(default=None, max_length=80)


class BookState(BaseModel):
    book_id: str
    role: Role
    name: str
    # Persisted owner; returned to the business layer for ownership checks.
    owner_user_id: Optional[str] = Field(default=None, max_length=128)
    status: Literal["draft", "generating", "ready"] = "draft"
    target_chars: int
    total_chars: int = 0
    next_age: int = 1
    character_card: CharacterCard
    important_people: list[ImportantPerson] = Field(default_factory=list)
    chapters: list[BookChapter] = Field(default_factory=list)
    updated_at: str = ""
    last_error: Optional[str] = Field(default=None, max_length=80)
    mode_used: Literal["live", "mock"] = "mock"
    # Model identifier recorded for acceptance evidence; never a key.
    model_used: Optional[str] = Field(default=None, max_length=120)


class BookGenerateRequest(BaseModel):
    book_id: str = Field(min_length=1, max_length=120)
    max_chapters: int = Field(default=8, ge=1, le=80)
    # Ownership check on continue: must match the state's owner when both present.
    owner_user_id: Optional[str] = Field(default=None, max_length=128)
    provider_config: Optional[ProviderConfig] = None
    # When true a failed chapter is retried once with the same provider.
    retry_on_failure: bool = True


# ---------------------------------------------------------------------------
# POST /internal/v1/summary
# ---------------------------------------------------------------------------


class SummaryRequest(BaseModel):
    kind: SummaryKind
    scope: Optional[TaskScope] = None
    facts: list[Fact] = Field(default_factory=list, max_length=100)
    notes: list[str] = Field(default_factory=list, max_length=100)


class SummaryResponse(BaseModel):
    title: str
    body: str
    mode_used: Literal["mock", "live"]


# ---------------------------------------------------------------------------
# Voice + vision (business contract)
# ---------------------------------------------------------------------------


class TranscribeRequest(BaseModel):
    audio_base64: str = Field(min_length=1, max_length=8_000_000)
    audio_mime: str = Field(default="audio/webm", max_length=80)
    role: Role = Role.psychological
    provider_config: Optional[ProviderConfig] = None


class TranscribeResponse(BaseModel):
    text: str
    mode_used: Literal["mock", "live", "local"]
    draft: bool = True  # user must be able to correct before sending
    note: str = ""
    locale: str = "zh-CN"  # simplified Mandarin, agreed with the Android client


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    role: Role = Role.psychological
    provider_config: Optional[ProviderConfig] = None
    voice: Optional[str] = Field(default=None, max_length=60)


class SynthesizeResponse(BaseModel):
    audio_base64: Optional[str] = None
    audio_mime: str = "audio/mpeg"
    mode_used: Literal["mock", "live"]
    note: str
    # Playable contract: the Android system Mandarin TTS reads this text when
    # audio_base64 is absent. Plain simplified Chinese, no SSML, <=4000 chars.
    speech_text: str = ""
    locale: str = "zh-CN"


class VisionAnalyzeRequest(BaseModel):
    image_base64: str = Field(min_length=1, max_length=8_000_000)
    image_mime: str = Field(default="image/jpeg", max_length=80)
    text: Optional[str] = Field(default=None, max_length=2000)
    provider_config: Optional[ProviderConfig] = None


class VisionAnalyzeResponse(BaseModel):
    ingredients: list[str] = Field(default_factory=list)
    portion: Optional[str] = None
    portion_known: bool = False
    estimate_range_kcal: Optional[str] = None
    note: str
    mode_used: Literal["mock", "live"]


# ---------------------------------------------------------------------------
# POST /internal/v1/model/test
# ---------------------------------------------------------------------------


class ModelTestRequest(BaseModel):
    role: Role
    provider_config: ProviderConfig


class ModelTestResponse(BaseModel):
    role: Role
    model_status: Literal["mock", "live", "error"]
    message: str


class VersionResponse(BaseModel):
    service: str
    version: str
    python: str
    fastapi: str
    pydantic: str
    httpx: str
    uvicorn: str
    build_date: str


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
