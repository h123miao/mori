package com.mori.app.data

import androidx.compose.runtime.mutableStateListOf
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.ConcurrentHashMap

/**
 * 免后端 Demo 实现：本地保存会话、任务状态与日记草稿。
 *
 * - P0 隔离：消息按 conversationKey = accountId|mode 分桶，读写只碰当前桶。
 * - 第二轮：传入 store 时把「会话消息 + 任务状态 + 旁观状态」写入磁盘，
 *   强制结束 App 后重开可完整恢复；不传 store 时退化为纯内存（单元测试用）。
 */
class DemoRepository(private val store: DemoPersistence? = null) : MoriRepository {
    override val usesDemoData = true

    private var account = Account(
        SessionStore.DEMO_USER_ID, "MORI 用户",
        onboardingComplete = store?.onboarded ?: false, token = "demo-token"
    )
    private var onboardingSkipped = store?.skipped ?: false
    private var draftText = store?.firstChapter ?: ""

    private val seedTasks = listOf(
        Task("t-walk-01", "physical", "short", "晚饭后散步 20 分钟", "2026-12-10", source = "demo"),
        Task("t-exam-01", "psychological", "short", "复习高数第三章 · 考试倒计时", "2026-12-11",
            reminderFrequency = "exam_countdown", source = "demo"),
        Task("t-study-01", "psychological", "short", "完成高数作业", "2026-12-10", source = "demo"),
        Task("t-walk-long", "physical", "long", "每周散步 3 次", "2026-12-31", source = "demo"),
        Task("t-exam-long", "psychological", "long", "准备高数期末 · 目标 100 分", "2026-12-31", source = "demo")
    )

    private val _tasks = mutableStateListOf<Task>().also { list ->
        list.addAll(restoreTasks() ?: seedTasks)
    }

    // P0: 按会话键分桶。key = "accountId|mode"，物理/心理/群聊/旁观各自独立。
    private val conversations = ConcurrentHashMap<String, MutableList<Message>>().also { map ->
        restoreConversations()?.forEach { (k, v) -> map[k] = v.toMutableList() }
    }
    private val watchPaused = ConcurrentHashMap<String, Boolean>()
    private val watchTopic = ConcurrentHashMap<String, String>()
    // 手账待办加入计划的本地演示映射：key = entryId|todoId；同一待办只创建一次。
    private val todoPlans = ConcurrentHashMap<String, TodoPlan>()

    private val _diaries = mutableStateListOf(
        DiaryEntry("d-ai-1", "psychological", "ai", null, "第一章 · 认识自己",
            "这是小栖基于你的问卷生成的草稿，属于角色虚构内容。", "2026-12-10",
            status = "draft", readonly = true, source = "demo"),
        // 第 06 轮：用户可编辑的心理第一章，body 来自已落盘的问卷草稿，重开可读
        DiaryEntry("d-first-chapter", "psychological", "user", null, "第一章 · 认识自己（我的）",
            draftText.ifBlank { "（尚未填写，点击编辑写下你的第一章）" }, Clock.today(),
            status = "confirmed", readonly = false, source = "self_report"),
        DiaryEntry("d-role-phys", "physical", "role_fiction", "physical", "阿衡的观察日记",
            "阿衡今天发现你走了 24 分钟，它为此很高兴。（角色虚构）", "2026-12-10", readonly = true, source = "demo"),
        DiaryEntry("d-user-1", "psychological", "user", null, "小组合作 · 认识新同学",
            "下午的小组讨论很顺，认识了同组的同学。", "2026-12-10", archiveTag = "people", source = "self_report")
    )

    private val _memories = mutableStateListOf(
        MemoryItem("mem-1", "在读书会认识了一位新朋友", "chat_summary", "2026-12-04", accountKey = account.userId),
        MemoryItem("mem-2", "最近在准备高数考试", "self_report", "2026-12-06", accountKey = account.userId),
        MemoryItem("mem-3", "看到一篇关于正念的科普", "public", "2026-12-08", accountKey = account.userId)
    )

    private var _topics = mutableStateListOf(
        Topic("topic-1", "把注意力放回当下", "一份关于正念的入门介绍", "public", "心理健康科普", null, "2026-12-09"),
        Topic("topic-2", "校园里的秋天", "从落叶看季节节律", "public", "校园生活", null, "2026-12-08"),
        Topic("topic-3", "短篇科幻推荐", "适合睡前十分钟的故事", "public", "阅读清单", null, "2026-12-07")
    )

    private val _companions = mutableStateListOf(
        Companion("physical", "阿衡", 21, listOf("运动", "饮食", "睡眠")),
        Companion("psychological", "小栖", 20, listOf("倾听", "阅读", "学习"))
    )

    private fun demoAnimal(
        id: String, emoji: String, species: String, cn: String, en: String,
        personality: String, region: String, key: String, function: String,
        preferred: String
    ): AnimalOption {
        val effect = when (region) {
            "晴芽原野" -> "完成运动目标，晴芽原野长出新的花朵"
            "松果森林" -> "记录心情，松果森林长出新的蘑菇"
            "泡泡水湾" -> "完成喝水任务，泡泡水湾出现新的荷花"
            else -> "完成睡眠目标，星眠山谷点亮新的星星"
        }
        return AnimalOption(id, emoji, species, cn, en, personality, region, key, function, effect, preferred)
    }

