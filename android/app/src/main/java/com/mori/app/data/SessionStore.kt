package com.mori.app.data

import android.content.Context
import android.content.SharedPreferences

/**
 * 本地持久化。按数据源分命名空间，避免两源状态互相污染：
 *
 * | 数据                | Demo 命名空间        | API 命名空间           |
 * |---------------------|----------------------|------------------------|
 * | 用户标识            | demo.user_id         | api.user_id            |
 * | 认证凭据            | 无（本地演示 token） | api.token              |
 * | 问卷/首章           | demo.onboarding*     | api.onboarding*        |
 * | 会话消息 / 任务状态 | demo.conversations / demo.tasks | 服务端持有，重启重新拉取 |
 *
 * 清理边界（第二轮明确）：
 * - 强制结束 / 重启：不清任何数据；Demo 从磁盘恢复，API 重新 GET /v1/account 拉取。
 * - 切换数据源：清两源的内存缓存 + 目标源的认证态（重新建立会话），不动各源自己的进度数据。
 * - 退出认证 / token 失效：只清 API 命名空间 + API 内存缓存，Demo 进度不受影响。
 */
class SessionStore(context: Context) : DemoPersistence {
    override var pairJson: String?
        get() = prefs.getString("demo.pair", null)
        set(value) = prefs.edit().putString("demo.pair", value).apply()

    private val prefs: SharedPreferences = context.getSharedPreferences("mori_session_v2", Context.MODE_PRIVATE)

    // ---- 展示名（两源共用，仅用于问候语） ----
    var displayName: String
        get() = prefs.getString("display_name", "MORI 用户") ?: "MORI 用户"
        set(v) = prefs.edit().putString("display_name", v).apply()

    fun saveWelcomeProfile(source: DataSource, userId: String, answers: OnboardingAnswers) {
        val key = if (source == DataSource.API) "api.welcome" else "demo.welcome"
        prefs.edit().putString("$key.owner", userId)
            .putString("$key.birthday", answers.localBirthday)
            .putString("$key.gender", answers.localGender).apply()
    }

    fun welcomeProfile(source: DataSource, userId: String): String {
        val key = if (source == DataSource.API) "api.welcome" else "demo.welcome"
        if (prefs.getString("$key.owner", null) != userId) return ""
        return listOf("gender", "birthday").mapNotNull { prefs.getString("$key.$it", null) }
            .filter(String::isNotBlank).joinToString("  ·  ")
    }

    // ---- Demo 命名空间 ----
    var demoUserId: String
        get() = prefs.getString("demo.user_id", DEMO_USER_ID) ?: DEMO_USER_ID
        set(v) = prefs.edit().putString("demo.user_id", v).apply()

    var demoOnboardingComplete: Boolean
        get() = prefs.getBoolean("demo.onboarding_complete", false)
        set(v) = prefs.edit().putBoolean("demo.onboarding_complete", v).apply()

    var demoOnboardingSkipped: Boolean
        get() = prefs.getBoolean("demo.onboarding_skipped", false)
        set(v) = prefs.edit().putBoolean("demo.onboarding_skipped", v).apply()

    var demoFirstChapter: String
        get() = prefs.getString("demo.first_chapter", "") ?: ""
        set(v) = prefs.edit().putString("demo.first_chapter", v).apply()

    /** Demo 会话消息（JSON: { "account|mode": [Message...] }） */
    var demoConversations: String?
        get() = prefs.getString("demo.conversations", null)
        set(v) = prefs.edit().putString("demo.conversations", v).apply()

    /** Demo 任务（JSON 数组，含确认状态与改期） */
    var demoTasks: String?
        get() = prefs.getString("demo.tasks", null)
        set(v) = prefs.edit().putString("demo.tasks", v).apply()

    /** Demo 旁观状态（暂停 / 主题），随会话一起恢复 */
    var demoWatchPaused: Boolean
        get() = prefs.getBoolean("demo.watch_paused", false)
        set(v) = prefs.edit().putBoolean("demo.watch_paused", v).apply()

    var demoWatchTopic: String
        get() = prefs.getString("demo.watch_topic", "wellbeing") ?: "wellbeing"
        set(v) = prefs.edit().putString("demo.watch_topic", v).apply()

