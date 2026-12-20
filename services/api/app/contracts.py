"""外部约定的 API 类型（snake_case，UTF-8）。

这里的类型是业务服务与安卓端之间的稳定契约；模型服务 8001 的内部类型在
companion_client.py 中以普通 dict 构造，不暴露给 App。
"""

from __future__ import annotations

from typing import Any, Literal, Optional, Union

from pydantic import AliasChoices, BaseModel, Field, SecretStr, model_validator

Role = Literal["physical", "psychological"]
Mode = Literal["physical", "psychological", "group", "watch"]
TopicKey = Literal["wellbeing", "news", "fiction"]
Mood = Literal["neutral", "happy", "angry"]
DiaryKind = Literal["ai", "physical", "psychological"]
DiaryOrigin = Literal["user", "ai"]
DiaryStatus = Literal["draft", "confirmed"]
Horizon = Literal["short", "long"]
TaskStatus = Literal["pending", "completed", "skipped"]
ArchiveTag = Literal["milestone", "people", "book", "hobby"]
Period = Literal["daily", "monthly", "yearly"]
ProviderId = Literal["mock", "server_configured", "deepseek", "doubao"]
Audience = Literal["self", "other_companion", "group", "watch", "recommendation", "third_party"]
AuthorizationStatus = Literal["active", "rejected", "revoked"]
Frequency = Literal["once", "daily", "weekly"]
ReminderStatus = Literal["scheduled", "triggered", "closed", "skipped"]
MemoryKind = Literal["diary", "summary", "chat"]
TopicSource = Literal["github", "news", "demo"]


class Message(BaseModel):
    id: str
    speaker: Literal["user", "physical", "psychological"]
    text: str
    created_at: str
    mood: Mood
    topic_id: Optional[str] = None


class DiaryEntry(BaseModel):
    id: str
    kind: DiaryKind
    origin: DiaryOrigin
    role: Optional[Role] = None
    title: str
    body: str
    day: str
    status: DiaryStatus
    readonly: bool
    use_in_chat: bool
    archive_tag: Optional[ArchiveTag] = None
    is_example: bool = False


class Task(BaseModel):
    id: str
    scope: Role
    horizon: Horizon
    title: str
    due_date: str
    status: TaskStatus
    confirmed_on: Optional[str] = None
    parent_id: Optional[str] = None


class ReportRow(BaseModel):
    label: str
    value: Optional[str] = None
    unit: Optional[str] = None
    source: Optional[str] = None
    observed_at: Optional[str] = None
    data_kind: Optional[str] = None


class ReportSection(BaseModel):
    id: str
    title: str
    rows: list[ReportRow]


class Report(BaseModel):
    period: Period
    scope: Role
    start_date: str
    end_date: str
    sections: list[ReportSection]
    tasks: list[Task]
    previous_tasks: list[Task]
    has_demo_data: bool
    generated_at: str
    coverage: dict[str, Any]
    demo_rows: list[ReportRow] = Field(default_factory=list)
    example_rows: list[ReportRow] = Field(default_factory=list)
    has_example_data: bool = False
    has_journal_data: bool = False
    # 第 12 轮：目标/上期回顾/下阶段规划/缺失指标，作为顶层增强字段，不改动 sections 列表。
    enhancements: dict[str, Any] = Field(default_factory=dict)
    missing_data_count: int = 0


class AnimalOption(BaseModel):
    id: str
    emoji: str
    species: str
    name_cn: str
    name_en: str
    personality: str
    region: str
    region_key: str
    region_function: str
    region_effect: str
    preferred_role: Role
    color: Optional[str] = None
    identity: Optional[str] = None
    traits: Optional[str] = None
    props: Optional[str] = None
    appearance: Optional[str] = None
    custom: bool = False


class CustomAnimalIn(BaseModel):
    """用户自由创建的角色：物种与名字必填，其余是可选的基础设定。"""

    species: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=40)
    name_en: Optional[str] = Field(default=None, max_length=40)
    personality: Optional[str] = Field(default=None, max_length=80)
    identity: Optional[str] = Field(default=None, max_length=80)
    traits: Optional[str] = Field(default=None, max_length=400)
    world_view: Optional[str] = Field(default=None, max_length=400)
    props: Optional[str] = Field(default=None, max_length=300)
    appearance: Optional[str] = Field(default=None, max_length=300)
    emoji: Optional[str] = Field(default=None, max_length=8)
    color: Optional[str] = Field(default=None, max_length=20)
    region: Optional[str] = Field(default=None, max_length=20)
    preferred_role: Optional[Role] = None


