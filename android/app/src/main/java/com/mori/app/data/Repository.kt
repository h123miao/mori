package com.mori.app.data

/**
 * 同一数据类型下的两种实现：Demo（免后端）与 Api（连业务服务 8000）。
 * 第一轮修复：所有会话方法必须显式传 accountId，防止跨账号/跨模式越界。
 * 数据源切换时调用 clearSessionCache()，避免模拟响应覆盖真实页面。
 */
interface MoriRepository {
    val usesDemoData: Boolean

    suspend fun getAccount(): ServiceResult<Account>
    suspend fun createSession(displayName: String, timezone: String): ServiceResult<Account>
    suspend fun completeOnboarding(displayName: String, skipped: Boolean, draft: String): ServiceResult<Account>

    suspend fun getChat(accountId: String, mode: String): ServiceResult<List<Message>>
    suspend fun sendTurn(accountId: String, mode: String, text: String?, topic: String?,
                         image: ChatImage? = null, shareSummary: Boolean = false,
                         shareWearable: Boolean = false): ServiceResult<List<Message>>
    suspend fun setWatchPaused(accountId: String, paused: Boolean): ServiceResult<Boolean>
    suspend fun isWatchPaused(accountId: String): Boolean
    suspend fun setWatchTopic(accountId: String, topic: String)
    suspend fun getWatchTopic(accountId: String): String
    suspend fun shareWatchSummary(accountId: String): ServiceResult<String>

    suspend fun getReport(period: String, scope: String, anchor: String): ServiceResult<Report>
    suspend fun getTasks(scope: String? = null): ServiceResult<List<Task>>
    suspend fun createTask(scope: String, horizon: String, title: String, dueDate: String,
                           reminderFrequency: String = "once"): ServiceResult<Task>
    suspend fun confirmTask(id: String, eventId: String, status: String, confirmedOn: String): ServiceResult<Task>
    suspend fun rescheduleTask(id: String, newDueDate: String): ServiceResult<Task>

    suspend fun getTopics(): ServiceResult<List<Topic>>
    suspend fun toggleTopicInterest(id: String): ServiceResult<List<Topic>>
    suspend fun getCompanions(): ServiceResult<List<Companion>>
    suspend fun generateBook(role: String, maxAge: Int): ServiceResult<Companion>
    suspend fun getMilestones(): ServiceResult<List<Milestone>>

    suspend fun getDiaries(kind: String, role: String? = null): ServiceResult<List<DiaryEntry>>
    suspend fun saveDiary(entry: DiaryEntry): ServiceResult<DiaryEntry>

    suspend fun getMemories(accountId: String): ServiceResult<List<MemoryItem>>
    suspend fun addMemory(accountId: String, content: String, source: String): ServiceResult<List<MemoryItem>>
    suspend fun deleteMemory(accountId: String, id: String, kind: String = "diary",
                             label: String = ""): ServiceResult<List<MemoryItem>>
    suspend fun restoreMemory(accountId: String, id: String): ServiceResult<List<MemoryItem>>

    suspend fun getWearableState(accountId: String): ServiceResult<WearableState>
    suspend fun setWearablePermission(accountId: String, state: String): ServiceResult<WearableState>

    /**
     * 真实录音转写：入参是本地录音文件路径，返回待用户确认的文本。
     * 失败必须如实返回 Err（无服务/无权限/识别失败），不得静默改用演示文本。
     */
    suspend fun transcribeVoice(audioPath: String): ServiceResult<String>

    /** 健康探针：GET /health，用于服务状态展示与离线判定 */
    suspend fun ping(): ServiceResult<String>

    /** 切换数据源后清理会话与缓存，禁止用模拟响应覆盖真实页面 */
    suspend fun clearSessionCache()
}
