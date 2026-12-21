package com.mori.app.data

import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runInterruptible
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.StandardCharsets
import java.util.concurrent.ConcurrentHashMap

/**
 * 连业务服务（默认 http://10.0.2.2:8000，仅 debug 明文 HTTP）。
 *
 * 第二轮 P0 修复：**所有网络 I/O 一律在 ioDispatcher 上执行**。
 * - `request()` 只能被 `blockingRequest()` 调用，后者经由 `runInterruptible(ioDispatcher)` 进入，
 *   既是正确的调度，也支持取消（取消时中断工作线程）。
 * - `assertNotMainThread()` 是硬护栏：真机/模拟器上若在主线程发起请求，立刻抛错而不是等待系统
 *   抛 NetworkOnMainThreadException —— 让同类回归在第一次点击就暴露。
 * - 真实故障（离线 / HTTP / 认证 / 解析）如实返回 ServiceResult.Err，绝不回退模拟响应。
 */
class ApiRepository(
    private val baseUrl: String = SessionStore.DEFAULT_API_BASE,
    private var token: String = "",
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO
) : MoriRepository {
    override val usesDemoData = false

    private val cache = ApiCache()
    private var lastAccountToken: String? = null
    private var lastAccount: Account? = null

    /** 测试用：记录执行网络 I/O 的线程名，验证确实不在主线程 */
    @Volatile
    var threadProbe: ((String) -> Unit)? = null

    fun getBaseUrl() = baseUrl

    fun setToken(value: String) {
        if (value != token) {
            token = value
            lastAccount = null
            lastAccountToken = null
            cache.messages.clear()
        }
    }

    fun hasToken() = token.isNotBlank()

    private fun endpoint(path: String) = "$baseUrl$path"

    private sealed class HttpOutcome {
        data class Body(val text: String, val code: Int) : HttpOutcome()
        data class Failure(val kind: ServiceResult.Err.Kind, val message: String) : HttpOutcome()
    }

    // ---------------- 线程与调度 ----------------

    /**
     * 主线程护栏。非 Android 环境（JVM 单元测试）里 Looper 未 mock 会抛异常，忽略即可。
     */
    private fun assertNotMainThread() {
        try {
            val looper = android.os.Looper.myLooper()
            if (looper != null && looper == android.os.Looper.getMainLooper()) {
                throw IllegalStateException("网络请求不得在主线程执行：$baseUrl")
            }
        } catch (e: IllegalStateException) {
            if (e.message?.contains("主线程") == true) throw e
        } catch (_: Throwable) {
            // 非 Android 运行环境，跳过
        }
    }

    private suspend fun request(
        method: String,
        path: String,
        body: String?,
        auth: Boolean = true
    ): HttpOutcome = runInterruptible(ioDispatcher) {
        blockingRequest(method, path, body, auth)
    }

    private suspend fun upload(path: String, audioPath: String): HttpOutcome =
        runInterruptible(ioDispatcher) { blockingUpload(path, audioPath) }

    private fun blockingRequest(method: String, path: String, body: String?, auth: Boolean): HttpOutcome {
        assertNotMainThread()
        threadProbe?.invoke(Thread.currentThread().name)
        var conn: HttpURLConnection? = null
        return try {
            if (Thread.currentThread().isInterrupted) throw InterruptedException("已取消")
            val connection = URL(endpoint(path)).openConnection() as HttpURLConnection
            conn = connection
            // PATCH 在部分 JVM 的 HttpURLConnection（sun 实现）会抛 ProtocolException；
            // Android 真机的 OkHttp 实现原生支持。这里反射兜底，保证单测与真机都能发 PATCH。
            try {
                connection.requestMethod = method
            } catch (_: java.net.ProtocolException) {
                var clazz: Class<*>? = connection.javaClass
                var patched = false
                while (clazz != null && !patched) {
                    try {
                        val f = clazz.getDeclaredField("method")
                        f.isAccessible = true
                        f.set(connection, method)
                        patched = true
                    } catch (_: NoSuchFieldException) {
                        clazz = clazz.superclass
                    }
                }
                if (!patched) throw java.net.ProtocolException("无法设置 HTTP 方法 $method")
            }
            connection.apply {
                instanceFollowRedirects = false
                connectTimeout = CONNECT_TIMEOUT_MS
                readTimeout = if (method != "GET") 65_000 else READ_TIMEOUT_MS
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                setRequestProperty("Accept", "application/json")
                if (auth && token.isNotBlank()) setRequestProperty("Authorization", "Bearer $token")
                if (body != null) {
                    doOutput = true
                    outputStream.use { it.write(body.toByteArray(StandardCharsets.UTF_8)) }
                }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.use {
                BufferedReader(InputStreamReader(it, StandardCharsets.UTF_8)).readText()
            } ?: ""
            if (code in 200..299) HttpOutcome.Body(text, code) else failureOf(code, text)
        } catch (e: InterruptedException) {
            throw e
        } catch (e: Exception) {
            HttpOutcome.Failure(
                ServiceResult.Err.Kind.OFFLINE,
                "业务服务不可达：$baseUrl（${e.javaClass.simpleName}）"
            )
        } finally {
            try { conn?.disconnect() } catch (_: Exception) { }
        }
    }

    private fun blockingUpload(path: String, audioPath: String): HttpOutcome {
        assertNotMainThread()
        threadProbe?.invoke(Thread.currentThread().name)
        var conn: HttpURLConnection? = null
        return try {
            val file = java.io.File(audioPath)
            if (!file.exists() || file.length() == 0L) {
                return HttpOutcome.Failure(ServiceResult.Err.Kind.PERMISSION, "录音文件不存在或为空")
            }
            if (file.length() > MAX_AUDIO_BYTES) {
                return HttpOutcome.Failure(ServiceResult.Err.Kind.HTTP, "录音过大（>10MB），请缩短时长")
            }
            val boundary = "----MoriBoundary${System.currentTimeMillis()}"
            conn = (URL(endpoint(path)).openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = CONNECT_TIMEOUT_MS
                readTimeout = UPLOAD_TIMEOUT_MS
                doOutput = true
                setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
                if (token.isNotBlank()) setRequestProperty("Authorization", "Bearer $token")
            }
            conn.outputStream.use { out ->
                val head = "--$boundary\r\n" +
                    "Content-Disposition: form-data; name=\"audio\"; filename=\"voice.m4a\"\r\n" +
                    "Content-Type: audio/mp4\r\n\r\n"
                out.write(head.toByteArray(StandardCharsets.UTF_8))
                file.inputStream().use { it.copyTo(out) }
                out.write("\r\n--$boundary--\r\n".toByteArray(StandardCharsets.UTF_8))
                out.flush()
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.use { BufferedReader(InputStreamReader(it, StandardCharsets.UTF_8)).readText() } ?: ""
            if (code in 200..299) HttpOutcome.Body(text, code) else failureOf(code, text)
        } catch (e: InterruptedException) {
            throw e
        } catch (e: Exception) {
            HttpOutcome.Failure(ServiceResult.Err.Kind.OFFLINE, "转写服务不可达（${e.javaClass.simpleName}）")
        } finally {
            try { conn?.disconnect() } catch (_: Exception) { }
        }
    }

    private fun failureOf(code: Int, text: String): HttpOutcome.Failure {
        val msg = try {
            val o = JSONObject(text)
            o.optJSONObject("error")?.optString("message")?.takeIf { it.isNotBlank() } ?: "HTTP $code"
        } catch (_: Exception) { "HTTP $code" }
        val kind = when (code) {
            401, 403 -> ServiceResult.Err.Kind.AUTH
            404 -> ServiceResult.Err.Kind.HTTP
            else -> ServiceResult.Err.Kind.HTTP
        }
        return HttpOutcome.Failure(kind, msg)
    }

    private inline fun <T> decode(text: String, transform: (JSONObject) -> T): ServiceResult<T> =
        try { ServiceResult.Ok(transform(JSONObject(text))) }
        catch (e: Exception) { ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "响应解析失败：${e.message}") }

    // ---------------- 账号与会话 ----------------

    override suspend fun getAccount(): ServiceResult<Account> {
        if (token.isBlank()) {
            return ServiceResult.Err(ServiceResult.Err.Kind.AUTH, "尚未建立会话，请先完成首次设置")
        }
        if (lastAccount != null && lastAccountToken == token) return ServiceResult.Ok(lastAccount!!)
        return when (val r = request("GET", "/v1/account", null)) {
            is HttpOutcome.Body -> decode(r.text) { parseAccount(it).also { a ->
                lastAccount = a; lastAccountToken = token
            } }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    override suspend fun createSession(displayName: String, timezone: String): ServiceResult<Account> {
        val payload = JSONObject().put("display_name", displayName).put("timezone", timezone).toString()
        return when (val r = request("POST", "/v1/session", payload, auth = false)) {
            is HttpOutcome.Body -> decode(r.text) {
                val a = parseAccount(it)
                if (a.token.isBlank()) throw IllegalStateException("服务未返回 token")
                token = a.token
                lastAccount = a
                lastAccountToken = a.token
                a
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    override suspend fun completeOnboarding(displayName: String, skipped: Boolean, draft: String): ServiceResult<Account> {
        // 兼容旧调用：无结构化答案时提交空数组（未答即留空，不填默认值）
        return completeOnboardingWithAnswers(OnboardingAnswers(), displayName, draft)
    }

    /**
     * 第 06 轮：按 OpenAPI OnboardingIn 公共合同提交首次问答的真实选择。
     * 未答项保持 null / 空数组——服务端据此判断"未答"，不冒充用户选择。
     */
    suspend fun completeOnboardingWithAnswers(answers: OnboardingAnswers, displayName: String, draft: String): ServiceResult<Account> {
        val interests = JSONArray(); answers.interests.forEach { interests.put(it) }
        val research = JSONArray(); answers.researchTopics.forEach { research.put(it) }
        val concerns = JSONArray(); answers.concerns.forEach { concerns.put(it) }
        val sports = JSONArray(); answers.favoriteSports.forEach { sports.put(it) }
        val health = JSONObject()
        answers.heightCm?.let { health.put("height_cm", it) }
        answers.weightKg?.let { health.put("weight_kg", it) }
        answers.sleepNote?.let { health.put("sleep_note", it) }
        answers.activityNote?.let { health.put("activity_note", it) }
        if (answers.favoriteSports.isNotEmpty()) health.put("favorite_sports", sports)

        val body = JSONObject()
            .put("interests", interests)
            .put("research_topics", research)
            .put("concerns", concerns)
            .put("health_profile", health)
        answers.mood?.let { body.put("mood", it) }
        answers.emotionalPressure?.let { body.put("emotional_pressure", it) }
        answers.financialPressure?.let { body.put("financial_pressure", it) }
        return when (val r = request("POST", "/v1/onboarding", body.toString())) {
            is HttpOutcome.Body -> {
                // 问卷实际回答写入第一章。未作答时也清空服务端占位内容。
                val diaryId = runCatching { JSONObject(r.text).optJSONObject("draft")?.optString("id") }
                    .getOrNull()?.takeIf { it.isNotBlank() }
                if (diaryId == null && draft.isNotBlank()) {
                    return ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "缺少心理日记编号，第一章未保存")
                }
                if (diaryId != null) {
                    val patch = JSONObject().put("body", draft).put("status", "confirmed")
                    val saved = request("PATCH", "/v1/diaries/$diaryId", patch.toString())
                    if (saved is HttpOutcome.Failure) return ServiceResult.Err(saved.kind, saved.message)
                }
                when (val account = getAccount()) {
                    is ServiceResult.Err -> account
                    is ServiceResult.Ok -> {
                        val updated = account.data.copy(onboardingComplete = true, token = token, displayName = displayName)
                        lastAccount = updated
                        lastAccountToken = token
                        ServiceResult.Ok(updated)
                    }
                }
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    /** 覆盖接口方法：结构化答案入口（供 UI 直接调用） */
    override suspend fun submitOnboardingAnswers(answers: OnboardingAnswers): ServiceResult<Account> =
        completeOnboardingWithAnswers(answers, lastAccount?.displayName ?: "", "")

    // ---------------- 会话（按 account|mode 隔离） ----------------

    override suspend fun getChat(accountId: String, mode: String): ServiceResult<List<Message>> {
        val k = "$accountId|$mode"
        cache.messages[k]?.let { return ServiceResult.Ok(it) }
        return when (val r = request("GET", "/v1/chat/$mode", null)) {
            is HttpOutcome.Body -> {
                val list = try {
                    val arr = JSONObject(r.text).optJSONArray("items") ?: JSONArray()
                    (0 until arr.length()).map { parseMessage(arr.getJSONObject(it), k) }
                } catch (e: Exception) {
                    return ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "聊天解析失败：${e.message}")
                }
                cache.messages[k] = list
                ServiceResult.Ok(list)
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    override suspend fun sendTurn(accountId: String, mode: String, text: String?, topic: String?,
                                  image: ChatImage?, shareSummary: Boolean, shareWearable: Boolean): ServiceResult<List<Message>> {
        val k = "$accountId|$mode"
        val obj = JSONObject().put("request_id", java.util.UUID.randomUUID().toString())
        text?.let { obj.put("text", it) }
        topic?.let { obj.put("topic", it) }
        image?.let { obj.put("image_base64", it.base64).put("image_mime", it.mimeType) }
        obj.put("share_summary", shareSummary)
        obj.put("share_wearable", shareWearable)
        return when (val r = request("POST", "/v1/chat/$mode/turn", obj.toString())) {
            is HttpOutcome.Body -> {
                val response: JSONObject
                val incoming = try {
                    response = JSONObject(r.text)
                    val arr = response.optJSONArray("messages") ?: JSONArray()
                    (0 until arr.length()).map { parseMessage(arr.getJSONObject(it), k) }
                } catch (e: Exception) {
                    return ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "消息解析失败：${e.message}")
                }
                // 服务端返回增量消息：只追加到当前 key，不触碰其他会话
                val merged: List<Message> = (cache.messages[k] ?: emptyList()) + incoming
                cache.messages[k] = merged
                val notice = response.str("notice") ?: if (response.optString("mode_used") == "mock") {
                    "本轮为模型演示回复"
                } else null
                ServiceResult.Ok(merged, notice, response.str("journal_anchor_id"))
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message) // 不回退模拟
        }
    }

    override suspend fun writeLifeDiary(accountId: String, mode: String): ServiceResult<List<Message>> {
        val k = "$accountId|$mode"
        return when (val r = request("POST", "/v1/companions/$mode/life-diary", "{}")) {
            is HttpOutcome.Body -> {
                val notice = try { JSONObject(r.text).str("notice") } catch (_: Exception) { null }
                // 服务端已把日记写进会话，清掉本地缓存后重新拉取，保证对话框立即出现。
                cache.messages.remove(k)
                when (val chat = getChat(accountId, mode)) {
                    is ServiceResult.Ok -> ServiceResult.Ok(chat.data, notice ?: chat.notice, chat.journalAnchorId)
                    else -> chat
                }
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    /** 乐观更新：只写当前会话桶，失败时由调用方回滚 */
    fun cacheAppend(accountId: String, mode: String, message: Message) {
        val k = "$accountId|$mode"
        cache.messages[k] = (cache.messages[k] ?: emptyList()) + message
    }

    override suspend fun setWatchPaused(accountId: String, paused: Boolean): ServiceResult<Boolean> =
        servicePost("/v1/chat/watch/pause", JSONObject().put("paused", paused).toString()) {
            it.getBoolean("paused").also { actual -> cache.watchPaused[accountId] = actual }
        }
    override suspend fun isWatchPaused(accountId: String): Boolean =
        serviceGet("/v1/chat/watch/state") { it.getBoolean("paused") }.getOrNull()
            ?: cache.watchPaused[accountId] ?: false
    override suspend fun setWatchTopic(accountId: String, topic: String) { cache.watchTopic[accountId] = topic }
    override suspend fun getWatchTopic(accountId: String) = cache.watchTopic[accountId] ?: "wellbeing"

    override suspend fun shareWatchSummary(accountId: String): ServiceResult<String> =
        serviceGet("/v1/shared-summaries") { root ->
            val summaries = root.getJSONArray("items")
            (0 until summaries.length()).mapNotNull { position ->
                val summary = summaries.getJSONObject(position)
                val grants = summary.optJSONArray("authorizations") ?: JSONArray()
                val allowed = (0 until grants.length()).any { index ->
                    val grant = grants.getJSONObject(index)
                    grant.optString("audience") == "watch" && grant.optString("status") == "active"
                }
                if (allowed && !summary.optBoolean("revoked")) summary.optString("body") else null
            }.joinToString("\n")
        }

    // ---------------- 报告 ----------------

    override suspend fun getReport(period: String, scope: String, anchor: String): ServiceResult<Report> =
        when (val r = request("GET", "/v1/reports/$period?scope=$scope&anchor=$anchor", null)) {
            is HttpOutcome.Body -> try { parseReport(JSONObject(r.text)) }
                catch (e: Exception) { ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "报告解析失败：${e.message}") }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }

    // ---------------- 任务 ----------------

    override suspend fun getTasks(scope: String?): ServiceResult<List<Task>> {
        val path = if (scope == null) "/v1/tasks" else "/v1/tasks?scope=$scope"
        return when (val r = request("GET", path, null)) {
            is HttpOutcome.Body -> try {
                val arr = JSONObject(r.text).optJSONArray("items") ?: JSONArray()
                ServiceResult.Ok((0 until arr.length()).map { parseTask(arr.getJSONObject(it)) })
            } catch (e: Exception) { ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "任务解析失败：${e.message}") }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    override suspend fun createTask(scope: String, horizon: String, title: String, dueDate: String, reminderFrequency: String): ServiceResult<Task> {
        val body = JSONObject().put("scope", scope).put("horizon", horizon).put("title", title)
            .put("due_date", dueDate).put("reminder_frequency", reminderFrequency).toString()
        return servicePost("/v1/tasks", body) { parseTask(it) }
    }

    override suspend fun confirmTask(id: String, eventId: String, status: String, confirmedOn: String): ServiceResult<Task> {
        // event_id 即幂等键：同一 event_id 重复提交，服务端只记一次
        val body = JSONObject().put("event_id", eventId).put("status", status)
            .put("confirmed_on", confirmedOn).toString()
        return servicePost("/v1/tasks/$id/confirm", body) { parseTask(it) }
    }

    override suspend fun rescheduleTask(id: String, newDueDate: String): ServiceResult<Task> {
        val body = JSONObject().put("due_date", newDueDate).toString()
        return servicePost("/v1/tasks/$id", body) { parseTask(it) }
    }

    // ---------------- 热点 / 搭子 / 日记 ----------------

    override suspend fun getTopics(): ServiceResult<List<Topic>> =
        serviceGet("/v1/topics") { json ->
            val arr = json.optJSONArray("items") ?: JSONArray()
            (0 until arr.length()).map { parseTopic(arr.getJSONObject(it)) }
        }

    /** 兼容旧调用：toggle 语义映射到"不感兴趣"反馈端点。 */
    override suspend fun toggleTopicInterest(id: String): ServiceResult<List<Topic>> =
        markTopicNotInterested(id)

    /**
     * 第 06 轮：热点"不感兴趣"反馈，走 OpenAPI 定义的
     * POST /v1/topics/{topic_id}/not-interested（此前误用 /interest，服务端并不存在）。
     */
    override suspend fun markTopicNotInterested(id: String): ServiceResult<List<Topic>> =
        when (val r = request("POST", "/v1/topics/$id/not-interested", "{}")) {
            is HttpOutcome.Body -> getTopics()
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }

    override suspend fun getCompanions(): ServiceResult<List<Companion>> =
        serviceGet("/v1/companions") { json ->
            val arr = json.optJSONArray("items") ?: JSONArray()
            (0 until arr.length()).map { i -> parseCompanion(arr.getJSONObject(i)) }
        }

    suspend fun mealLog(day:String) = serviceGet("/v1/meals/log?day=$day") { it }
    suspend fun saveMeal(body:JSONObject) = servicePost("/v1/meals/log",body.toString()) { it }
    suspend fun removeMeal(id:String) = servicePost("/v1/meals/log/$id/delete","{}") { it }
    suspend fun estimateMeal(name:String,grams:Double) = servicePost("/v1/meals/estimate",
        JSONObject().put("name",name).put("grams",grams).toString()) { it }

    suspend fun island(day: String) = serviceGet("/v1/island/v2/home?day=$day") { parseIsland(it) }

    suspend fun simulations() = serviceGet("/v1/island/v2/simulations") { it }
    suspend fun newSimulation(days:Int) = servicePost("/v1/island/v2/simulations",
        JSONObject().put("days",days).put("mode","local").toString()) { it }
    suspend fun simAction(id:String,action:String) = servicePost("/v1/island/v2/simulations/$id/$action",
        if(action=="run") """{"steps":5}""" else "{}") { it }
    suspend fun removeSimulation(id:String) = serviceWrite("DELETE","/v1/island/v2/simulations/$id","{}") { it }

    override suspend fun listAnimals(): ServiceResult<List<AnimalOption>> =
        serviceGet("/v1/animals") { json ->
            val arr = json.optJSONArray("items") ?: JSONArray()
            (0 until arr.length()).map { i -> parseAnimal(arr.getJSONObject(i)) }
        }

    override suspend fun selectAnimals(
        physicalId: String,
        psychologicalId: String
    ): ServiceResult<Pair<Companion, Companion>> {
        val body = JSONObject()
            .put("physical_animal", physicalId)
            .put("psychological_animal", psychologicalId)
            .toString()
        return servicePost("/v1/companions/animals/select", body) { json ->
            parseCompanion(json.getJSONObject("physical")) to
                parseCompanion(json.getJSONObject("psychological"))
        }
    }

    override suspend fun selectCompanions(
        physical: String?,
        psychological: String?,
        physicalCustom: CustomAnimal?,
        psychologicalCustom: CustomAnimal?
    ): ServiceResult<Pair<Companion, Companion>> {
        fun choice(presetId: String?, custom: CustomAnimal?): JSONObject {
            val obj = JSONObject()
            if (custom != null) {
                obj.put("custom", custom.toJson())
            } else {
                obj.put("animal_id", presetId ?: "")
            }
            return obj
        }
        val body = JSONObject()
            .put("physical", choice(physical, physicalCustom))
            .put("psychological", choice(psychological, psychologicalCustom))
            .toString()
        return servicePost("/v1/companions/animals/select", body) { json ->
            parseCompanion(json.getJSONObject("physical")) to
                parseCompanion(json.getJSONObject("psychological"))
        }
    }

    override suspend fun generateBook(role: String, maxAge: Int): ServiceResult<Companion> {
        val body = JSONObject().put("max_age", maxAge).toString()
        return servicePost("/v1/companions/$role/book", body) { parseCompanion(it) }
    }

    /**
     * OpenAPI 1.2.0 没有 /v1/milestones 端点。年度足迹不再依赖该越界端点：
     * 用年度报告的 sections/rows 派生可见里程碑，拿不到就返回空列表（不伪造数据）。
     * Demo 侧仍保留带示例标识的里程碑用于离线验收。
     */
    override suspend fun getMilestones(): ServiceResult<List<Milestone>> =
        when (val r = getReport("yearly", "psychological", Clock.today())) {
            is ServiceResult.Ok -> {
                val derived = r.data.sections.flatMap { section ->
                    section.rows.filter { it.value != null }.take(2).map { row ->
                        Milestone("calendar", row.label, row.value ?: "", section.id)
                    }
                }.take(4)
                ServiceResult.Ok(derived)
            }
            is ServiceResult.Err -> ServiceResult.Err(r.kind, r.message)
        }

    override suspend fun getDiaries(kind: String, role: String?): ServiceResult<List<DiaryEntry>> {
        val q = if (role == null) "" else "?role=$role"
        return serviceGet("/v1/diaries/$kind$q") { json ->
            val arr = json.optJSONArray("items") ?: JSONArray()
            (0 until arr.length()).map { i -> parseDiary(arr.getJSONObject(i)) }
        }
    }

    override suspend fun saveDiary(entry: DiaryEntry): ServiceResult<DiaryEntry> {
        val body = JSONObject().put("title", entry.title).put("body", entry.body)
            .put("day", entry.day).put("status", entry.status).toString()
        return servicePost("/v1/diaries/${entry.kind}", body) { parseDiary(it) }
    }

    // ---------------- 记忆（含 30 天回收站） ----------------

    override suspend fun getMemories(accountId: String): ServiceResult<List<MemoryItem>> {
        val active = when (val result = request("GET", "/v1/memories", null)) {
            is HttpOutcome.Body -> try {
                val body = JSONTokener(result.text).nextValue()
                parseMemories(if (body is JSONArray) body else (body as JSONObject).getJSONArray("items"), accountId)
            } catch (_: Exception) {
                return ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "记忆列表格式不正确")
            }
            is HttpOutcome.Failure -> return ServiceResult.Err(result.kind, result.message)
        }
        return when (val trash = serviceGet("/v1/memories/recycle") { parseMemories(it.getJSONArray("items"), accountId) }) {
            is ServiceResult.Ok -> ServiceResult.Ok(active + trash.data)
            is ServiceResult.Err -> trash
        }
    }

    override suspend fun addMemory(accountId: String, content: String, source: String): ServiceResult<List<MemoryItem>> {
        val body = JSONObject().put("content", content).put("source", source).toString()
        return when (val result = request("POST", "/v1/memories", body)) {
            is HttpOutcome.Body -> getMemories(accountId)
            is HttpOutcome.Failure -> ServiceResult.Err(result.kind, result.message)
        }
    }

    override suspend fun deleteMemory(accountId: String, id: String, kind: String,
                                      label: String): ServiceResult<List<MemoryItem>> {
        val body = JSONObject().put("kind", kind).put("ref_id", id).put("label", label).toString()
        return when (val r = request("DELETE", "/v1/memories", body)) {
            is HttpOutcome.Body -> getMemories(accountId)
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    override suspend fun restoreMemory(accountId: String, id: String): ServiceResult<List<MemoryItem>> =
        when (val r = servicePost("/v1/memories/recycle/$id/restore", "{}") { it }) {
            is ServiceResult.Ok -> if (r.data.optString("state") == "restored") getMemories(accountId)
                else ServiceResult.Err(ServiceResult.Err.Kind.HTTP, r.data.optString("message", "恢复失败"))
            is ServiceResult.Err -> r
        }

    // ---------------- 穿戴 ----------------

    suspend fun connectDeepSeek(key: String): ServiceResult<String> {
        val url = runCatching { java.net.URI.create(baseUrl) }.getOrNull()
        val debugLoopback = com.mori.app.BuildConfig.DEBUG &&
            url?.host in setOf("localhost", "127.0.0.1", "10.0.2.2")
        if (url?.scheme != "https" && !debugLoopback) {
            return ServiceResult.Err(ServiceResult.Err.Kind.HTTP, "请使用 HTTPS 服务，或用 USB 调试转发连接本机服务")
        }
        val body = JSONObject().put("api_key", key.trim()).toString()
        return servicePost("/v1/companions/model/connect", body) { it.getString("model") }
    }

    override suspend fun getJournalMonth(month: String): ServiceResult<JournalMonth> =
        serviceGet("/v1/journal/calendar/$month") { data ->
            JournalMonth(
                data.getJSONArray("entries").objects().map { it.toJournalEntry() },
                data.getJSONArray("categories").objects().map { it.toJournalCategory() }
            )
        }

    override suspend fun generateJournal(accountId: String, role: String, anchorId: String): ServiceResult<JournalEntry> =
        servicePost("/v1/journal/generate", JSONObject().put("role", role).put("anchor_id", anchorId).toString()) {
            it.toJournalEntry()
        }

    override suspend fun editJournal(entry: JournalEntry): ServiceResult<JournalEntry> =
        if(entry.id.startsWith("new-")) servicePost("/v1/journal/entries", entry.editJson()
            .put("day",entry.day).put("role", entry.role).put("request_id",entry.id).toString()) { it.toJournalEntry() }
        else serviceWrite("PATCH", "/v1/journal/entries/${entry.id}", entry.editJson().toString()) { it.toJournalEntry() }

    override suspend fun planFromTodo(entryId: String, todoId: String): ServiceResult<TodoPlan> =
        servicePost("/v1/journal/entries/$entryId/todos/$todoId/plan", "{}") { o ->
            TodoPlan(parseTask(o.getJSONObject("task")), o.optBoolean("created"))
        }

    override suspend fun getTodoPlanStatus(entryId: String, todoId: String): ServiceResult<TodoPlanStatus> =
        when (val r = request("GET", "/v1/journal/entries/$entryId/todos/$todoId/plan", null)) {
            is HttpOutcome.Body -> try {
                val o = JSONObject(r.text)
                val task = if (o.optBoolean("joined") && !o.isNull("task")) parseTask(o.getJSONObject("task")) else null
                ServiceResult.Ok(TodoPlanStatus(
                    o.optString("entry_id"), o.optString("todo_id"), o.optBoolean("joined"), task
                ))
            } catch (e: Exception) { ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "计划状态解析失败：${e.message}") }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }

    override suspend fun saveJournalCategory(id: String?, name: String, color: String): ServiceResult<JournalCategory> {
        val payload = JSONObject().put("name", name).put("color", color).toString()
        return if (id == null) servicePost("/v1/journal/categories", payload) { it.toJournalCategory() }
        else serviceWrite("PUT", "/v1/journal/categories/$id", payload) { it.toJournalCategory() }
    }

    suspend fun configureAndProbeModel(role: String, provider: String, model: String, key: String): ServiceResult<String> {
        val config = JSONObject().put("provider_id", provider).put("model", model)
        if (key.isNotBlank()) config.put("api_key", key)
        return when (val saved = request("PUT", "/v1/companions/$role/model", config.toString())) {
            is HttpOutcome.Failure -> ServiceResult.Err(saved.kind, saved.message)
            is HttpOutcome.Body -> servicePost("/v1/companions/$role/model/test", "{}") {
                "${it.optString("model_status")} · ${it.optString("message")}"
            }
        }
    }

    suspend fun importSteps(day: String, steps: Long, sourceName: String): ServiceResult<String> {
        val record = JSONObject().put("day", day).put("metric_key", "steps")
            .put("value", steps).put("unit", "步").put("source", "wearable")
            .put("source_name", sourceName).put("external_id", "health-connect-steps-$day")
        return servicePost("/v1/wearables/import", JSONObject().put("records", JSONArray().put(record)).toString()) {
            if (it.optInt("unchanged") > 0) "当天记录已同步" else "当天步数已同步"
        }
    }

    override suspend fun getWearableState(accountId: String): ServiceResult<WearableState> =
        serviceGet("/v1/wearables/state") { json ->
            WearableState(
                apiAvailable = json.optBoolean("api_available", true),
                permissionGranted = json.optString("permission_state") == "granted",
                permissionState = json.optString("permission_state", "not_requested"),
                source = json.optString("source", "api"),
                sourceName = json.optString("source_name", "业务服务"),
                lastSyncAt = json.optString("last_sync_at").takeIf { it.isNotBlank() },
                steps = json.optString("steps", "暂无记录"),
                note = json.optString("note", "")
            )
        }

    override suspend fun setWearablePermission(accountId: String, state: String): ServiceResult<WearableState> =
        servicePost("/v1/wearables/permission", JSONObject().put("state", state).toString()) { json ->
            WearableState(
                apiAvailable = json.optBoolean("api_available", true),
                permissionGranted = state == "granted",
                permissionState = state,
                source = json.optString("source", if (state == "granted") "band" else "api"),
                sourceName = json.optString("source_name", "业务服务"),
                lastSyncAt = json.optString("last_sync_at").takeIf { it.isNotBlank() },
                steps = json.optString("steps", "暂无记录"),
                note = json.optString("note", "")
            )
        }

    // ---------------- 语音 ----------------

    override suspend fun transcribeVoice(audioPath: String): ServiceResult<VoiceTranscript> =
        when (val r = upload("/v1/voice/transcribe", audioPath)) {
            is HttpOutcome.Body -> decode(r.text) {
                val text = it.optString("text").trim()
                if (text.isEmpty()) throw IllegalStateException("识别结果为空")
                VoiceTranscript(
                    text = text,
                    id = it.optString("id").takeIf { v -> v.isNotBlank() },
                    modeUsed = it.optString("mode_used", "mock"),
                    note = it.optString("note")
                )
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }

    /**
     * R9-04：餐照食材候选分析。POST /v1/meals/analyze。
     */
    override suspend fun analyzeMeal(image: ChatImage, text: String?, role: String): ServiceResult<MealAnalysis> {
        val obj = JSONObject()
            .put("image_base64", image.base64)
            .put("image_mime", image.mimeType)
            .put("role", role)
        text?.let { obj.put("text", it) }
        return when (val r = request("POST", "/v1/meals/analyze", obj.toString())) {
            is HttpOutcome.Body -> decode(r.text) { json ->
                val ingredients = json.optJSONArray("ingredients")?.let { arr ->
                    (0 until arr.length()).map { arr.optString(it) }
                } ?: emptyList()
                MealAnalysis(
                    ingredients = ingredients,
                    portion = json.optString("portion").takeIf { it.isNotBlank() },
                    portionKnown = json.optBoolean("portion_known", false),
                    estimateRangeKcal = json.optString("estimate_range_kcal").takeIf { it.isNotBlank() },
                    note = json.optString("note"),
                    modeUsed = json.optString("mode_used", "mock"),
                    example = json.optBoolean("example", true)
                )
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    /**
     * R9-04：确认修订稿。POST /v1/voice/transcript/confirm，
     * 返回整段消息（用户修订稿 + 搭子回复），合并进当前会话桶。
     */
    override suspend fun confirmVoiceTranscript(
        accountId: String, mode: String, transcriptId: String?,
        requestId: String, editedText: String
    ): ServiceResult<List<Message>> {
        if (transcriptId.isNullOrBlank()) {
            // 没有 transcript_id（例如 Demo/旧服务）：回退到普通 turn，不假装确认成功
            return sendTurn(accountId, mode, editedText, null)
        }
        val obj = JSONObject()
            .put("transcript_id", transcriptId)
            .put("request_id", requestId)
            .put("mode", mode)
            .put("edited_text", editedText)
        val k = "$accountId|$mode"
        return when (val r = request("POST", "/v1/voice/transcript/confirm", obj.toString())) {
            is HttpOutcome.Body -> {
                val response: JSONObject
                val incoming = try {
                    response = JSONObject(r.text)
                    val arr = response.optJSONArray("messages") ?: JSONArray()
                    (0 until arr.length()).map { parseMessage(arr.getJSONObject(it), k) }
                } catch (e: Exception) {
                    return ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "确认回复解析失败：${e.message}")
                }
                val merged: List<Message> = (cache.messages[k] ?: emptyList()) + incoming
                cache.messages[k] = merged
                val notice = response.str("notice") ?: if (response.optString("mode_used") == "mock") {
                    "本轮为模型演示回复"
                } else null
                ServiceResult.Ok(merged, notice, response.str("journal_anchor_id"))
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    // ==================== 第 06 轮新增能力 ====================

    /** 穿戴多指标逐条导入：POST /v1/wearables/import */
    override suspend fun importWearableRecords(records: List<WearableRecord>): ServiceResult<WearableImportResult> {
        val arr = JSONArray()
        records.forEach { rec ->
            val o = JSONObject().put("day", rec.day).put("metric_key", rec.metricKey)
                .put("source", rec.source).put("source_name", rec.sourceName)
            if (rec.value.isNotBlank()) o.put("value", rec.value)
            if (rec.unit.isNotBlank()) o.put("unit", rec.unit)
            rec.externalId?.let { o.put("external_id", it) }
            arr.put(o)
        }
        return servicePost("/v1/wearables/import", JSONObject().put("records", arr).toString()) {
            WearableImportResult(it.optInt("accepted"), it.optInt("updated"), it.optInt("unchanged"))
        }
    }

    /** 穿戴状态：GET /v1/wearables/status（可追溯的窗口/来源/同步时间） */
    override suspend fun getWearableStatus(): ServiceResult<WearableState> =
        serviceGet("/v1/wearables/status") { json ->
            WearableState(
                apiAvailable = json.optBoolean("available", true),
                permissionGranted = json.optString("permission_state") == "granted",
                permissionState = json.optString("permission_state", "not_requested"),
                source = json.optString("source", "demo"),
                sourceName = json.optString("source_name", "业务服务"),
                lastSyncAt = json.str("last_sync_at"),
                statusReason = json.str("reason"),
                windowStart = json.str("window_start"),
                windowEnd = json.str("window_end")
            )
        }

    /** 小家状态：GET /v1/room */
    override suspend fun getRoom(accountId: String): ServiceResult<RoomState> =
        serviceGet("/v1/room") { json ->
            RoomState(
                physicalOutfit = json.optString("physical_outfit", "日常"),
                psychologicalOutfit = json.optString("psychological_outfit", "日常"),
                physicalEmotion = json.optString("physical_emotion", "neutral"),
                psychologicalEmotion = json.optString("psychological_emotion", "neutral"),
                physicalBubble = json.optString("physical_bubble", ""),
                psychologicalBubble = json.optString("psychological_bubble", ""),
                exampleAssets = json.optBoolean("example_assets", false),
                source = "api"
            )
        }

    /** 小家换装/情绪：PUT /v1/room */
    override suspend fun updateRoom(accountId: String, state: RoomState): ServiceResult<RoomState> {
        val body = JSONObject()
            .put("physical_outfit", state.physicalOutfit)
            .put("psychological_outfit", state.psychologicalOutfit)
            .put("physical_emotion", state.physicalEmotion)
            .put("psychological_emotion", state.psychologicalEmotion)
            .put("physical_bubble", state.physicalBubble)
            .put("psychological_bubble", state.psychologicalBubble)
        return when (val r = request("PUT", "/v1/room", body.toString())) {
            is HttpOutcome.Body -> try {
                val o = JSONObject(r.text)
                ServiceResult.Ok(RoomState(
                    o.optString("physical_outfit", state.physicalOutfit),
                    o.optString("psychological_outfit", state.psychologicalOutfit),
                    o.optString("physical_emotion", state.physicalEmotion),
                    o.optString("psychological_emotion", state.psychologicalEmotion),
                    o.optString("physical_bubble", state.physicalBubble),
                    o.optString("psychological_bubble", state.psychologicalBubble),
                    o.optBoolean("example_assets", state.exampleAssets), "api"
                ))
            } catch (e: Exception) {
                ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "小家状态解析失败：${e.message}")
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    /** 第 08 轮：保存角色卡（PUT /v1/companions/{role}），随后用该年龄生成人生书。 */
    override suspend fun updateCompanion(role: String, name: String, age: Int, keywords: List<String>): ServiceResult<Companion> {
        val arr = JSONArray(); keywords.forEach { arr.put(it) }
        val body = JSONObject().put("name", name).put("age", age).put("keywords", arr).toString()
        return when (val r = request("PUT", "/v1/companions/$role", body)) {
            is HttpOutcome.Body -> try {
                ServiceResult.Ok(parseCompanion(JSONObject(r.text)))
            } catch (e: Exception) {
                ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "角色卡解析失败：${e.message}")
            }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    /** 第 08 轮：小家旁观状态（GET /v1/room/watch），双气泡 + 情绪标签。 */
    override suspend fun watchRoom(): ServiceResult<WatchRoom> =
        serviceGet("/v1/room/watch") { json ->
            val bubbleArr = json.optJSONArray("bubbles") ?: JSONArray()
            val bubbles = (0 until bubbleArr.length()).map { i ->
                val o = bubbleArr.getJSONObject(i)
                WatchBubble(o.optString("role"), o.optString("text"), o.optString("mood", "neutral"))
            }
            val tagArr = json.optJSONArray("mood_tags") ?: JSONArray()
            val tags = (0 until tagArr.length()).map { i ->
                val o = tagArr.getJSONObject(i)
                MoodTag(o.optString("role"), o.optString("mood", "neutral"),
                    o.optString("basis", "fictional"), o.optString("source", ""))
            }
            WatchRoom(bubbles, tags,
                json.optString("physical_outfit", ""), json.optString("psychological_outfit", ""))
        }

    /** 单一搭子人生书进度：GET /v1/companions/{role}/book */
    override suspend fun getBook(role: String): ServiceResult<BookState> =
        serviceGet("/v1/companions/$role/book") { json ->
            val chapters = json.optJSONArray("chapters") ?: JSONArray()
            BookState(
                role = role,
                status = json.optString("status", "empty"),
                progress = json.optInt("progress", 0),
                chapters = (0 until chapters.length()).map { i ->
                    val c = chapters.getJSONObject(i)
                    BookChapter(c.optInt("age"), c.optString("title"), c.optString("summary"))
                },
                maxAge = json.optInt("max_age", 0),
                verifiedDate = json.str("verified_date"),
                errorMessage = json.str("error_message")
            )
        }

    // ---------------- 第 07 轮：可追踪断点人生书任务流 ----------------

    /** 解析 BookJobOut；chapters 只含逐龄摘要，不含正文。 */
    private fun parseBookJob(role: String, json: JSONObject): BookJob {
        val chapters = json.optJSONArray("chapters") ?: JSONArray()
        return BookJob(
            bookId = json.str("book_id"),
            role = json.optString("role").ifBlank { role },
            ownerUserId = json.str("owner_user_id"),
            status = json.optString("status", "empty"),
            nextAge = json.optInt("next_age", 1),
            totalChars = json.optInt("total_chars", 0),
            targetChars = json.optInt("target_chars", 0),
            maxAge = json.optInt("max_age", 0),
            chapters = (0 until chapters.length()).map { i ->
                val c = chapters.getJSONObject(i)
                BookChapter(c.optInt("age"), c.optString("title"), c.optString("summary"))
            },
            notice = json.str("notice")
        )
    }

    override suspend fun bookStart(role: String, maxAge: Int, targetChars: Int): ServiceResult<BookJob> {
        val body = JSONObject()
            .put("max_age", maxAge)
            .put("target_chars", targetChars)
            .toString()
        return servicePost("/v1/companions/$role/book/start", body) { parseBookJob(role, it) }
    }

    override suspend fun bookProgress(role: String): ServiceResult<BookJob> =
        serviceGet("/v1/companions/$role/book/progress") { parseBookJob(role, it) }

    override suspend fun bookContinue(role: String, maxChapters: Int): ServiceResult<BookJob> {
        val body = JSONObject().put("max_chapters", maxChapters).toString()
        return servicePost("/v1/companions/$role/book/continue", body) { parseBookJob(role, it) }
    }

    /** 提醒列表：GET /v1/reminders */
    override suspend fun getReminders(): ServiceResult<List<Reminder>> =
        serviceGet("/v1/reminders") { json ->
            val arr = json.optJSONArray("items") ?: JSONArray()
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                val events = o.optJSONArray("events") ?: JSONArray()
                Reminder(
                    o.optString("id"), o.optString("task_id"), o.optString("title"),
                    o.optString("trigger_at"), o.optString("frequency", "once"),
                    o.optString("status", "pending"), o.str("note"),
                    (0 until events.length()).map { e -> events.optString(e) }
                )
            }
        }

    /** 编辑已有日记：PATCH /v1/diaries/{diary_id} */
    override suspend fun updateDiary(entryId: String, title: String?, body: String?): ServiceResult<DiaryEntry> {
        val obj = JSONObject()
        title?.let { obj.put("title", it) }
        body?.let { obj.put("body", it) }
        return when (val r = request("PATCH", "/v1/diaries/$entryId", obj.toString())) {
            is HttpOutcome.Body -> try { ServiceResult.Ok(parseDiary(JSONObject(r.text))) }
                catch (e: Exception) { ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "日记解析失败：${e.message}") }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }
    }

    override suspend fun ping(): ServiceResult<String> =
        when (val r = request("GET", "/health", null, auth = false)) {
            is HttpOutcome.Body -> ServiceResult.Ok("ok")
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }

    override suspend fun clearSessionCache() {
        cache.messages.clear()
        cache.watchPaused.clear()
        cache.watchTopic.clear()
        token = ""
        lastAccount = null
        lastAccountToken = null
    }

    private suspend fun <T> serviceGet(path: String, transform: (JSONObject) -> T): ServiceResult<T> =
        when (val r = request("GET", path, null)) {
            is HttpOutcome.Body -> try { ServiceResult.Ok(transform(JSONObject(r.text))) }
                catch (e: Exception) { ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "解析失败：${e.message}") }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }

    private suspend fun <T> servicePost(path: String, body: String, transform: (JSONObject) -> T): ServiceResult<T> =
        serviceWrite("POST", path, body, transform)

    private suspend fun <T> serviceWrite(
        method: String, path: String, body: String, transform: (JSONObject) -> T
    ): ServiceResult<T> =
        when (val r = request(method, path, body)) {
            is HttpOutcome.Body -> try { ServiceResult.Ok(transform(JSONObject(r.text))) }
                catch (e: Exception) { ServiceResult.Err(ServiceResult.Err.Kind.PARSE, "解析失败：${e.message}") }
            is HttpOutcome.Failure -> ServiceResult.Err(r.kind, r.message)
        }

    // ---------------- JSON 解析 ----------------

    /** JSONObject.optString 会把 JSON null 变成字符串 "null"，这里统一收口 */
    private fun JSONObject.str(key: String): String? =
        if (isNull(key)) null else optString(key).takeIf { it.isNotBlank() }

    private fun parseAccount(o: JSONObject) = Account(
        o.optString("user_id"), o.optString("display_name"),
        o.optString("timezone", "Asia/Shanghai"), o.optBoolean("onboarding_complete"), o.optString("token")
    )

    private fun parseMessage(o: JSONObject, k: String) = Message(
        o.optString("id"), o.optString("speaker"), o.optString("text"),
        o.optString("created_at"), o.optString("mood", "neutral"),
        o.str("topic_id"), k, o.optBoolean("deleted")
    )

    private fun parseTask(o: JSONObject) = Task(
        o.optString("id"), o.optString("scope"), o.optString("horizon"),
        o.optString("title"), o.optString("due_date"), o.optString("status", "pending"),
        o.str("confirmed_on"), o.str("parent_id"), o.str("event_id"),
        o.optString("reminder_frequency", "once"), "api"
    )

    private fun parseTopic(o: JSONObject) = Topic(
        o.optString("id"), o.optString("title"), o.optString("summary"),
        o.optString("source"), o.optString("source_name"),
        o.str("url"), o.optString("published_at"),
        o.optBoolean("demo"), o.optBoolean("interested"),
        o.str("reason"), o.optString("source_status", "ok"), o.optString("source_kind", "example"),
        o.optString("topic", "")
    )

    private fun parseCompanion(o: JSONObject): Companion {
        val chapters = o.optJSONArray("chapters") ?: JSONArray()
        return Companion(
            o.optString("role"), o.optString("name"), o.optInt("age"),
            (0 until chapters.length()).map { chapters.getJSONObject(it).optString("title") },
            o.optString("model_status", "mock"), o.optString("book_status", "empty"),
            (0 until chapters.length()).map {
                val c = chapters.getJSONObject(it)
                BookChapter(c.optInt("age"), c.optString("title"), c.optString("summary"))
            },
            o.optInt("max_age"),
            o.optInt("book_progress", 0),
            o.str("book_updated_at"),
            o.str("animal_id"), o.str("animal_emoji"), o.str("animal_en"),
            o.str("animal_species"), o.str("animal_personality"),
            o.str("island_region"), o.str("island_region_key"),
            o.str("island_region_function"),
            o.str("born_on"), o.optInt("life_day", 1),
            o.str("animal_color"), o.str("animal_identity"), o.str("animal_traits"),
            o.str("animal_props"), o.str("animal_appearance"),
            o.optBoolean("animal_custom", false)
        )
    }

    private fun parseAnimal(o: JSONObject): AnimalOption = AnimalOption(
        o.optString("id"), o.optString("emoji"), o.optString("species"),
        o.optString("name_cn"), o.optString("name_en"), o.optString("personality"),
        o.optString("region"), o.optString("region_key"),
        o.optString("region_function"), o.optString("region_effect"),
        o.optString("preferred_role", "physical"),
        o.str("color"), o.str("identity"), o.str("traits"), o.str("props"), o.str("appearance"),
        o.optBoolean("custom", false)
    )

    private fun parseDiary(o: JSONObject) = DiaryEntry(
        o.optString("id"), o.optString("kind"), o.optString("origin"),
        o.str("role"), o.optString("title"), o.optString("body"),
        o.optString("day"), o.optString("status", "confirmed"), o.optBoolean("readonly"),
        o.str("archive_tag"), "api"
    )

    private fun parseMemories(arr: JSONArray, accountId: String): List<MemoryItem> {
        return (0 until arr.length()).map { i ->
            val o = arr.getJSONObject(i)
            MemoryItem(
                o.str("id") ?: o.getString("ref_id"), o.str("content") ?: o.optString("label"),
                o.str("source") ?: when (o.optString("kind")) {
                    "chat" -> "会话"
                    "summary" -> "授权摘要"
                    else -> "日记"
                },
                o.optString("created_at"), o.str("deleted_at"),
                o.optBoolean("shared"), accountId, o.optString("kind", "diary")
            )
        }
    }

    private fun parseReport(o: JSONObject): ServiceResult<Report> {
        val sections = o.optJSONArray("sections") ?: JSONArray()
        val list = (0 until sections.length()).map { s ->
            val so = sections.getJSONObject(s)
            val rows = so.optJSONArray("rows") ?: JSONArray()
            ReportSection(so.optString("id"), so.optString("title"),
                (0 until rows.length()).map { r ->
                    val ro = rows.getJSONObject(r)
                    ReportRow(ro.optString("label"), ro.str("value"), ro.str("unit"), ro.str("source"),
                        ro.str("observed_at"), ro.str("data_kind"))
                })
        }
        val tasks = o.optJSONArray("tasks") ?: JSONArray()
        val prev = o.optJSONArray("previous_tasks") ?: JSONArray()
        val coverageObj = o.optJSONObject("coverage")
        val coverage = mutableMapOf<String, Int>()
        coverageObj?.keys()?.forEach { key -> coverage[key] = coverageObj.optInt(key) }
        return ServiceResult.Ok(Report(
            o.optString("period"), o.optString("scope"), o.optString("start_date"), o.optString("end_date"),
            list, (0 until tasks.length()).map { parseTask(tasks.getJSONObject(it)) },
            (0 until prev.length()).map { parseTask(prev.getJSONObject(it)) },
            o.optBoolean("has_demo_data"), "api",
            coverage, o.optBoolean("has_example_data"), o.str("generated_at")
        ))
    }

    // ---------------- 第 12 轮：运动健康真实接入 ----------------

    private fun parseConnection(o: JSONObject) = HealthConnection(
        status = o.optString("status", "unbound"),
        provider = o.optString("provider", "none"),
        sourceName = o.str("source_name"),
        externalAccount = o.str("external_account"),
        authorizedScopes = o.optJSONArray("authorized_scopes")?.let { arr ->
            (0 until arr.length()).map { arr.optString(it) }
        } ?: emptyList(),
        physicalAccess = o.optBoolean("physical_access", true),
        psychologicalAccess = o.optBoolean("psychological_access", true),
        lastSyncAt = o.str("last_sync_at"),
        lastSyncStatus = o.str("last_sync_status"),
        revokedAt = o.str("revoked_at"),
        canReadPhysical = o.optBoolean("can_read_physical"),
        canReadPsychological = o.optBoolean("can_read_psychological"),
        note = o.str("note")
    )

    override suspend fun getHealthCapabilities(): ServiceResult<List<HealthCapability>> =
        serviceGet("/v1/health/capabilities") { root ->
            val arr = root.optJSONArray("items") ?: JSONArray()
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                HealthCapability(
                    metricKey = o.optString("metric_key"), label = o.optString("label"),
                    scope = o.optString("scope"), unit = o.optString("unit"),
                    openLevel = o.optString("open_level"), huaweiSupport = o.optString("huawei_support"),
                    huaweiDataType = o.optString("huawei_data_type"),
                    manualEntryAllowed = o.optBoolean("manual_entry_allowed")
                )
            }
        }

    override suspend fun getHealthConnection(): ServiceResult<HealthConnection> =
        serviceGet("/v1/health/connection") { parseConnection(it) }

    override suspend fun connectHealth(
        provider: String, sourceName: String, externalAccount: String?,
        scopes: List<String>, physicalAccess: Boolean, psychologicalAccess: Boolean
    ): ServiceResult<HealthConnection> {
        val body = JSONObject().put("provider", provider).put("source_name", sourceName)
            .put("physical_access", physicalAccess).put("psychological_access", psychologicalAccess)
        externalAccount?.let { body.put("external_account", it) }
        val scopeArr = JSONArray(); scopes.forEach { scopeArr.put(it) }
        body.put("authorized_scopes", scopeArr)
        return servicePost("/v1/health/connect", body.toString()) { parseConnection(it) }
    }

    override suspend fun setHealthAccess(
        physicalAccess: Boolean?, psychologicalAccess: Boolean?
    ): ServiceResult<HealthConnection> {
        val body = JSONObject()
        physicalAccess?.let { body.put("physical_access", it) }
        psychologicalAccess?.let { body.put("psychological_access", it) }
        return servicePost("/v1/health/access", body.toString()) { parseConnection(it) }
    }

    override suspend fun revokeHealth(): ServiceResult<HealthConnection> =
        servicePost("/v1/health/revoke", "{}") { parseConnection(it) }

    override suspend fun unbindHealth(): ServiceResult<HealthConnection> =
        servicePost("/v1/health/unbind", "{}") { parseConnection(it) }

    override suspend fun syncHealth(
        records: List<WearableRecord>, mode: String
    ): ServiceResult<HealthSyncResult> {
        val arr = JSONArray()
        records.forEach { r ->
            val o = JSONObject().put("day", r.day).put("metric_key", r.metricKey)
                .put("source", r.source).put("source_name", r.sourceName)
            if (r.value.isNotBlank() && r.value != "null") {
                val v = r.value.toDoubleOrNull()
                o.put("value", v ?: r.value)
            } else {
                o.put("value", JSONObject.NULL)
            }
            r.unit.takeIf { it.isNotBlank() }?.let { o.put("unit", it) }
            r.externalId?.let { o.put("external_id", it) }
            r.collectedAt?.let { o.put("collected_at", it) }
            r.timezone?.let { o.put("timezone", it) }
            r.authorizationScope?.let { o.put("authorization_scope", it) }
            r.dataType?.let { o.put("data_type", it) }
            arr.put(o)
        }
        val body = JSONObject().put("records", arr).put("mode", mode)
        return servicePost("/v1/health/sync", body.toString()) { o ->
            HealthSyncResult(
                ok = o.optBoolean("ok"), reason = o.str("reason"), runId = o.str("run_id"),
                accepted = o.optInt("accepted"), updated = o.optInt("updated"),
                unchanged = o.optInt("unchanged"), status = o.str("status")
            )
        }
    }

    override suspend fun getHealthObservations(scope: String): ServiceResult<List<HealthObservation>> =
        serviceGet("/v1/health/observations?scope=$scope") { root ->
            val arr = root.optJSONArray("items") ?: JSONArray()
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                HealthObservation(
                    day = o.optString("day"), metricKey = o.optString("metric_key"),
                    label = o.optString("label"), value = o.str("value"),
                    unit = o.optString("unit"), source = o.optString("source"),
                    sourceName = o.str("source_name"), dataKind = o.optString("data_kind", "observed"),
                    collectedAt = o.str("collected_at")
                )
            }
        }

    override suspend fun getHealthSyncRuns(): ServiceResult<List<HealthSyncRun>> =
        serviceGet("/v1/health/sync-runs") { root ->
            val arr = root.optJSONArray("items") ?: JSONArray()
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                HealthSyncRun(
                    id = o.optString("id"), status = o.optString("status"),
                    accepted = o.optInt("accepted"), updated = o.optInt("updated"),
                    unchanged = o.optInt("unchanged"), mode = o.optString("mode"),
                    createdAt = o.optString("created_at"), note = o.str("note")
                )
            }
        }

    override suspend fun deleteHealthData(metricKey: String?, day: String?): ServiceResult<Int> {
        val body = JSONObject()
        metricKey?.let { body.put("metric_key", it) }
        day?.let { body.put("day", it) }
        return servicePost("/v1/health/data/delete", body.toString()) { it.optInt("deleted") }
    }

    override suspend fun getExamPrompt(): ServiceResult<ExamPrompt> =
        serviceGet("/v1/health/exam-prompt") { o ->
            val signals = o.optJSONArray("signals")?.let { arr ->
                (0 until arr.length()).map { arr.optString(it) }
            } ?: emptyList()
            ExamPrompt(
                eligible = o.optBoolean("eligible"), reason = o.str("reason"),
                suggestedQuestion = o.str("suggested_question"), signals = signals,
                taskId = o.str("task_id")
            )
        }

    private class ApiCache {
        val messages = ConcurrentHashMap<String, List<Message>>()
        val watchPaused = ConcurrentHashMap<String, Boolean>()
        val watchTopic = ConcurrentHashMap<String, String>()
    }
}

// 顶层常量：避免 companion object 遮蔽数据类 Companion
private const val CONNECT_TIMEOUT_MS = 8000
private const val READ_TIMEOUT_MS = 10000
private const val UPLOAD_TIMEOUT_MS = 30000
private const val MAX_AUDIO_BYTES = 10L * 1024 * 1024