    // ---- API 命名空间 ----
    var apiUserId: String
        get() = prefs.getString("api.user_id", "") ?: ""
        set(v) = prefs.edit().putString("api.user_id", v).apply()

    var apiToken: String
        get() = prefs.getString("api.token", "") ?: ""
        set(v) = prefs.edit().putString("api.token", v).apply()

    var apiOnboardingComplete: Boolean
        get() = prefs.getBoolean("api.onboarding_complete", false)
        set(v) = prefs.edit().putBoolean("api.onboarding_complete", v).apply()

    var apiDisplayName: String
        get() = prefs.getString("api.display_name", "") ?: ""
        set(v) = prefs.edit().putString("api.display_name", v).apply()

    // ---- 全局设置 ----
    var dataSource: DataSource
        get() = if (prefs.getString("data_source", "demo") == "api") DataSource.API else DataSource.DEMO
        set(v) = prefs.edit().putString("data_source", if (v == DataSource.API) "api" else "demo").apply()

    var apiBaseUrl: String
        get() = prefs.getString("api_base_url", DEFAULT_API_BASE) ?: DEFAULT_API_BASE
        set(v) = prefs.edit().putString("api_base_url", v).apply()

    // ---- 穿戴权限（与数据源无关的本地授权记录） ----
    var wearablePermission: String
        get() = prefs.getString("wearable_permission", "not_requested") ?: "not_requested"
        set(v) = prefs.edit().putString("wearable_permission", v).apply()

    /** 当前数据源下可作为 accountId 的标识；API 未建会话时返回空串（禁止回退 demo 用户） */
    fun activeUserId(source: DataSource): String = when (source) {
        DataSource.DEMO -> demoUserId
        DataSource.API -> apiUserId
    }

    fun isOnboarded(source: DataSource): Boolean = when (source) {
        DataSource.DEMO -> demoOnboardingComplete
        DataSource.API -> apiOnboardingComplete && apiToken.isNotBlank()
    }

    /** 只清 API 认证态（退出登录 / 401 / 切源到 API 前重置） */
    fun clearApiAuth() {
        prefs.edit()
            .remove("api.welcome.owner").remove("api.welcome.birthday").remove("api.welcome.gender")
            .remove("api.token").remove("api.user_id")
            .remove("api.onboarding_complete").remove("api.display_name")
            .apply()
    }

    /** 只清 Demo 进度（用于「重置演示数据」） */
    fun clearDemoProgress() {
        prefs.edit()
            .remove("demo.welcome.owner").remove("demo.welcome.birthday").remove("demo.welcome.gender")
            .remove("demo.onboarding_complete").remove("demo.onboarding_skipped")
            .remove("demo.pair").remove("demo.first_chapter").remove("demo.conversations").remove("demo.tasks").remove("demo.journal")
            .apply()
    }

    /** 兼容第一轮的调用点：切源时清理目标源的认证态 */
    fun clearForSourceSwitch(target: DataSource) {
        if (target == DataSource.API) clearApiAuth()
    }

    // ---- DemoPersistence 实现：把 Demo 进度接到上面这些真实字段 ----
    override var conversationsJson: String?
        get() = demoConversations
        set(v) { demoConversations = v }

    override var tasksJson: String?
        get() = demoTasks
        set(v) { demoTasks = v }

    override var journalJson: String?
        get() = prefs.getString("demo.journal", null)
        set(v) { prefs.edit().putString("demo.journal", v).apply() }

    override var watchPaused: Boolean
        get() = demoWatchPaused
        set(v) { demoWatchPaused = v }

    override var watchTopic: String
        get() = demoWatchTopic
        set(v) { demoWatchTopic = v }

    override var wearablePermissionValue: String
        get() = wearablePermission
        set(v) { wearablePermission = v }

    override var onboarded: Boolean
        get() = demoOnboardingComplete
        set(v) { demoOnboardingComplete = v }

    override var skipped: Boolean
        get() = demoOnboardingSkipped
        set(v) { demoOnboardingSkipped = v }

    override var firstChapter: String
        get() = demoFirstChapter
        set(v) { demoFirstChapter = v }

    companion object {
        const val DEMO_USER_ID = "demo-user-A1B2"
        const val DEFAULT_API_BASE = "http://10.0.2.2:8000"
    }
}
