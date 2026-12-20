package com.mori.app.data

import org.json.JSONObject

/**
 * 与提示词「三份任务共用的接口约定」对齐的数据结构（snake_case 字段在 Kotlin 中用 camelCase 表达）。
 * 第一轮修复：消息加入 conversationKey（account_id + mode）用于会话隔离。
 */

data class Account(
    val userId: String,
    val displayName: String,
    val timezone: String = "Asia/Shanghai",
    val onboardingComplete: Boolean = false,
    val token: String = ""
)

data class Task(
    val id: String,
    val scope: String,            // physical | psychological
    val horizon: String,          // short | long
    val title: String,
    val dueDate: String,
    val status: String = "pending", // pending | completed | skipped
    val confirmedOn: String? = null,
    val parentId: String? = null,
    val eventId: String? = null,      // 幂等标识
    val reminderFrequency: String = "once", // once | daily | weekly | exam_countdown
    val source: String = "demo"       // demo | api | self_report
)

data class ReportRow(
    val label: String,
    val value: String?,
    val unit: String? = null,
    val source: String? = null,
    // 第 06 轮：对齐 OpenAPI ReportRow，逐条展示观测时间与数据种类；缺失值 value=null。
    val observedAt: String? = null,
    val dataKind: String? = null     // measured | self_report | example | demo
)

data class ReportSection(
    val id: String,
    val title: String,
    val rows: List<ReportRow>
)

data class Report(
    val period: String,           // daily | monthly | yearly
    val scope: String,
    val startDate: String,
    val endDate: String,
    val sections: List<ReportSection>,
    val tasks: List<Task> = emptyList(),
    val previousTasks: List<Task> = emptyList(),
    val hasDemoData: Boolean = true,
    val source: String = "demo",  // demo | api
    // 第 06 轮：对齐 OpenAPI Report 的覆盖与示例标识
    val coverage: Map<String, Int> = emptyMap(),
    val hasExampleData: Boolean = false,
    val generatedAt: String? = null
)

data class Message(
    val id: String,
    val speaker: String,          // user | physical | psychological
    val text: String,
    val createdAt: String,
    val mood: String = "neutral", // neutral | happy | angry
    val topicId: String? = null,
    val conversationKey: String = "",  // P0: account_id + "|" + mode，隔离消息流
    val deleted: Boolean = false       // 私聊无转发；删除后下一轮不再出现
)

data class DiaryEntry(
    val id: String,
    val kind: String,             // ai | physical | psychological
    val origin: String,           // user | ai | role_fiction
    val role: String? = null,     // physical | psychological（角色虚构日记）
    val title: String,
    val body: String,
    val day: String,
    val status: String = "confirmed",
    val readonly: Boolean = false,
    val archiveTag: String? = null,
    val source: String = "demo"   // demo | api | self_report | chat_summary
)

data class Topic(
    val id: String,
    val title: String,
    val summary: String,
    val source: String,
    val sourceName: String,
    val url: String?,
    val publishedAt: String = "2026-12-10",
    val demo: Boolean = true,
    val interested: Boolean = false,
    val reason: String? = null,
    val sourceStatus: String = "ok",
    val sourceKind: String = "example",
    val category: String = ""   // 第 13 轮：领域分类（热搜/热梗/知识/科技/娱乐/生活/资讯）
)

data class Companion(
    val role: String,
    val name: String,
    val age: Int,
    val keywords: List<String>,
    val modelStatus: String = "mock",
    val bookStatus: String = "empty", // empty | generating | ready | failed
    val bookChapters: List<BookChapter> = emptyList(),
    val bookMaxAge: Int = 0,
    val bookProgress: Int = 0,          // 人生书生成进度 0-100，对齐 GET /v1/companions/{role}/book
    val bookUpdatedAt: String? = null,
    val animalId: String? = null,
    val animalEmoji: String? = null,
    val animalEn: String? = null,
    val animalSpecies: String? = null,
    val animalPersonality: String? = null,
    val islandRegion: String? = null,
    val islandRegionKey: String? = null,
    val islandRegionFunction: String? = null,
    val bornOn: String? = null,
    val lifeDay: Int = 1,
    val animalColor: String? = null,
    val animalIdentity: String? = null,
    val animalTraits: String? = null,
    val animalProps: String? = null,
    val animalAppearance: String? = null,
    val animalCustom: Boolean = false
)

