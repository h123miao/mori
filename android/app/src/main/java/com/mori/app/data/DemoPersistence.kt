package com.mori.app.data

/**
 * Demo 进度落盘的抽象。生产实现是 SessionStore（SharedPreferences），
 * 单元测试可用 InMemoryDemoPersistence 模拟「强制结束后重开」。
 */
interface DemoPersistence {
    var pairJson: String?
    var conversationsJson: String?
    var tasksJson: String?
    var journalJson: String?
    var watchPaused: Boolean
    var watchTopic: String
    var wearablePermissionValue: String
    var onboarded: Boolean
    var skipped: Boolean
    var firstChapter: String
}

/** 仅用于单元测试：进程内保存，模拟同一台设备重开 App。 */
class InMemoryDemoPersistence : DemoPersistence {
    override var pairJson: String? = null
    override var conversationsJson: String? = null
    override var tasksJson: String? = null
    override var journalJson: String? = null
    override var watchPaused: Boolean = false
    override var watchTopic: String = "wellbeing"
    override var wearablePermissionValue: String = "not_requested"
    override var onboarded: Boolean = false
    override var skipped: Boolean = false
    override var firstChapter: String = ""
}
