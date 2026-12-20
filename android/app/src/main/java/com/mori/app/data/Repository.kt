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
    suspend fun writeLifeDiary(accountId: String, mode: String): ServiceResult<List<Message>>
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
    suspend fun listAnimals(): ServiceResult<List<AnimalOption>>
    suspend fun selectAnimals(physicalId: String, psychologicalId: String): ServiceResult<Pair<Companion, Companion>>

    /**
     * 预设 + 自定义混搭选择：任一角色可传 Android 端的预设 id（字符串 "preset:<id>"）
     * 或 CustomAnimal 自定义角色。未实现旧数据源返回明确错误。
     */
    suspend fun selectCompanions(
        physical: String?,
        psychological: String?,
        physicalCustom: CustomAnimal?,
        psychologicalCustom: CustomAnimal?
    ): ServiceResult<Pair<Companion, Companion>> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持自定义角色选择")

    suspend fun generateBook(role: String, maxAge: Int): ServiceResult<Companion>
    suspend fun getMilestones(): ServiceResult<List<Milestone>>

    suspend fun getDiaries(kind: String, role: String? = null): ServiceResult<List<DiaryEntry>>
    suspend fun saveDiary(entry: DiaryEntry): ServiceResult<DiaryEntry>
    suspend fun getJournalMonth(month: String): ServiceResult<JournalMonth>
    suspend fun generateJournal(accountId: String, role: String, anchorId: String): ServiceResult<JournalEntry>
    suspend fun editJournal(entry: JournalEntry): ServiceResult<JournalEntry>
    suspend fun saveJournalCategory(id: String?, name: String, color: String): ServiceResult<JournalCategory>

    /** 手账待办「加入计划」：幂等，同一待办重复调用返回同一任务（created=false）。 */
    suspend fun planFromTodo(entryId: String, todoId: String): ServiceResult<TodoPlan>
    /** 查询待办是否已加入计划，供按钮重启后显示「已加入」状态。 */
    suspend fun getTodoPlanStatus(entryId: String, todoId: String): ServiceResult<TodoPlanStatus>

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
    suspend fun transcribeVoice(audioPath: String): ServiceResult<VoiceTranscript>

    /**
     * R9-04：餐照食材候选分析。先给候选，用户补份量后再次调用得到可解释范围。
     * 默认实现返回标注为示例的候选，兼容未实现该接口的 Demo 数据源。
     */
    suspend fun analyzeMeal(image: ChatImage, text: String?, role: String = "physical"): ServiceResult<MealAnalysis> =
        ServiceResult.Ok(MealAnalysis(
            ingredients = listOf("米饭（示例候选）", "青菜（示例候选）"),
            note = "演示模式：食材为示例候选，请补充份量。", example = true
        ))

    /**
     * R9-04：确认转写修订稿。提交用户编辑后的正文与 transcript_id，
     * 服务端只落库一次并进入原会话对话生成链，返回整段消息（含搭子回复）。
     * 默认实现走普通 chat turn，兼容未实现该接口的 Demo 数据源。
     */
    suspend fun confirmVoiceTranscript(
        accountId: String, mode: String, transcriptId: String?,
        requestId: String, editedText: String
    ): ServiceResult<List<Message>> = sendTurn(accountId, mode, editedText, null)

    /** 健康探针：GET /health，用于服务状态展示与离线判定 */
    suspend fun ping(): ServiceResult<String>

    /** 切换数据源后清理会话与缓存，禁止用模拟响应覆盖真实页面 */
    suspend fun clearSessionCache()

    // ==================== 第 06 轮新增能力 ====================
    // 提供默认实现作为保险丝：任何实现未 override 时返回明确的"未支持"错误，
    // 而不是静默返回空数据让用户误以为成功。

    /** 按公共合同提交首次问答的真实选择；未答项留空。 */
    suspend fun submitOnboardingAnswers(answers: OnboardingAnswers): ServiceResult<Account> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持结构化问答提交")

    /** 穿戴多指标逐条导入（睡眠/心率/血氧/步数等），返回采纳/更新/未变数量。 */
    suspend fun importWearableRecords(records: List<WearableRecord>): ServiceResult<WearableImportResult> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持穿戴记录导入")

    /** 穿戴状态：可用性、授权、来源、同步窗口（GET /v1/wearables/status）。 */
    suspend fun getWearableStatus(): ServiceResult<WearableState> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持穿戴状态查询")

    /** 热点"不感兴趣"反馈（POST /v1/topics/{id}/not-interested）。 */
    suspend fun markTopicNotInterested(id: String): ServiceResult<List<Topic>> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持不感兴趣反馈")

    /** 小家状态（GET /v1/room）。 */
    suspend fun getRoom(accountId: String): ServiceResult<RoomState> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持小家状态")

    /** 小家换装/情绪（PUT /v1/room）。 */
    suspend fun updateRoom(accountId: String, state: RoomState): ServiceResult<RoomState> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持小家换装")

    /** 单一搭子人生书进度（GET /v1/companions/{role}/book）。 */
    suspend fun getBook(role: String): ServiceResult<BookState> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持人生书进度查询")

    /**
     * 第 07 轮：可追踪断点人生书任务流。重复 start 复用当前任务（幂等），
     * progress 读取进度与逐龄摘要，continue 从 next_age 续写。
     */
    suspend fun bookStart(role: String, maxAge: Int, targetChars: Int): ServiceResult<BookJob> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持人生书启动")

    suspend fun bookProgress(role: String): ServiceResult<BookJob> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持人生书进度查询")

    suspend fun bookContinue(role: String, maxChapters: Int): ServiceResult<BookJob> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持人生书续写")

    /** 提醒列表（GET /v1/reminders）。 */
    suspend fun getReminders(): ServiceResult<List<Reminder>> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持提醒查询")

    /** 编辑已有日记（PATCH /v1/diaries/{diary_id}）。 */
    suspend fun updateDiary(entryId: String, title: String?, body: String?): ServiceResult<DiaryEntry> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持日记编辑")

    // ==================== 第 08 轮新增能力 ====================

    /** 保存角色卡（角色名/年龄/关键词）到业务服务 PUT /v1/companions/{role}。 */
    suspend fun updateCompanion(role: String, name: String, age: Int, keywords: List<String>): ServiceResult<Companion> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持保存角色卡")

    /**
     * 小家旁观状态：GET /v1/room/watch，返回两位搭子本轮公开发言气泡与情绪标签。
     * 只取每轮公开发言，不混入私聊原文。
     */
    suspend fun watchRoom(): ServiceResult<WatchRoom> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持小家旁观状态")

    // ==================== 第 12 轮新增能力：运动健康真实接入 ====================

    /** 官方开放能力清单：哪些可申请、哪些需派生/手动补录。 */
    suspend fun getHealthCapabilities(): ServiceResult<List<HealthCapability>> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持健康能力清单")

    /** 当前连接/授权状态。 */
    suspend fun getHealthConnection(): ServiceResult<HealthConnection> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持健康连接查询")

    /** 建立绑定并登记授权范围；不伪造任何读数。 */
    suspend fun connectHealth(
        provider: String, sourceName: String, externalAccount: String?,
        scopes: List<String>, physicalAccess: Boolean, psychologicalAccess: Boolean
    ): ServiceResult<HealthConnection> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持健康连接")

    /** 分别控制两位搭子的数据访问权限。 */
    suspend fun setHealthAccess(
        physicalAccess: Boolean?, psychologicalAccess: Boolean?
    ): ServiceResult<HealthConnection> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持访问权限设置")

    /** 撤销授权：立即拒绝读取。 */
    suspend fun revokeHealth(): ServiceResult<HealthConnection> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持撤销授权")

    /** 解除绑定。 */
    suspend fun unbindHealth(): ServiceResult<HealthConnection> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持解除绑定")

    /** 增量/历史补同步（带溯源记录）。 */
    suspend fun syncHealth(
        records: List<WearableRecord>, mode: String
    ): ServiceResult<HealthSyncResult> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持健康数据同步")

    /** 按搭子范围读取可访问观测；撤销后为空。 */
    suspend fun getHealthObservations(scope: String): ServiceResult<List<HealthObservation>> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持健康观测查询")

    /** 同步/删除运行溯源。 */
    suspend fun getHealthSyncRuns(): ServiceResult<List<HealthSyncRun>> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持同步记录查询")

    /** 删除已同步数据（可按指标/日期）。 */
    suspend fun deleteHealthData(metricKey: String?, day: String?): ServiceResult<Int> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持删除健康数据")

    /** 任务确认线索：健康指标只提醒，不据此断言。 */
    suspend fun getExamPrompt(): ServiceResult<ExamPrompt> =
        ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "当前数据源不支持考试确认线索")
}