data class AnimalOption(
    val id: String,
    val emoji: String,
    val species: String,
    val nameCn: String,
    val nameEn: String,
    val personality: String,
    val region: String,
    val regionKey: String,
    val regionFunction: String,
    val regionEffect: String,
    val preferredRole: String,
    val color: String? = null,
    val identity: String? = null,
    val traits: String? = null,
    val props: String? = null,
    val appearance: String? = null,
    val custom: Boolean = false
)

/** 用户自由创建的角色：物种与名字必填，其余是可选基础设定。 */
data class CustomAnimal(
    val species: String,
    val name: String,
    val nameEn: String? = null,
    val personality: String? = null,
    val identity: String? = null,
    val traits: String? = null,
    val props: String? = null,
    val appearance: String? = null,
    val emoji: String? = null,
    val color: String? = null,
    val region: String? = null
) {
    fun toJson(): JSONObject = JSONObject()
        .put("species", species)
        .put("name", name)
        .apply { nameEn?.takeIf { it.isNotBlank() }?.let { put("name_en", it) } }
        .apply { personality?.takeIf { it.isNotBlank() }?.let { put("personality", it) } }
        .apply { identity?.takeIf { it.isNotBlank() }?.let { put("identity", it) } }
        .apply { traits?.takeIf { it.isNotBlank() }?.let { put("traits", it) } }
        .apply { props?.takeIf { it.isNotBlank() }?.let { put("props", it) } }
        .apply { appearance?.takeIf { it.isNotBlank() }?.let { put("appearance", it) } }
        .apply { emoji?.takeIf { it.isNotBlank() }?.let { put("emoji", it) } }
        .apply { color?.takeIf { it.isNotBlank() }?.let { put("color", it) } }
        .apply { region?.takeIf { it.isNotBlank() }?.let { put("region", it) } }
}

data class BookChapter(val age: Int, val title: String, val summary: String)

/**
 * 断点人生书任务（第 07 轮）：对应业务 /v1/companions/{role}/book/start|progress|continue 的 BookJobOut。
 * 只承载逐龄摘要与进度，不含长篇正文；ownerUserId 用于向用户展示归属，App 不据此做鉴权。
 */
data class BookJob(
    val bookId: String? = null,
    val role: String,
    val ownerUserId: String? = null,
    val status: String = "empty",        // empty | draft | generating | ready
    val nextAge: Int = 1,
    val totalChars: Int = 0,
    val targetChars: Int = 0,
    val maxAge: Int = 0,
    val chapters: List<BookChapter> = emptyList(),
    val notice: String? = null
) {
    val progress: Int
        get() = if (targetChars <= 0) 0 else (totalChars * 100 / targetChars).coerceIn(0, 100)

    val canContinue: Boolean
        get() = status in setOf("draft", "generating", "failed") && nextAge <= maxAge
}

data class Milestone(
    val icon: String,
    val title: String,
    val detail: String,
    val archiveTag: String
)

/** 个人记忆：来源 + 删除 + 30 天回收站 + 恢复 */
data class MemoryItem(
    val id: String,
    val content: String,
    val source: String,        // self_report | chat_summary | public | wearable
    val createdAt: String,
    val deletedAt: String? = null, // null 表示未删除
    val shared: Boolean = false,   // 仅从独立授权的摘要选择
    val accountKey: String = "",
    val kind: String = "diary"
)

/** 穿戴数据来源状态：可追溯 */
data class WearableState(
    val apiAvailable: Boolean = false,
    val permissionGranted: Boolean = false,
    val permissionState: String = "not_requested", // not_requested | granted | denied | revoked
    val source: String = "demo",       // band | demo | manual
    val sourceName: String = "示例数据",
    val lastSyncAt: String? = null,
    val steps: String = "暂无记录",
    val note: String = "模拟器/虚拟数据，真机由项目组最后实测",
    // 第 06 轮：逐条可追溯记录（日期/来源/单位）。压力/情绪/元气仅列有来源者。
    val records: List<WearableRecord> = emptyList(),
    val windowStart: String? = null,
    val windowEnd: String? = null,
    val statusReason: String? = null
)