    private val demoAnimals = listOf(
        demoAnimal("01", "🦊", "狐狸", "橘跳", "Jumpy", "永远精力充沛的开心果", "晴芽原野", "sunny", "运动与活力", "physical"),
        demoAnimal("02", "🐰", "垂耳兔", "芽芽", "Yaya", "温柔浪漫的幻想家", "松果森林", "pine", "情绪与治愈", "psychological"),
        demoAnimal("03", "🐈‍⬛", "黑猫", "墨叽", "Moki", "傲娇又爱吐槽", "星眠山谷", "starry", "睡眠与陪伴", "psychological"),
        demoAnimal("04", "🐶", "金毛", "布丁", "Pudding", "热情黏人的小太阳", "晴芽原野", "sunny", "运动与活力", "physical"),
        demoAnimal("05", "🐻", "棕熊", "栗宝", "Kuri", "憨厚可靠的老好人", "松果森林", "pine", "情绪与治愈", "physical"),
        demoAnimal("06", "🐊", "鳄鱼", "牙牙", "Fang", "嘴硬心软的拽哥", "泡泡水湾", "bubble", "娱乐与解压", "physical"),
        demoAnimal("07", "🦉", "猫头鹰", "阿策", "Sage", "冷静理性的军师", "星眠山谷", "starry", "睡眠与陪伴", "psychological"),
        demoAnimal("08", "🐧", "企鹅", "冰啵", "Bobo", "乐天派小迷糊", "泡泡水湾", "bubble", "娱乐与解压", "physical"),
        demoAnimal("09", "🐑", "绵羊", "云朵", "Fluffy", "随时随地都想睡觉", "晴芽原野", "sunny", "运动与活力", "psychological"),
        demoAnimal("10", "🐹", "仓鼠", "囤囤", "Tutu", "满脑子都是吃的", "松果森林", "pine", "情绪与治愈", "physical"),
        demoAnimal("11", "🦝", "浣熊", "偷乐", "Loki", "鬼点子超多的捣蛋鬼", "星眠山谷", "starry", "睡眠与陪伴", "physical"),
        demoAnimal("12", "🐥", "小鸡", "啾米", "Chimi", "对什么都充满好奇", "晴芽原野", "sunny", "运动与活力", "physical"),
        demoAnimal("13", "🐾", "小熊猫", "柚柚", "Yoyo", "古灵精怪的小甜心", "松果森林", "pine", "情绪与治愈", "psychological"),
        demoAnimal("14", "🦦", "水獭", "石崽", "Pebble", "珍惜每一份小幸福", "泡泡水湾", "bubble", "娱乐与解压", "physical"),
        demoAnimal("15", "🐸", "青蛙", "呱吉", "Gaji", "随遇而安的快乐哲学家", "泡泡水湾", "bubble", "娱乐与解压", "psychological"),
        demoAnimal("16", "🐺", "灰狼", "阿凛", "Rin", "外冷内热的守护者", "星眠山谷", "starry", "睡眠与陪伴", "physical")
    )
    private var _wearable = WearableState(
        apiAvailable = false,
        permissionGranted = store?.wearablePermissionValue == "granted",
        permissionState = store?.wearablePermissionValue ?: "not_requested",
        source = if (store?.wearablePermissionValue == "granted") "band" else "demo",
        sourceName = if (store?.wearablePermissionValue == "granted") "示例手环（虚拟数据）" else "示例数据（虚拟步数）",
        lastSyncAt = if (store?.wearablePermissionValue == "granted") Clock.today() else null,
        steps = if (store?.wearablePermissionValue == "granted") "24 分钟步行（示例）" else "暂无记录",
        records = if (store?.wearablePermissionValue == "granted") demoWearableRecords() else emptyList(),
        windowStart = Clock.previousDay(Clock.today()),
        windowEnd = Clock.today()
    )

    /** 示例穿戴记录：每条带日期/来源/单位。压力/情绪/元气仅列有来源者。 */
    private fun demoWearableRecords(): List<WearableRecord> = listOf(
        WearableRecord(Clock.today(), "steps", "6248", "步", "demo", "示例手环（虚拟数据）"),
        WearableRecord(Clock.today(), "sleep", "7 小时 12 分", "", "demo", "示例手环（虚拟数据）"),
        WearableRecord(Clock.today(), "heart_rate", "68", "次/分", "demo", "示例手环（虚拟数据）"),
        WearableRecord(Clock.today(), "blood_oxygen", "98", "%", "demo", "示例手环（虚拟数据）"),
        WearableRecord(Clock.today(), "stress", "42", "", "demo", "示例手环（虚拟数据）"),
        WearableRecord(Clock.today(), "vitality", "68", "", "demo", "示例手环（虚拟数据）")
    )

    private fun key(accountId: String, mode: String) = "$accountId|$mode"

    // ---------------- 持久化 ----------------