class AnimalChoice(BaseModel):
    """单个搭子的选择：预设用 animal_id，自定义用 custom 对象（二选一）。"""

    animal_id: Optional[str] = Field(default=None, max_length=32)
    custom: Optional[CustomAnimalIn] = None


class AnimalSelectIn(BaseModel):
    # 兼容旧客户端：直接传两位预设编号。
    physical_animal: Optional[str] = Field(default=None, max_length=32)
    psychological_animal: Optional[str] = Field(default=None, max_length=32)
    # 新客户端：结构化选择，支持预设 + 自定义并存。
    physical: Optional[AnimalChoice] = None
    psychological: Optional[AnimalChoice] = None

    @model_validator(mode="after")
    def _ensure_choice(self) -> "AnimalSelectIn":
        for role in ("physical", "psychological"):
            legacy = getattr(self, f"{role}_animal")
            structured = getattr(self, role)
            if not legacy and not (structured and (structured.animal_id or structured.custom)):
                raise ValueError(f"{role} requires animal_id or custom")
        return self


class AnimalSelectOut(BaseModel):
    physical: dict[str, Any]
    psychological: dict[str, Any]
    born_on: str


class Companion(BaseModel):
    role: Role
    name: str
    age: int
    keywords: list[str]
    book_status: Literal["empty", "ready"]
    can_edit: bool
    model_status: str
    animal_id: Optional[str] = None
    animal_emoji: Optional[str] = None
    animal_en: Optional[str] = None
    animal_species: Optional[str] = None
    animal_personality: Optional[str] = None
    island_region: Optional[str] = None
    island_region_key: Optional[str] = None
    island_region_function: Optional[str] = None
    animal_color: Optional[str] = None
    animal_identity: Optional[str] = None
    animal_traits: Optional[str] = None
    animal_props: Optional[str] = None
    animal_appearance: Optional[str] = None
    animal_custom: bool = False


class BookChapter(BaseModel):
    age: int
    title: str
    summary: str


class CompanionBook(BaseModel):
    role: Role
    status: Literal["empty", "ready"]
    chapters: list[BookChapter]
    owner_user_id: Optional[str] = None
    model_version: Optional[str] = None
    provider: Optional[str] = None
    verified_date: Optional[str] = None


class TopicItem(BaseModel):
    id: str
    title: str
    summary: str
    source: str
    source_name: str
    url: Optional[str] = None
    published_at: Optional[str] = None
    demo: bool
    source_kind: str = "example"  # real_github（真实原链接）/ example（新闻示例）/ real
    topic: Optional[str] = None
    freshness: str = "fresh"       # fresh / expired
    source_status: str = "ok"      # ok / unavailable / rate_limited / network_error
    reason: Optional[str] = None   # 推荐理由：为何按当前兴趣/搭子偏好推荐
    external_id: Optional[str] = None
    fetched_at: Optional[str] = None


class SessionIn(BaseModel):
    display_name: str = "演示用户"
    timezone: str = "Asia/Shanghai"


class SessionOut(BaseModel):
    user_id: str
    account_id: str
    token: str
    display_name: str
    timezone: str
    onboarding_complete: bool


class AccountOut(BaseModel):
    user_id: str
    account_id: str
    display_name: str
    timezone: str
    onboarding_complete: bool


class VoiceTranscript(BaseModel):
    id: Optional[str] = None
    text: str
    mode_used: Literal["mock", "live", "local"]
    draft: bool = True
    confirmed: bool = False
    note: str = ""


class HealthProfileIn(BaseModel):
    favorite_sports: list[str] = Field(default_factory=list)
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    sleep_note: Optional[str] = None
    activity_note: Optional[str] = None


class OnboardingIn(BaseModel):
    mood: Optional[str] = None
    interests: list[str] = Field(default_factory=list)
    research_topics: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    # 项目书把情感压力与经济压力单列，均可选、可跳过。
    emotional_pressure: Optional[str] = None
    financial_pressure: Optional[str] = None
    health_profile: HealthProfileIn = Field(default_factory=HealthProfileIn)