/** 转写草稿：R9-04 需要 transcript_id 走确认接口提交修订稿 */
data class VoiceTranscript(
    val text: String,
    val id: String? = null,
    val modeUsed: String = "mock",
    val note: String = ""
)

/** 语音/照片/热点等界面状态，带真实错误 */
data class VoiceState(
    val recording: Boolean = false,
    val transcribing: Boolean = false,
    val transcript: String = "",
    val transcriptId: String? = null,   // R9-04：确认接口需要
    val permissionState: String = "not_requested", // not_requested | granted | denied
    val error: String? = null,
    val replyPlaying: Boolean = false,
    val lastAudioPath: String? = null
)

/** R9-04：餐照分析结果，带示例/来源标记与可解释依据 */
data class MealAnalysis(
    val ingredients: List<String> = emptyList(),
    val portion: String? = null,
    val portionKnown: Boolean = false,
    val estimateRangeKcal: String? = null,
    val note: String = "",
    val modeUsed: String = "mock",
    val example: Boolean = true
)

data class PhotoDraft(
    val uri: String = "",
    val portion: String = "",
    val ready: Boolean = false,
    val analyzing: Boolean = false,
    val analysis: MealAnalysis? = null,
    val error: String? = null
)

data class ChatImage(val base64: String, val mimeType: String)

// ==================== 第 06 轮新增数据结构 ====================

/**
 * 首次问答的结构化答案，按 OpenAPI OnboardingIn 公共合同提交。
 * 未答项保持 null / 空集合——绝不填默认值冒充用户选择。
 */
data class OnboardingAnswers(
    val mood: String? = null,
    val interests: List<String> = emptyList(),
    val researchTopics: List<String> = emptyList(),
    val concerns: List<String> = emptyList(),
    val emotionalPressure: String? = null,
    val financialPressure: String? = null,
    val favoriteSports: List<String> = emptyList(),
    val heightCm: Double? = null,
    val weightKg: Double? = null,
    val sleepNote: String? = null,
    val activityNote: String? = null,
    // Neither field is serialized to the service or the conversation context.
    val localBirthday: String = "",
    val localGender: String = ""
)

/**
 * 穿戴逐条记录，对齐 OpenAPI WearableRecordIn。
 * metricKey: steps | sleep | heart_rate | blood_oxygen | stress | mood | vitality
 * source: wearable(手环) | demo(模拟) | manual(手工)
 */
data class WearableRecord(
    val day: String,
    val metricKey: String,
    val value: String,
    val unit: String = "",
    val source: String = "demo",          // wearable | manual | demo
    val sourceName: String = "示例数据",
    val externalId: String? = null,
    // 第 12 轮：来源溯源字段。缺失（value 为 null/空）与 0 严格区分；dataKind=missing 表示设备未返回。
    val collectedAt: String? = null,
    val timezone: String? = null,
    val authorizationScope: String? = null,
    val dataType: String? = null,
    val dataKind: String = "observed"     // observed | missing | demo
)

/** 穿戴导入结果，对齐 WearableImportOut */
data class WearableImportResult(val accepted: Int, val updated: Int, val unchanged: Int)

/** 第 12 轮：华为运动健康连接状态，对齐 HealthConnectionOut */
data class HealthConnection(
    val status: String = "unbound",        // unbound | connected | revoked
    val provider: String = "none",         // none | health_connect | huawei_health_kit
    val sourceName: String? = null,
    val externalAccount: String? = null,
    val authorizedScopes: List<String> = emptyList(),
    val physicalAccess: Boolean = true,
    val psychologicalAccess: Boolean = true,
    val lastSyncAt: String? = null,
    val lastSyncStatus: String? = null,
    val revokedAt: String? = null,
    val canReadPhysical: Boolean = false,
    val canReadPsychological: Boolean = false,
    val note: String? = null
)