    private fun restoreTasks(): List<Task>? {
        val raw = store?.tasksJson ?: return null
        return try {
            val arr = JSONArray(raw)
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                Task(
                    o.optString("id"), o.optString("scope"), o.optString("horizon"),
                    o.optString("title"), o.optString("dueDate"), o.optString("status", "pending"),
                    o.optString("confirmedOn").takeIf { it.isNotBlank() },
                    o.optString("parentId").takeIf { it.isNotBlank() },
                    o.optString("eventId").takeIf { it.isNotBlank() },
                    o.optString("reminderFrequency", "once"), o.optString("source", "demo")
                )
            }
        } catch (_: Exception) { null }
    }

    private fun restoreConversations(): Map<String, List<Message>>? {
        val raw = store?.conversationsJson ?: return null
        return try {
            val root = JSONObject(raw)
            val result = mutableMapOf<String, List<Message>>()
            root.keys().forEach { k ->
                val arr = root.optJSONArray(k) ?: JSONArray()
                result[k] = (0 until arr.length()).map { i ->
                    val o = arr.getJSONObject(i)
                    Message(
                        o.optString("id"), o.optString("speaker"), o.optString("text"),
                        o.optString("createdAt"), o.optString("mood", "neutral"),
                        o.optString("topicId").takeIf { it.isNotBlank() }, k, o.optBoolean("deleted")
                    )
                }
            }
            result
        } catch (_: Exception) { null }
    }

    private fun persistTasks() {
        val s = store ?: return
        val arr = JSONArray()
        _tasks.forEach { t ->
            arr.put(JSONObject()
                .put("id", t.id).put("scope", t.scope).put("horizon", t.horizon)
                .put("title", t.title).put("dueDate", t.dueDate).put("status", t.status)
                .put("confirmedOn", t.confirmedOn ?: "").put("parentId", t.parentId ?: "")
                .put("eventId", t.eventId ?: "").put("reminderFrequency", t.reminderFrequency)
                .put("source", t.source))
        }
        s.tasksJson = arr.toString()
    }

    private fun persistConversations() {
        val s = store ?: return
        val root = JSONObject()
        conversations.forEach { (k, list) ->
            val arr = JSONArray()
            // 只保留最近 200 条，避免 prefs 无限膨胀
            list.takeLast(200).forEach { m ->
                arr.put(JSONObject()
                    .put("id", m.id).put("speaker", m.speaker).put("text", m.text)
                    .put("createdAt", m.createdAt).put("mood", m.mood)
                    .put("topicId", m.topicId ?: "").put("deleted", m.deleted))
            }
            root.put(k, arr)
        }
        s.conversationsJson = root.toString()
    }

    // ---------------- 账号与问卷 ----------------

    override suspend fun getAccount(): ServiceResult.Ok<Account> = ServiceResult.Ok(account)

    override suspend fun createSession(displayName: String, timezone: String): ServiceResult.Ok<Account> {
        account = account.copy(displayName = displayName, timezone = timezone, token = "demo-token")
        return ServiceResult.Ok(account)
    }

    override suspend fun completeOnboarding(displayName: String, skipped: Boolean, draft: String): ServiceResult.Ok<Account> {
        onboardingSkipped = skipped
        draftText = draft
        val index = _diaries.indexOfFirst { it.id == "d-first-chapter" }
        if (index >= 0 && draft.isNotBlank()) _diaries[index] = _diaries[index].copy(body = draft)
        account = account.copy(displayName = displayName, onboardingComplete = true)
        store?.apply {
            onboarded = true
            this.skipped = skipped
            firstChapter = draft
        }
        return ServiceResult.Ok(account)
    }

    // ---------------- 会话（P0 隔离） ----------------

    override suspend fun getChat(accountId: String, mode: String): ServiceResult.Ok<List<Message>> {
        val k = key(accountId, mode)
        val bucket = conversations.getOrPut(k) { mutableListOf() }
        return ServiceResult.Ok(bucket.filter { !it.deleted }.toList())
    }

    override suspend fun sendTurn(accountId: String, mode: String, text: String?, topic: String?,
                                  image: ChatImage?, shareSummary: Boolean, shareWearable: Boolean): ServiceResult.Ok<List<Message>> {
        val k = key(accountId, mode)
        // 只取当前会话桶，绝不读取全局池
        val bucket = conversations.getOrPut(k) { mutableListOf() }
        val userText = text ?: when (topic) {
            "wellbeing" -> "换到身心健康话题"
            "news" -> "换到今日新闻话题"
            "fiction" -> "换到小说话题"
            else -> "你好"
        }
        val seq = bucket.size + 1
        val now = Clock.nowTime()
        if (mode != "watch") bucket.add(Message("m-$k-$seq", "user", userText, now, conversationKey = k))
        when (mode) {
            "physical" -> bucket.add(Message("m-$k-$seq-r", "physical",
                "记下来啦。你今天走了 24 分钟，晚饭后要不要散步 20 分钟？", now, "happy", conversationKey = k))
            "psychological" -> bucket.add(Message("m-$k-$seq-r", "psychological",
                "听起来下午有点紧张，晚上放松了一些。想聊聊吗？", now, conversationKey = k))
            "group" -> {
                bucket.add(Message("m-$k-$seq-a", "physical", "我建议先散步，身体动起来心情也会好。", now, "happy", conversationKey = k))
                bucket.add(Message("m-$k-$seq-b", "psychological", "同意～完成后我们一起记到日记里。", now, "happy", conversationKey = k))
            }
            "watch" -> {
                bucket.add(Message("m-$k-$seq-a", "physical", "今天压力指数 42，不算高。", now, conversationKey = k))
                bucket.add(Message("m-$k-$seq-b", "psychological", "元气值 68，晚上适合读会儿书。", now, conversationKey = k))
            }
        }
        persistConversations()
        // 只返回本桶消息——这是修复 P0 的关键一行
        val anchor = if (mode in listOf("physical", "psychological") && isDiaryFarewell(userText)) "m-$k-$seq" else null
        return ServiceResult.Ok(bucket.filter { !it.deleted }.toList(), journalAnchorId = anchor)
    }

    override suspend fun writeLifeDiary(accountId: String, mode: String): ServiceResult.Ok<List<Message>> {
        val k = key(accountId, mode)
        if (mode !in listOf("physical", "psychological")) {
            return ServiceResult.Ok(conversations.getOrPut(k) { mutableListOf() }.toList())
        }
        val bucket = conversations.getOrPut(k) { mutableListOf() }
        val companion = _companions.first { it.role == mode }
        val topic = "life-diary-$mode-${companion.animalId}-${Clock.today()}"
        if (bucket.any{it.topicId==topic}) return ServiceResult.Ok(bucket.filterNot{it.deleted}, "今天的成长日记已写好")
        val dayIndex = daysSince(companion.bornOn)
        val lifeDay = dayIndex + 1
        val now = Clock.nowTime()
        val displayName = companion.animalEn?.let { "${companion.name}（$it）" } ?: companion.name
        val species = companion.animalSpecies ?: if (mode == "physical") "狐狸" else "猫头鹰"
        val region = companion.islandRegion ?: "晴芽原野"
        val themes = when (region) {
            "松果森林" -> listOf("带着一页旧笔记走进林间", "把没说出口的话写成蘑菇信", "被误以为不合群")
            "泡泡水湾" -> listOf("沿着荷叶渡口数水泡", "把午后的烦躁放进泡泡里", "被笑话总在找吃的")
            "星眠山谷" -> listOf("在月亮坡点亮第一盏灯", "把今天的担心折进星纸", "被以为只会睡觉")
            else -> listOf("搭上清晨的第一班风车班车", "在花田小径认错路", "被误会成只会逞强的家伙")
        }
        val theme = themes[dayIndex % themes.size]
        bucket.add(Message(
            id = "life-$k-$lifeDay-${System.currentTimeMillis()}",
            speaker = mode,
            text = "【第 $lifeDay 天日记 · 森屿岛 $region · $displayName · 角色虚构】"
                + "今天${companion.name}以${species}的身份在${region}"
                + "记下一件小事：${theme}。傍晚想起从家乡出发时的心情，"
                + "四区保持原样，也没有谁被责怪；决定明天继续从小处往前走。",
            createdAt = now,
            topicId = topic,
            conversationKey = k
        ))
        // 对话框档案卡上的「第 N 天」跟随当天日记前进
        val ci = _companions.indexOfFirst { it.role == mode }
        if (ci >= 0) _companions[ci] = _companions[ci].copy(lifeDay = lifeDay)
        persistConversations()
        return ServiceResult.Ok(bucket.filter { !it.deleted }.toList(), "演示森屿岛日记已写入对话框")
    }

    override suspend fun setWatchPaused(accountId: String, paused: Boolean): ServiceResult<Boolean> {
        watchPaused[key(accountId, "watch")] = paused
        store?.watchPaused = paused
        return ServiceResult.Ok(paused)
    }

    override suspend fun isWatchPaused(accountId: String): Boolean =
        watchPaused[key(accountId, "watch")] ?: store?.watchPaused ?: false

    override suspend fun setWatchTopic(accountId: String, topic: String) {
        watchTopic[key(accountId, "watch")] = topic
        store?.watchTopic = topic
    }

    override suspend fun getWatchTopic(accountId: String): String =
        watchTopic[key(accountId, "watch")] ?: store?.watchTopic ?: "wellbeing"

    override suspend fun shareWatchSummary(accountId: String): ServiceResult.Ok<String> =
        ServiceResult.Ok("旁观摘要（演示）：两位搭子讨论了步行与读书，未包含任何私聊原文。")

    // ---------------- 报告 ----------------

    override suspend fun getReport(period: String, scope: String, anchor: String): ServiceResult.Ok<Report> {
        val dayTasks = _tasks.filter { it.scope == scope && it.horizon == "short" }
        // 昨日回顾：只取「确认日期 == anchor 的前一天」的任务，同一 id 去重。
        // 这保证 12-10 当天完成的任务不会出现在 12-10 的昨日区，而 12-11 只出现一次。
        val priorDay = Clock.previousDay(anchor)
        val confirmedPrior = _tasks.filter { it.scope == scope && it.confirmedOn == priorDay }
        val seeded = listOf(
            Task("prev-walk", "physical", "short", "散步 15 分钟", "2026-12-09", "completed", "2026-12-09", source = "demo"),
            Task("prev-note", "psychological", "short", "整理课堂笔记", "2026-12-09", "completed", "2026-12-09", source = "demo")
        ).filter { it.scope == scope && it.dueDate == priorDay }
        val previous = (seeded + confirmedPrior).distinctBy { it.id }
        val startEnd = Clock.periodRange(period, anchor)

        return ServiceResult.Ok(when {
            period == "daily" && scope == "physical" -> Report(period, scope, startEnd.first, startEnd.second,
                listOf(
                    ReportSection("metrics", "基础生理状况", listOf(
                        ReportRow("睡眠时长", "7 小时 12 分", source = "wearable"),
                        ReportRow("运动记录", "步行 24 分", source = "wearable"),
                        ReportRow("静息心率", "68 次/分", source = "wearable"),
                        ReportRow("血氧", "暂无记录", source = "wearable")
                    )),
                    ReportSection("analysis", "健康分析", listOf(
                        ReportRow("今天有步行记录，你也提到久坐。", null, source = "wearable + chat_summary")
                    ))
                ), dayTasks, previous)

            period == "daily" && scope == "psychological" -> Report(period, scope, startEnd.first, startEnd.second,
                listOf(
                    ReportSection("wearable_mood", "手表状态", listOf(
                        ReportRow("情绪健康", "暂无记录", source = "wearable"),
                        ReportRow("压力指数", "42", source = "wearable"),
                        ReportRow("元气值", "68", source = "wearable")
                    )),
                    ReportSection("day_log", "今天发生的事", listOf(
                        ReportRow("完成小组讨论", null, source = "self_report"),
                        ReportRow("认识了同组的同学", null, source = "chat_summary")
                    ))
                ), dayTasks, previous)

            period == "monthly" && scope == "physical" -> Report(period, scope, startEnd.first, startEnd.second,
                listOf(
                    ReportSection("sleep", "睡眠质量", listOf(
                        ReportRow("平均时长", "7 小时 08 分", source = "wearable"),
                        ReportRow("睡眠规律", "有记录 26 天", source = "wearable")
                    )),
                    ReportSection("heart_oxygen", "心率与血氧", listOf(
                        ReportRow("静息心率", "68 次/分", source = "wearable"),
                        ReportRow("血氧", "暂无记录", source = "wearable")
                    )),
                    ReportSection("activity", "运动汇总", listOf(ReportRow("散步", "12 次", source = "wearable"))),
                    ReportSection("analysis", "本月长期规划", listOf(
                        ReportRow("每周散步 3 次", "按计划完成 3 周", source = "demo"))
                    )
                ), dayTasks, previous)

            period == "monthly" && scope == "psychological" -> Report(period, scope, startEnd.first, startEnd.second,
                listOf(
                    ReportSection("wearable_mood", "本月状态", listOf(
                        ReportRow("情绪自述", "整体平稳，偶有焦虑", source = "self_report"),
                        ReportRow("手表压力指数", "32（示例数据）", source = "demo"),
                        ReportRow("手表元气值", "76（示例数据）", source = "demo")
                    )),
                    ReportSection("diary_summary", "本月日记回顾", listOf(
                        ReportRow("小组合作 · 认识新同学", null, source = "self_report"))
                    )
                ), dayTasks, previous)

            period == "yearly" && scope == "physical" -> Report(period, scope, startEnd.first, startEnd.second,
                listOf(
                    ReportSection("metrics", "年度生理总览", listOf(
                        ReportRow("平均睡眠时长", "7 小时 09 分", source = "wearable"),
                        ReportRow("运动记录", "96 次", source = "wearable"),
                        ReportRow("静息心率", "暂无记录", source = "wearable"),
                        ReportRow("血氧", "覆盖不足", source = "wearable")
                    )),
                    ReportSection("trends", "睡眠时长趋势", listOf(
                        ReportRow("1月", "6.9"), ReportRow("2月", "7.1"), ReportRow("3月", "7.3"),
                        ReportRow("4月", "6.8"), ReportRow("5月", "7.0"), ReportRow("6月", "7.4"),
                        ReportRow("7月", "7.2"), ReportRow("8月", "7.5"), ReportRow("9月", "7.1"),
                        ReportRow("10月", "7.3"), ReportRow("11月", "7.6"), ReportRow("12月", "7.7")
                    )),
                    ReportSection("analysis", "年度目标回顾", listOf(
                        ReportRow("每周散步 3 次", "阶段完成", source = "demo"),
                        ReportRow("建立规律作息", "继续中", source = "demo"))
                    )
                ), dayTasks, previous)

            else -> Report(period, scope, startEnd.first, startEnd.second,
                listOf(
                    ReportSection("wearable_mood", "年度情绪总览", listOf(
                        ReportRow("情绪记录", "有记录 108 天", source = "wearable"),
                        ReportRow("手表压力指数", "暂无记录", source = "wearable"),
                        ReportRow("手表元气值", "暂无记录", source = "wearable")
                    )),
                    ReportSection("trends", "月度情绪记录", listOf(
                        ReportRow("1月", "12"), ReportRow("2月", "8"), ReportRow("3月", "14"),
                        ReportRow("4月", "10"), ReportRow("5月", "9"), ReportRow("6月", "8"),
                        ReportRow("7月", "7"), ReportRow("8月", "15"), ReportRow("9月", "10"),
                        ReportRow("10月", "9"), ReportRow("11月", "16"), ReportRow("12月", "15")
                    )),
                    ReportSection("milestones", "年度任务回顾", listOf(
                        ReportRow("考研初试", "已完成", source = "self_report"))
                    )
                ), dayTasks, previous, source = "demo")
        })
    }

    // ---------------- 任务 ----------------

    override suspend fun getTasks(scope: String?): ServiceResult.Ok<List<Task>> =
        ServiceResult.Ok(if (scope == null) _tasks.toList() else _tasks.filter { it.scope == scope })

    override suspend fun createTask(scope: String, horizon: String, title: String, dueDate: String, reminderFrequency: String): ServiceResult.Ok<Task> {
        val task = Task("t-${System.currentTimeMillis()}", scope, horizon, title, dueDate,
            reminderFrequency = reminderFrequency, source = "demo")
        _tasks.add(task)
        persistTasks()
        return ServiceResult.Ok(task)
    }

    override suspend fun confirmTask(id: String, eventId: String, status: String, confirmedOn: String): ServiceResult.Ok<Task> {
        val idx = _tasks.indexOfFirst { it.id == id }
        if (idx >= 0) {
            val cur = _tasks[idx]
            // 幂等：同一 eventId 已确认则不重复记账
            if (cur.eventId == eventId && cur.confirmedOn == confirmedOn) return ServiceResult.Ok(cur)
            _tasks[idx] = cur.copy(status = status, confirmedOn = confirmedOn, eventId = eventId)
            persistTasks()
            return ServiceResult.Ok(_tasks[idx])
        }
        val fallback = Task(id, "physical", "short", "任务", dueDate = confirmedOn,
            status = status, confirmedOn = confirmedOn, eventId = eventId, source = "demo")
        _tasks.add(fallback)
        persistTasks()
        return ServiceResult.Ok(fallback)
    }

    override suspend fun rescheduleTask(id: String, newDueDate: String): ServiceResult.Ok<Task> {
        val idx = _tasks.indexOfFirst { it.id == id }
        if (idx >= 0) {
            _tasks[idx] = _tasks[idx].copy(dueDate = newDueDate)
            persistTasks()
            return ServiceResult.Ok(_tasks[idx])
        }
        val fallback = Task(id, "physical", "short", "任务", newDueDate, source = "demo")
        _tasks.add(fallback)
        persistTasks()
        return ServiceResult.Ok(fallback)
    }

    // ---------------- 热点 / 搭子 / 日记 ----------------

    override suspend fun getTopics(): ServiceResult.Ok<List<Topic>> = ServiceResult.Ok(_topics.toList())

    override suspend fun toggleTopicInterest(id: String): ServiceResult.Ok<List<Topic>> {
        val i = _topics.indexOfFirst { it.id == id }
        if (i >= 0) _topics[i] = _topics[i].copy(interested = !_topics[i].interested)
        return ServiceResult.Ok(_topics.toList())
    }

    private fun daysSince(day:String?) = runCatching {
        java.time.temporal.ChronoUnit.DAYS.between(java.time.LocalDate.parse(day ?: Clock.today()),java.time.LocalDate.parse(Clock.today())).toInt().coerceAtLeast(0)
    }.getOrDefault(0)

    override suspend fun getCompanions(): ServiceResult.Ok<List<Companion>> =
        ServiceResult.Ok(_companions.map { it.copy(lifeDay=1+daysSince(it.bornOn)) })

    override suspend fun listAnimals(): ServiceResult.Ok<List<AnimalOption>> = ServiceResult.Ok(demoAnimals)

    override suspend fun selectAnimals(physicalId: String, psychologicalId: String) =
        selectCompanions(physicalId, psychologicalId, null, null)

    init {
        store?.pairJson?.let { raw ->
            runCatching {
                val data = JSONObject(raw)
                fun custom(k: String): CustomAnimal? = data.optJSONObject(k)?.let { a ->
                    fun field(key: String) = a.optString(key).ifBlank { null }
                    CustomAnimal(a.getString("species"), a.getString("name"), field("name_en"),
                        field("personality"), field("identity"), field("traits"), field("props"),
                        field("appearance"), field("emoji"), field("color"), field("region"))
                }
                setPair(data.optString("p"), data.optString("s"), custom("pc"), custom("sc"),data)
            }
        }
    }

    override suspend fun selectCompanions(physical: String?, psychological: String?,
        physicalCustom: CustomAnimal?, psychologicalCustom: CustomAnimal?) =
        setPair(physical, psychological, physicalCustom, psychologicalCustom)

    private fun setPair(
        physical: String?, psychological: String?,
        physicalCustom: CustomAnimal?, psychologicalCustom: CustomAnimal?, restored: JSONObject?=null
    ): ServiceResult<Pair<Companion, Companion>> {
        val before=_companions.toList()
        val keys = listOf(physicalCustom?.let { it.species + it.name } ?: physical, psychologicalCustom?.let { it.species + it.name } ?: psychological)
        if (keys.distinct().size != 2 || physicalCustom == null && demoAnimals.none { it.id == physical }
            || psychologicalCustom == null && demoAnimals.none { it.id == psychological })
            return ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "请选择两位不同的搭子")
        fun apply(index: Int, presetId: String?, custom: CustomAnimal?): Boolean {
            if (custom != null) {
                val region = custom.region ?: "晴芽原野"
                val key = when (region) {
                    "松果森林" -> "pine"; "泡泡水湾" -> "bubble"; "星眠山谷" -> "starry"; else -> "sunny"
                }
                val function = when (region) {
                    "松果森林" -> "情绪与治愈"; "泡泡水湾" -> "娱乐与解压"; "星眠山谷" -> "睡眠与陪伴"; else -> "运动与活力"
                }
                _companions[index] = _companions[index].copy(
                    name = custom.name, age = 1, animalId = "C-${custom.species}-${custom.name}",
                    animalEmoji = custom.emoji ?: "✦", animalEn = custom.nameEn ?: "",
                    animalSpecies = custom.species, animalPersonality = custom.personality ?: "正在认识自己的新伙伴",
                    animalIdentity = custom.identity, animalTraits = custom.traits,
                    animalProps = custom.props, animalAppearance = custom.appearance,
                    islandRegion = region, islandRegionKey = key, islandRegionFunction = function,
                    animalCustom = true, lifeDay = 1
                )
                return true
            }
            val preset = demoAnimals.firstOrNull { it.id == presetId } ?: return false
            _companions[index] = _companions[index].copy(
                name = preset.nameCn, age = 1, animalId = preset.id, animalEmoji = preset.emoji,
                animalEn = preset.nameEn, animalSpecies = preset.species, animalPersonality = preset.personality,
                islandRegion = preset.region, islandRegionKey = preset.regionKey,
                islandRegionFunction = preset.regionFunction, animalCustom = false, lifeDay = 1
            )
            return true
        }
        if (!apply(0, physical, physicalCustom)) return ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "生活搭子不存在")
        if (!apply(1, psychological, psychologicalCustom)) return ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "心理搭子不存在")
        _companions.indices.forEach { i ->
            val next=_companions[i]
            val old=before[i].takeIf {it.animalId==next.animalId}
            val born=restored?.optString("born$i")?.takeIf{it.isNotBlank()} ?: old?.bornOn ?: Clock.today()
            _companions[i]=next.copy(bornOn=born,lifeDay=1+daysSince(born),age=old?.age ?: 1,
                animalIdentity=if(next.animalCustom)next.animalIdentity else null,
                animalTraits=if(next.animalCustom)next.animalTraits else null,
                animalProps=if(next.animalCustom)next.animalProps else null,
                animalAppearance=if(next.animalCustom)next.animalAppearance else null)
        }
        store?.pairJson = JSONObject().put("p", physical).put("s", psychological)
            .put("born0",_companions[0].bornOn).put("born1",_companions[1].bornOn)
            .put("pc",physicalCustom?.toJson()).put("sc",psychologicalCustom?.toJson()).toString()
        return ServiceResult.Ok(_companions[0] to _companions[1], "两只搭子已确认，今天开始成长")
    }

    /** 第 08 轮：保存角色卡（离线替身），年龄用于人生书生成。 */
    override suspend fun updateCompanion(role: String, name: String, age: Int, keywords: List<String>): ServiceResult.Ok<Companion> {
        val i = _companions.indexOfFirst { it.role == role }
        if (i >= 0) _companions[i] = _companions[i].copy(name = name, age = age, keywords = keywords)
        return ServiceResult.Ok(_companions.first { it.role == role })
    }

    /** 第 08 轮：小家旁观状态（离线替身），从本轮公开发言气泡取两条 + 情绪标签。 */
    private var demoWatchRoom = WatchRoom()
    override suspend fun watchRoom(): ServiceResult.Ok<WatchRoom> = ServiceResult.Ok(demoWatchRoom)
    fun seedWatchRoomForTest(room: WatchRoom) { demoWatchRoom = room }

    override suspend fun generateBook(role: String, maxAge: Int): ServiceResult.Ok<Companion> {
        val i = _companions.indexOfFirst { it.role == role }
        if (i >= 0) {
            val chapters = listOf(
                BookChapter(12, "初见", "一段关于好奇心的旅程开始。"),
                BookChapter(20, "同行", "在人群中找到自己的位置。")
            )
            _companions[i] = _companions[i].copy(
                bookStatus = "ready", bookChapters = chapters,
                bookMaxAge = maxAge, bookProgress = 100, bookUpdatedAt = Clock.today()
            )
            return ServiceResult.Ok(_companions[i])
        }
        return ServiceResult.Ok(Companion(role, "搭子", 20, emptyList(), bookStatus = "empty"))
    }

    override suspend fun getMilestones(): ServiceResult.Ok<List<Milestone>> = ServiceResult.Ok(listOf(
        Milestone("calendar", "人生大事", "完成考研初试", "milestone"),
        Milestone("people", "这一年认识的人", "在读书会认识了新朋友", "people"),
        Milestone("book", "读过的书", "《小王子》", "book"),
        Milestone("camera", "培养的新爱好", "开始练习摄影", "hobby")
    ))

    private val demoJournal by lazy { DemoJournal(store) }

    override suspend fun getJournalMonth(month: String) = ServiceResult.Ok(demoJournal.month(month))

    override suspend fun generateJournal(accountId: String, role: String, anchorId: String): ServiceResult<JournalEntry> {
        val messages = getChat(accountId, role).getOrNull().orEmpty()
        return demoJournal.generate(role, anchorId, messages)
    }

    override suspend fun editJournal(entry: JournalEntry) = demoJournal.edit(entry)

    override suspend fun planFromTodo(entryId: String, todoId: String): ServiceResult.Ok<TodoPlan> {
        val key = "$entryId|$todoId"
        val existing = todoPlans[key]
        if (existing != null) return ServiceResult.Ok(existing.copy(created = false))
        val todoTitle = demoJournal.entries().flatMap { it.todos }.firstOrNull { it.id == todoId }?.title ?: "计划任务"
        val entry = demoJournal.entries().firstOrNull { it.id == entryId }
        val task = Task(
            id = "demo-plan-$todoId", scope = entry?.role ?: "psychological", horizon = "short",
            title = todoTitle, dueDate = entry?.day ?: Clock.today(), source = "demo"
        )
        val plan = TodoPlan(task, true)
        todoPlans[key] = plan
        _tasks.add(task)
        return ServiceResult.Ok(plan)
    }

    override suspend fun getTodoPlanStatus(entryId: String, todoId: String): ServiceResult.Ok<TodoPlanStatus> {
        val plan = todoPlans["$entryId|$todoId"]
        return ServiceResult.Ok(TodoPlanStatus(entryId, todoId, plan != null, plan?.task))
    }

    override suspend fun saveJournalCategory(id: String?, name: String, color: String) =
        demoJournal.category(id, name, color)

    override suspend fun getDiaries(kind: String, role: String?): ServiceResult.Ok<List<DiaryEntry>> {
        val base = _diaries.filter { it.kind == kind }
        return ServiceResult.Ok(if (role == null) base else base.filter { it.role == role || it.kind == "ai" })
    }

    override suspend fun saveDiary(entry: DiaryEntry): ServiceResult.Ok<DiaryEntry> {
        val idx = _diaries.indexOfFirst { it.id == entry.id }
        if (idx >= 0) _diaries[idx] = entry else _diaries.add(entry)
        return ServiceResult.Ok(entry)
    }

    // ---------------- 记忆 / 穿戴 ----------------

    override suspend fun getMemories(accountId: String): ServiceResult.Ok<List<MemoryItem>> =
        ServiceResult.Ok(_memories.filter { it.accountKey == accountId }.toList())

    override suspend fun addMemory(accountId: String, content: String, source: String): ServiceResult.Ok<List<MemoryItem>> {
        _memories.add(MemoryItem("mem-${System.currentTimeMillis()}", content, source, Clock.today(), accountKey = accountId))
        return getMemories(accountId)
    }

    override suspend fun deleteMemory(accountId: String, id: String, kind: String, label: String): ServiceResult.Ok<List<MemoryItem>> {
        val idx = _memories.indexOfFirst { it.id == id && it.accountKey == accountId }
        if (idx >= 0) _memories[idx] = _memories[idx].copy(deletedAt = Clock.today())
        return getMemories(accountId)
    }

    override suspend fun restoreMemory(accountId: String, id: String): ServiceResult.Ok<List<MemoryItem>> {
        val idx = _memories.indexOfFirst { it.id == id && it.accountKey == accountId }
        if (idx >= 0) _memories[idx] = _memories[idx].copy(deletedAt = null)
        return getMemories(accountId)
    }

    override suspend fun getWearableState(accountId: String): ServiceResult.Ok<WearableState> = ServiceResult.Ok(_wearable)

    override suspend fun setWearablePermission(accountId: String, state: String): ServiceResult.Ok<WearableState> {
        val granted = state == "granted"
        _wearable = _wearable.copy(
            permissionState = state, permissionGranted = granted,
            source = if (granted) "band" else "demo",
            sourceName = if (granted) "示例手环（虚拟数据）" else "示例数据（未授权）",
            lastSyncAt = if (granted) Clock.today() else null,
            steps = if (granted) "24 分钟步行（示例）" else "暂无记录",
            records = if (granted) demoWearableRecords() else emptyList()
        )
        store?.wearablePermissionValue = state
        return ServiceResult.Ok(_wearable)
    }

    // ---------------- 语音 / 探针 ----------------

    override suspend fun transcribeVoice(audioPath: String): ServiceResult<VoiceTranscript> =
        ServiceResult.Ok(VoiceTranscript(
            text = "我想聊聊今天的事（演示转写，未接识别服务）",
            id = "demo-transcript", modeUsed = "mock", note = "演示草稿，可编辑"
        ))

    override suspend fun ping(): ServiceResult<String> = ServiceResult.Ok("demo")

    override suspend fun clearSessionCache() {
        conversations.clear()
        watchPaused.clear()
        watchTopic.clear()
        if (store != null) store.conversationsJson = null
    }

    // ==================== 第 06 轮新增能力（Demo 独立可验收） ====================

    private var submittedAnswers: OnboardingAnswers = OnboardingAnswers()
    private var importedRecords: MutableList<WearableRecord> = mutableListOf()
    private var demoRoom = RoomState(source = "demo", exampleAssets = true,
        physicalBubble = "我们散步回来啦，今天步数不错。", psychologicalBubble = "我也看到啦，记进日记吧。")
    private var demoReminders = listOf(
        Reminder("r-exam-1", "t-exam-01", "高数考试倒计时", Clock.today() + "T09:00:00",
            frequency = "exam_countdown", status = "pending", note = "考试当天提醒，本人确认后关闭")
    )

    override suspend fun submitOnboardingAnswers(answers: OnboardingAnswers): ServiceResult.Ok<Account> {
        submittedAnswers = answers
        // 未答项留空：草稿由真实选择生成（复用界面草稿，不填默认值）
        return ServiceResult.Ok(account.copy(onboardingComplete = true))
    }
    fun submittedAnswersForTest(): OnboardingAnswers = submittedAnswers

    override suspend fun importWearableRecords(records: List<WearableRecord>): ServiceResult.Ok<WearableImportResult> {
        var accepted = 0; var updated = 0; var unchanged = 0
        records.forEach { rec ->
            val existing = importedRecords.indexOfFirst { it.metricKey == rec.metricKey && it.day == rec.day }
            if (existing >= 0) {
                if (importedRecords[existing].value == rec.value) unchanged++ else {
                    importedRecords[existing] = rec; updated++
                }
            } else { importedRecords.add(rec); accepted++ }
        }
        _wearable = _wearable.copy(records = (demoWearableRecords() + importedRecords).distinctBy { it.metricKey + it.day },
            lastSyncAt = Clock.today())
        return ServiceResult.Ok(WearableImportResult(accepted, updated, unchanged))
    }

    override suspend fun getWearableStatus(): ServiceResult.Ok<WearableState> = ServiceResult.Ok(_wearable)

    override suspend fun markTopicNotInterested(id: String): ServiceResult.Ok<List<Topic>> {
        val i = _topics.indexOfFirst { it.id == id }
        if (i >= 0) _topics[i] = _topics[i].copy(interested = false)
        return ServiceResult.Ok(_topics.filter { !it.interested }.toList())
    }

    override suspend fun getRoom(accountId: String): ServiceResult.Ok<RoomState> = ServiceResult.Ok(demoRoom)

    override suspend fun updateRoom(accountId: String, state: RoomState): ServiceResult.Ok<RoomState> {
        demoRoom = state.copy(source = "demo", exampleAssets = true)
        return ServiceResult.Ok(demoRoom)
    }

    override suspend fun getBook(role: String): ServiceResult<BookState> {
        val c = _companions.firstOrNull { it.role == role }
            ?: return ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "未找到搭子 $role")
        return ServiceResult.Ok(BookState(role, c.bookStatus, c.bookProgress, c.bookChapters,
            c.bookMaxAge, c.bookUpdatedAt,
            if (c.bookStatus == "failed") "示例：本轮生成失败，可重试" else null))
    }

    // ---- 第 07 轮：可追踪断点人生书（离线替身，逐龄摘要、不含正文） ----
    private val demoBookJobs = mutableMapOf<String, BookJob>()

    private fun demoAgeSummaries(role: String, name: String, maxAge: Int): List<BookChapter> =
        (1..maxAge).map { age ->
            BookChapter(age, "${age}岁：和$name 一起记住的一天",
                "【示例】$name 在 ${age} 岁的一段虚构经历摘要，非真实个人信息。")
        }

    override suspend fun bookStart(role: String, maxAge: Int, targetChars: Int): ServiceResult<BookJob> {
        val existing = demoBookJobs[role]
        if (existing != null && existing.maxAge == maxAge && existing.targetChars == targetChars) {
            return ServiceResult.Ok(existing)  // 幂等：重复 start 复用当前任务
        }
        val name = _companions.firstOrNull { it.role == role }?.name ?: "搭子"
        val job = BookJob(
            bookId = "demobook-$role-$maxAge", role = role, ownerUserId = "demo-account",
            status = "generating", nextAge = 1, totalChars = 0, targetChars = targetChars,
            maxAge = maxAge, chapters = demoAgeSummaries(role, name, maxAge),
            notice = "离线替身示例：摘要为虚构内容，不用于真实人生记录。"
        )
        demoBookJobs[role] = job
        return ServiceResult.Ok(job)
    }

    override suspend fun bookProgress(role: String): ServiceResult<BookJob> =
        demoBookJobs[role]?.let { ServiceResult.Ok(it) }
            ?: ServiceResult.Ok(BookJob(role = role, status = "empty"))

    override suspend fun bookContinue(role: String, maxChapters: Int): ServiceResult<BookJob> {
        // 第 08 轮：兜底年龄取角色卡设定值，不再固定 30 岁。
        val fallbackAge = _companions.firstOrNull { it.role == role }?.age?.coerceIn(1, 120) ?: 18
        val current = demoBookJobs[role] ?: return bookStart(role, fallbackAge, 60000)
        val perAge = if (current.maxAge > 0) current.targetChars / current.maxAge else 0
        val start = current.nextAge - 1
        val built = current.chapters.toMutableList()
        var chaptersDone = 0
        var i = start
        while (i < built.size && chaptersDone < maxChapters) {
            built[i] = built[i]  // 摘要已在 start 时生成；这里推进断点与字数
            i++; chaptersDone++
        }
        val nextAge = (i + 1).coerceAtMost(current.maxAge + 1)
        val updated = current.copy(
            chapters = built,
            nextAge = nextAge,
            totalChars = (perAge * i).coerceAtMost(current.targetChars),
            status = if (i >= built.size) "ready" else "generating"
        )
        demoBookJobs[role] = updated
        return ServiceResult.Ok(updated)
    }

    override suspend fun getReminders(): ServiceResult.Ok<List<Reminder>> = ServiceResult.Ok(demoReminders)

    override suspend fun updateDiary(entryId: String, title: String?, body: String?): ServiceResult.Ok<DiaryEntry> {
        val idx = _diaries.indexOfFirst { it.id == entryId }
        val result = if (idx >= 0) {
            val cur = _diaries[idx]
            val updated = cur.copy(title = title ?: cur.title, body = body ?: cur.body, status = "confirmed")
            _diaries[idx] = updated
            updated
        } else {
            DiaryEntry(entryId, "psychological", "user", null,
                title ?: "第一章", body ?: "", Clock.today(), source = "self_report").also { _diaries.add(it) }
        }
        // 第一章编辑后落盘：强制结束 App 再打开仍可读
        if (entryId == "d-first-chapter") {
            draftText = result.body
            store?.firstChapter = result.body
        }
        return ServiceResult.Ok(result)
    }

    // 供测试读取内部状态
    fun debugBucket(accountId: String, mode: String): List<Message> = conversations[key(accountId, mode)]?.toList() ?: emptyList()
    fun debugAllBuckets(): Set<String> = conversations.keys.toSet()
    fun currentDraftForTest(): String = draftText
    fun wasOnboardingSkippedForTest(): Boolean = onboardingSkipped
}