class CompanionIn(BaseModel):
    name: str
    age: int = Field(ge=1, le=120)
    keywords: list[str] = Field(default_factory=list)


class BookIn(BaseModel):
    max_age: int = Field(ge=18, le=80)


class ModelConfigIn(BaseModel):
    provider_id: ProviderId
    model: str
    api_key: Optional[str] = None  # 只进进程内存，绝不入库/回显/记日志


class ModelConfigOut(BaseModel):
    role: Role
    provider_id: ProviderId
    model: str
    model_status: str


class ModelTestOut(BaseModel):
    role: Role
    model_status: str
    message: str


class SharedModelIn(BaseModel):
    api_key: SecretStr = Field(min_length=1, max_length=512)


class SharedModelOut(BaseModel):
    roles: list[Role]
    model_status: Literal["live"]
    model: str


class ChatTurnIn(BaseModel):
    request_id: str
    text: Optional[str] = None
    topic: Optional[TopicKey] = None
    share_summary: bool = False
    share_wearable: bool = False
    image_base64: Optional[str] = None
    image_mime: Optional[str] = None
    # 录音入口：与图片一样只在模型侧做热量/内容估算，业务层不保存原始媒体。
    audio_base64: Optional[str] = None
    audio_mime: Optional[str] = None


class WatchPauseIn(BaseModel):
    paused: bool = True


class WatchPauseOut(BaseModel):
    mode: Literal["watch"] = "watch"
    paused: bool


class ReminderPrompt(BaseModel):
    reminder_id: str
    task_id: str
    text: str
    trigger_at: str
    frequency: Frequency
    consent: bool = True


class ChatTurnOut(BaseModel):
    messages: list[Message]
    task_prompts: list[Task]
    drafts: list[DiaryEntry]
    mode_used: Literal["mock", "live"]
    # 下面两个是可选的解释性字段：上游降级说明与模型提出但未落库的任务建议。
    notice: Optional[str] = None
    goal_suggestions: list[dict[str, Any]] = Field(default_factory=list)
    reminder_prompts: list[ReminderPrompt] = Field(default_factory=list)
    context_diagnostic: dict[str, Any] = Field(default_factory=dict)
    journal_anchor_id: str | None = None


class DiaryIn(BaseModel):
    title: str
    body: str
    day: str
    use_in_chat: bool = False
    archive_tag: Optional[ArchiveTag] = None
    example: bool = False  # 明确标记的示例历史，不进入真实统计