/** 第 12 轮：官方开放能力清单项，对齐 HealthMetricCapability */
data class HealthCapability(
    val metricKey: String,
    val label: String,
    val scope: String,
    val unit: String,
    val openLevel: String,
    val huaweiSupport: String,
    val huaweiDataType: String,
    val manualEntryAllowed: Boolean
)

/** 第 12 轮：同步运行溯源，对齐 HealthSyncRunOut */
data class HealthSyncRun(
    val id: String,
    val status: String,
    val accepted: Int,
    val updated: Int,
    val unchanged: Int,
    val mode: String,
    val createdAt: String,
    val note: String? = null
)

/** 第 12 轮：可读取的健康观测，对齐 HealthObservationOut */
data class HealthObservation(
    val day: String,
    val metricKey: String,
    val label: String,
    val value: String?,
    val unit: String,
    val source: String,
    val sourceName: String?,
    val dataKind: String,                  // observed | missing | demo
    val collectedAt: String? = null
)

/** 第 12 轮：健康数据同步结果，对齐 HealthSyncOut */
data class HealthSyncResult(
    val ok: Boolean,
    val reason: String? = null,
    val runId: String? = null,
    val accepted: Int = 0,
    val updated: Int = 0,
    val unchanged: Int = 0,
    val status: String? = null
)

/** 第 12 轮：任务确认线索，仅作提醒，不据此断言完成/情绪/疾病 */
data class ExamPrompt(
    val eligible: Boolean,
    val reason: String? = null,
    val suggestedQuestion: String? = null,
    val signals: List<String> = emptyList(),
    val taskId: String? = null
)

/** 提醒事件，对齐 ReminderOut / ReminderEventOut */
data class Reminder(
    val id: String,
    val taskId: String,
    val title: String,
    val triggerAt: String,
    val frequency: String = "once",
    val status: String = "pending",
    val note: String? = null,
    val events: List<String> = emptyList()
)

/** 小家状态，对齐 RoomOut + 端上标注的示例素材。 */
data class RoomState(
    val physicalOutfit: String = "日常",
    val psychologicalOutfit: String = "日常",
    val physicalEmotion: String = "neutral",
    val psychologicalEmotion: String = "neutral",
    val physicalBubble: String = "",
    val psychologicalBubble: String = "",
    val exampleAssets: Boolean = true,
    val source: String = "demo"   // demo | api
)

/** 人生书单一搭子的进度快照，对齐 GET /v1/companions/{role}/book */
data class BookState(
    val role: String,
    val status: String = "empty",   // empty | generating | ready | failed
    val progress: Int = 0,
    val chapters: List<BookChapter> = emptyList(),
    val maxAge: Int = 0,
    val verifiedDate: String? = null,
    val errorMessage: String? = null
)

/**
 * 第 08 轮：小家旁观状态（对齐 GET /v1/room/watch 的 WatchRoomOut）。
 * bubbles 只含两位搭子本轮公开发言；moodTags 的 basis=fictional，不混入私聊原文。
 */
data class WatchBubble(val role: String, val text: String, val mood: String = "neutral")
data class MoodTag(val role: String, val mood: String, val basis: String = "fictional", val source: String = "")
data class WatchRoom(
    val bubbles: List<WatchBubble> = emptyList(),
    val moodTags: List<MoodTag> = emptyList(),
    val physicalOutfit: String = "",
    val psychologicalOutfit: String = ""
)

/** 数据源切换状态 */
enum class DataSource { DEMO, API }

/** 统一的服务结果，真实故障不吞掉 */
sealed class ServiceResult<out T> {
    data class Ok<T>(
        val data: T,
        val notice: String? = null,
        val journalAnchorId: String? = null
    ) : ServiceResult<T>()
    data class Err(val kind: Kind, val message: String) : ServiceResult<Nothing>() {
        enum class Kind { OFFLINE, HTTP, AUTH, PARSE, PERMISSION }
    }

    fun getOrNull(): T? = (this as? Ok)?.data
}
