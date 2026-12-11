package com.mori.app.data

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
    val source: String? = null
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
    val source: String = "demo"   // demo | api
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
    val interested: Boolean = false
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
    val bookUpdatedAt: String? = null
)

data class BookChapter(val age: Int, val title: String, val summary: String)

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
    val note: String = "模拟器/虚拟数据，真机由项目组最后实测"
)

/** 语音/照片/热点等界面状态，带真实错误 */
data class VoiceState(
    val recording: Boolean = false,
    val transcribing: Boolean = false,
    val transcript: String = "",
    val permissionState: String = "not_requested", // not_requested | granted | denied
    val error: String? = null,
    val replyPlaying: Boolean = false,
    val lastAudioPath: String? = null
)

data class PhotoDraft(
    val uri: String = "",
    val portion: String = "",
    val ready: Boolean = false
)

data class ChatImage(val base64: String, val mimeType: String)

/** 数据源切换状态 */
enum class DataSource { DEMO, API }

/** 统一的服务结果，真实故障不吞掉 */
sealed class ServiceResult<out T> {
    data class Ok<T>(val data: T, val notice: String? = null) : ServiceResult<T>()
    data class Err(val kind: Kind, val message: String) : ServiceResult<Nothing>() {
        enum class Kind { OFFLINE, HTTP, AUTH, PARSE, PERMISSION }
    }

    fun getOrNull(): T? = (this as? Ok)?.data
}