class DiaryPatch(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    status: Optional[DiaryStatus] = None
    use_in_chat: Optional[bool] = None


class TaskIn(BaseModel):
    scope: Role
    horizon: Horizon
    title: str
    due_date: str
    parent_id: Optional[str] = None


class TaskConfirmIn(BaseModel):
    event_id: str
    status: Literal["completed", "skipped"]
    confirmed_on: str


class WearableRecordIn(BaseModel):
    day: str
    metric_key: str
    value: Optional[Union[int, float, str]] = None
    unit: Optional[str] = None
    source: Literal["wearable", "demo"]
    source_name: str
    external_id: Optional[str] = None
    # 第 08 轮：来源溯源——采集时间/时区/授权范围/数据类型。
    collected_at: Optional[str] = None
    timezone: Optional[str] = None
    authorization_scope: Optional[str] = None
    data_type: Optional[str] = None


class WearableImportIn(BaseModel):
    records: list[WearableRecordIn] = Field(default_factory=list)


class RoomOut(BaseModel):
    physical_outfit: str = ""
    psychological_outfit: str = ""


# ---------- 数据授权 ----------

class SharedSummaryIn(BaseModel):
    scope: Role
    title: str
    body: str
    audiences: list[Audience] = Field(default_factory=list)


class AuthorizationIn(BaseModel):
    scope: Role
    audience: Audience
    summary_id: Optional[str] = None
    note: Optional[str] = None


class AuthorizationOut(BaseModel):
    id: str
    scope: Role
    audience: Audience
    summary_id: Optional[str] = None
    status: AuthorizationStatus
    note: Optional[str] = None
    granted_at: str
    revoked_at: Optional[str] = None
    created_at: str


class SharedSummaryOut(BaseModel):
    id: str
    user_id: str
    scope: Role
    title: str
    body: str
    revoked: bool
    created_at: str
    authorizations: list[AuthorizationOut] = Field(default_factory=list)


class ContextDiagnosticOut(BaseModel):
    blocked_sources: list[str]
    mode_audiences: dict[str, list[str]]
    shared_source: str


# ---------- 提醒 ----------

class ReminderIn(BaseModel):
    task_id: str
    title: str
    trigger_at: str  # 本地时间，如 2026-12-10T09:00
    consent: bool
    frequency: Frequency = "once"
    note: Optional[str] = None


class ReminderFrequencyIn(BaseModel):
    frequency: Frequency


class ReminderRescheduleIn(BaseModel):
    trigger_at: str


class ReminderEventOut(BaseModel):
    event_type: str
    detail: Optional[str] = None
    occurred_at: str


class ReminderOut(BaseModel):
    id: str
    user_id: str
    task_id: str
    title: str
    trigger_at: str
    timezone: str
    consent: bool
    frequency: Frequency
    status: ReminderStatus
    revision: int
    note: Optional[str] = None
    created_at: str
    closed_at: Optional[str] = None
    events: list[ReminderEventOut] = Field(default_factory=list)


# ---------- 穿戴 / 记忆 / 话题 ----------

class WearableMetricStatus(BaseModel):
    metric_key: str
    label: str
    scope: str
    available: bool
    value: Optional[Union[int, float, str]] = None
    unit: Optional[str] = None
    source_name: Optional[str] = None
    collected_at: Optional[str] = None
    timezone: Optional[str] = None
    authorization_scope: Optional[str] = None
    data_type: Optional[str] = None
    display: str  # 有值显示 值+单位，无来源显示「暂无记录」


class WearableStatusOut(BaseModel):
    available: bool
    reason: Optional[str] = None
    source: Optional[str] = None
    source_name: Optional[str] = None
    last_sync_at: Optional[str] = None
    window_start: str
    window_end: str
    metrics: list[WearableMetricStatus] = Field(default_factory=list)


class WearableImportOut(BaseModel):
    accepted: int
    updated: int
    unchanged: int = 0


class MemoryItemOut(BaseModel):
    """安卓端 GET /v1/memories 的列表项：记忆可枚举，才能逐条删除/恢复。"""

    kind: MemoryKind
    ref_id: str
    label: str
    detail: Optional[str] = None
    source: Optional[str] = None
    created_at: Optional[str] = None


class MemoryCreateIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000, validation_alias=AliasChoices("text", "body", "content"))


class MemoryDeleteIn(BaseModel):
    kind: MemoryKind
    ref_id: str
    label: str


class MemoryDeleteOut(BaseModel):
    id: str
    kind: MemoryKind
    ref_id: str
    label: str
    deleted_at: str
    purge_after: str


class RecycleItemOut(BaseModel):
    id: str
    kind: MemoryKind
    ref_id: str
    label: str
    deleted_at: str
    purge_after: str
    days_remaining: int


class RestoreIn(BaseModel):
    authorization_id: Optional[str] = None


class RestoreOut(BaseModel):
    id: str
    state: Literal["restored", "authorization_required", "expired"]
    message: str
    action: Optional[str] = None


class PurgeOut(BaseModel):
    purged: int


class TopicIn(BaseModel):
    id: str
    title: str
    summary: str
    source: TopicSource
    source_name: str
    url: Optional[str] = None
    published_at: Optional[str] = None
    demo: bool = False
    topic: Optional[str] = None
    source_status: Literal["ok", "unavailable", "rate_limited", "network_error"] = "ok"
    reason: Optional[str] = None
    external_id: Optional[str] = None
    fetched_at: Optional[str] = None

    @model_validator(mode="after")
    def _reserve_rss_ids(self) -> "TopicIn":
        # 按 id 更新或按 external_id 去重时，客户端都不能改写公共订阅缓存。
        if self.id.startswith("rss_") or (self.external_id or "").startswith("rss_"):
            raise ValueError("rss_ 标识仅供服务端订阅使用")
        return self


class HotspotSourceOut(BaseModel):
    name: str
    category: str
    supported: bool
    site: Optional[str] = None
    note: Optional[str] = None


class TopicSettingsOut(BaseModel):
    """外部兴趣请求开关：关闭后只展示已缓存/示例来源，不发起新请求。"""
    external_requests_enabled: bool = True
    reason: Optional[str] = None


class TopicSettingsIn(BaseModel):
    external_requests_enabled: bool


class ExampleSeedOut(BaseModel):
    seeded: int
    days: list[str]


# ---------- 第六轮：断点人生书 / 语音 / 热点 / 小家 ----------

class BookJobIn(BaseModel):
    # 第 08 轮：末龄来自角色卡选择的年龄（可为低龄），不再强制 >=18。
    max_age: int = Field(ge=1, le=80)
    target_chars: int = Field(default=60000, ge=1000, le=200000)
    retry_on_failure: bool = True


class BookContinueIn(BaseModel):
    max_chapters: int = Field(default=8, ge=1, le=80)
    retry_on_failure: bool = True


class BookChapterBrief(BaseModel):
    age: int
    title: str
    summary: str
    status: str = "pending"
    chars: int = 0


class BookJobOut(BaseModel):
    book_id: Optional[str] = None
    role: Role
    owner_user_id: Optional[str] = None
    status: Literal["empty", "draft", "generating", "ready"]
    next_age: int = 1
    total_chars: int = 0
    target_chars: int = 0
    max_age: int = 0
    chapters: list[BookChapterBrief] = Field(default_factory=list)
    model_version: Optional[str] = None
    provider: Optional[str] = None
    verified_date: Optional[str] = None
    notice: Optional[str] = None


class LifeDiaryIn(BaseModel):
    day: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class LifeDiaryOut(BaseModel):
    role: Role
    day: str
    born_on: str
    day_index: int
    life_day: int
    display_age: int
    title: str
    summary: str
    text: str
    source: Literal["model", "template"]
    mode_used: Literal["live", "mock"]
    diary_id: str
    message_id: str
    animal_id: Optional[str] = None
    animal_name_cn: Optional[str] = None
    animal_name_en: Optional[str] = None
    animal_species: Optional[str] = None
    animal_color: Optional[str] = None
    animal_identity: Optional[str] = None
    island_region: Optional[str] = None
    island_effect: Optional[str] = None
    animal_custom: bool = False
    notice: Optional[str] = None


class CompanionOut(BaseModel):
    """GET /v1/companions 单条（在 Companion 基础上补充安卓需要的进度字段）。"""

    role: Role
    name: str
    age: int
    keywords: list[str]
    book_status: Literal["empty", "ready"]
    can_edit: bool
    model_status: str
    book_progress: int = 0
    book_updated_at: Optional[str] = None
    book_max_age: int = 0
    animal_id: Optional[str] = None
    animal_emoji: Optional[str] = None
    animal_en: Optional[str] = None
    animal_species: Optional[str] = None
    animal_personality: Optional[str] = None
    island_region: Optional[str] = None
    island_region_key: Optional[str] = None
    island_region_function: Optional[str] = None
    animal_color: Optional[str] = None
    animal_identity: Optional[str] = None
    animal_traits: Optional[str] = None
    animal_props: Optional[str] = None
    animal_appearance: Optional[str] = None
    animal_custom: bool = False
    born_on: Optional[str] = None
    life_day: int = 1


class MealAnalyzeIn(BaseModel):
    """第九轮 R9-04：餐照分析。图片必填，用户补充的份量/食材走 text。"""
    image_base64: str = Field(min_length=1)
    image_mime: str = "image/jpeg"
    text: Optional[str] = None
    role: Role = "physical"


class MealAnalyzeOut(BaseModel):
    ingredients: list[str] = Field(default_factory=list)
    portion: Optional[str] = None
    portion_known: bool = False
    estimate_range_kcal: Optional[str] = None
    note: str = ""
    mode_used: Literal["mock", "live"] = "mock"
    example: bool = True  # 示例候选标记；即使 mode_used=live 也据 note/source 判定


class SynthesizeIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    role: Role
    voice: Optional[str] = None


class SynthesizeOut(BaseModel):
    audio_base64: Optional[str] = None
    audio_mime: str = "audio/mpeg"
    mode_used: Literal["mock", "live"]
    note: str = ""


class TranscriptConfirmIn(BaseModel):
    transcript_id: str
    request_id: str
    mode: Literal["physical", "psychological", "group"]
    # 第九轮：用户可编辑转写草稿；确认时提交修订稿。留空时回退到原始转写文本。
    edited_text: Optional[str] = None


class TranscriptConfirmOut(BaseModel):
    journal_anchor_id: str | None = None
    # message 保留为兼容字段：落库的用户修订稿（speaker=user）。
    message: Message
    # 第九轮：确认后进入原会话对话生成链，返回真实搭子回复与整段历史。
    messages: list[Message] = Field(default_factory=list)
    notice: Optional[str] = None
    mode_used: Literal["mock", "live"] = "mock"
    state: Literal["confirmed"] = "confirmed"


class WatchBubble(BaseModel):
    role: str
    text: str
    mood: Mood


class MoodTagOut(BaseModel):
    role: str
    mood: Mood
    basis: Literal["self_report", "wearable", "fictional", "none"]
    source: Optional[str] = None


class WatchRoomOut(BaseModel):
    bubbles: list[WatchBubble]
    mood_tags: list[MoodTagOut]
    physical_outfit: str = ""
    psychological_outfit: str = ""


class TopicInterestOut(BaseModel):
    topic_id: str
    interested: bool


class RescheduleTaskIn(BaseModel):
    due_date: str


class ResumeReminderOut(BaseModel):
    id: str
    status: ReminderStatus
    events: list[ReminderEventOut] = Field(default_factory=list)


# ---------- 第十二轮：运动健康真实接入 ----------

class HealthConnectionOut(BaseModel):
    status: str                       # unbound | connected | revoked
    provider: str = "none"            # none | health_connect | huawei_health_kit
    source_name: Optional[str] = None
    external_account: Optional[str] = None
    authorized_scopes: list[str] = Field(default_factory=list)
    physical_access: bool = True
    psychological_access: bool = True
    last_sync_at: Optional[str] = None
    last_sync_status: Optional[str] = None
    revoked_at: Optional[str] = None
    can_read_physical: bool = False
    can_read_psychological: bool = False
    note: Optional[str] = None


class HealthConnectIn(BaseModel):
    provider: Literal["health_connect", "huawei_health_kit"] = "health_connect"
    source_name: str = "Health Connect"
    external_account: Optional[str] = None
    authorized_scopes: list[str] = Field(default_factory=list)
    physical_access: bool = True
    psychological_access: bool = True


class HealthAccessIn(BaseModel):
    physical_access: Optional[bool] = None
    psychological_access: Optional[bool] = None


class HealthMetricCapability(BaseModel):
    metric_key: str
    label: str
    scope: str
    unit: str
    open_level: str
    huawei_support: str
    huawei_data_type: str
    manual_entry_allowed: bool


class HealthSyncIn(BaseModel):
    records: list[WearableRecordIn] = Field(default_factory=list)
    mode: Literal["incremental", "backfill"] = "incremental"


class HealthSyncOut(BaseModel):
    ok: bool
    reason: Optional[str] = None
    run_id: Optional[str] = None
    accepted: int = 0
    updated: int = 0
    unchanged: int = 0
    status: Optional[str] = None


class HealthObservationOut(BaseModel):
    day: str
    metric_key: str
    label: str
    value: Optional[Union[int, float, str]] = None
    unit: str = ""
    source: str
    source_name: Optional[str] = None
    data_kind: str = "observed"       # observed | missing | demo
    collected_at: Optional[str] = None
    timezone: Optional[str] = None
    authorization_scope: Optional[str] = None


class HealthSyncRunOut(BaseModel):
    id: str
    status: str
    accepted: int
    updated: int
    unchanged: int
    mode: str
    created_at: str
    note: Optional[str] = None


class HealthDeleteIn(BaseModel):
    metric_key: Optional[str] = None
    day: Optional[str] = None


class HealthDeleteOut(BaseModel):
    deleted: int


class ExamPromptOut(BaseModel):
    eligible: bool
    reason: Optional[str] = None
    suggested_question: Optional[str] = None
    signals: list[str] = Field(default_factory=list)
    task_id: Optional[str] = None


class HealthCapabilityListOut(BaseModel):
    items: list[HealthMetricCapability] = Field(default_factory=list)


class HealthObservationListOut(BaseModel):
    items: list[HealthObservationOut] = Field(default_factory=list)


class HealthSyncRunListOut(BaseModel):
    items: list[HealthSyncRunOut] = Field(default_factory=list)
