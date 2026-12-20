package com.mori.app

import com.mori.app.data.ApiRepository
import com.mori.app.data.Clock
import com.mori.app.data.DemoRepository
import com.mori.app.data.InMemoryDemoPersistence
import com.mori.app.data.ServiceResult
import com.mori.app.data.SessionStore
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.ConcurrentHashMap

/**
 * 第二轮验证清单：
 * 1) P0 会话隔离（第一轮回归保留）：刚打开 / 发送后 / 群聊 / 旁观 / 跨账号
 * 2) 强制结束后 Demo 会话与任务恢复
 * 3) 12-10 完成项不进当日「昨日区」，12-11 只出现一次
 * 4) 网络请求不在调用线程（主线程）执行
 * 5) 真实失败如实返回 Err，绝不回退演示数据
 * 6) 会话 token 以 Bearer 形式用于后续请求
 */
class DemoRepositoryTest {

    private val A = "acct-a"
    private val B = "acct-b"

    // ---------------- P0 回归：会话隔离 ----------------

    @Test
    fun p0_privateChat_neverLeaksIntoOtherConversation() = runBlocking {
        val repo = DemoRepository()
        repo.sendTurn(A, "psychological", "PsychPrivateMarker147", null)

        val fresh = (repo.getChat(A, "physical") as ServiceResult.Ok).data
        assertTrue("刚打开生理会话不得含心理原文", fresh.none { "PsychPrivateMarker147" in it.text })

        repo.sendTurn(A, "physical", "PhysDifferent282", null)
        val afterSend = (repo.getChat(A, "physical") as ServiceResult.Ok).data
        assertTrue("发送后生理会话不得含心理原文", afterSend.none { "PsychPrivateMarker147" in it.text })
        assertTrue("生理会话应含自己的消息", afterSend.any { "PhysDifferent282" in it.text })

        val psych = (repo.getChat(A, "psychological") as ServiceResult.Ok).data
        assertTrue(psych.any { "PsychPrivateMarker147" in it.text })
        assertTrue("心理会话不得含生理原文", psych.none { "PhysDifferent282" in it.text })
    }

    @Test
    fun p0_group_watch_and_otherAccountStayIsolated() = runBlocking {
        val repo = DemoRepository()
        repo.sendTurn(A, "psychological", "PsychPrivateMarker147", null)
        repo.sendTurn(A, "group", "群里的话", null)
        repo.sendTurn(A, "watch", null, "news")
        repo.sendTurn(B, "physical", "另一个账号的话", null)

        listOf("physical", "group", "watch").forEach { mode ->
            val msgs = (repo.getChat(A, mode) as ServiceResult.Ok).data
            assertFalse("$mode 不得含心理私聊原文", msgs.any { "PsychPrivateMarker147" in it.text })
        }
        val bMsgs = (repo.getChat(B, "physical") as ServiceResult.Ok).data
        assertTrue("跨账号不得互相出现", bMsgs.none { "群里的话" in it.text || "PsychPrivateMarker147" in it.text })

        assertTrue(repo.debugAllBuckets().contains("$A|psychological"))
        assertTrue(repo.debugAllBuckets().contains("$A|physical"))
        assertTrue(repo.debugAllBuckets().contains("$B|physical"))
    }

    // ---------------- 强制结束后恢复 ----------------

    @Test
    fun demo_stateSurvivesProcessRestart() = runBlocking {
        val disk = InMemoryDemoPersistence()
        val first = DemoRepository(disk)
        first.completeOnboarding("小 mori", false, "第一章草稿")
        first.sendTurn(A, "psychological", "PsychPrivateMarker147", null)
        first.confirmTask("t-walk-01", "evt-t-walk-01-2026-12-10", "completed", "2026-12-10")
        first.setWatchPaused(A, true)

        // 模拟强制结束再打开：同一份磁盘，全新的仓库实例
        val reopened = DemoRepository(disk)

        val psych = (reopened.getChat(A, "psychological") as ServiceResult.Ok).data
        assertTrue("重开后心理私聊应还在", psych.any { "PsychPrivateMarker147" in it.text })

        val walk = (reopened.getTasks() as ServiceResult.Ok).data.first { it.id == "t-walk-01" }
        assertEquals("重开后任务应保持已完成", "completed", walk.status)
        assertEquals("2026-12-10", walk.confirmedOn)

        assertTrue("旁观暂停状态应恢复", reopened.isWatchPaused(A))
        assertEquals("草稿应恢复", "第一章草稿", reopened.currentDraftForTest())
    }

    // ---------------- 任务日期语义 ----------------

    @Test
    fun completedTask_appearsOnlyInNextDayReview() = runBlocking {
        val repo = DemoRepository()
        repo.confirmTask("t-walk-01", "evt-t-walk-01-2026-12-10", "completed", "2026-12-10")

        val sameDay = (repo.getReport("daily", "physical", "2026-12-10") as ServiceResult.Ok).data
        assertEquals("当日完成项不得进当日昨日区", 0,
            sameDay.previousTasks.count { it.id == "t-walk-01" })

        val nextDay = (repo.getReport("daily", "physical", "2026-12-11") as ServiceResult.Ok).data
        assertEquals("次日应出现且仅一次", 1,
            nextDay.previousTasks.count { it.id == "t-walk-01" })

        val thirdDay = (repo.getReport("daily", "physical", "2026-12-12") as ServiceResult.Ok).data
        assertEquals("再往后不再出现", 0,
            thirdDay.previousTasks.count { it.id == "t-walk-01" })
    }

    @Test
    fun confirmTask_isIdempotentByEventId() = runBlocking {
        val repo = DemoRepository()
        val first = (repo.confirmTask("t-walk-01", "evt-x", "completed", "2026-12-10") as ServiceResult.Ok).data
        val second = (repo.confirmTask("t-walk-01", "evt-x", "completed", "2026-12-10") as ServiceResult.Ok).data
        assertEquals("同一 event_id 重复确认只记一次", first.confirmedOn, second.confirmedOn)
        val tasks = (repo.getTasks() as ServiceResult.Ok).data
        assertEquals("任务不得重复插入", 1, tasks.count { it.id == "t-walk-01" })
    }

    @Test
    fun report_periodRangeFollowsCalendar() = runBlocking {
        val repo = DemoRepository()
        val monthly = (repo.getReport("monthly", "physical", "2026-12-11") as ServiceResult.Ok).data
        assertEquals("2026-12-01", monthly.startDate)
        assertEquals("2026-12-31", monthly.endDate)

        val yearly = (repo.getReport("yearly", "physical", "2026-12-11") as ServiceResult.Ok).data
        assertEquals("2026-01-01", yearly.startDate)
        assertEquals("2026-12-31", yearly.endDate)

        // 2 月按真实天数收口，不写死 31
        val feb = Clock.periodRange("monthly", "2026-02-10")
        assertEquals("2026-02-01", feb.first)
        assertEquals("2026-02-28", feb.second)
    }

    // ---------------- 记忆 / 穿戴 ----------------

    @Test
    fun memory_deleteAndRestore_areScopedToAccount() = runBlocking {
        val repo = DemoRepository()
        val owner = SessionStore.DEMO_USER_ID
        val before = (repo.getMemories(owner) as ServiceResult.Ok).data
        assertTrue(before.isNotEmpty())

        repo.deleteMemory(owner, "mem-1")
        val afterDelete = (repo.getMemories(owner) as ServiceResult.Ok).data
        assertEquals("删除项进入回收站", 1, afterDelete.count { it.deletedAt != null })
        assertEquals(before.size - 1, afterDelete.count { it.deletedAt == null })

        repo.restoreMemory(owner, "mem-1")
        assertEquals(before.size, (repo.getMemories(owner) as ServiceResult.Ok).data.count { it.deletedAt == null })

        assertTrue("换账号不应看到别人的记忆",
            (repo.getMemories("someone-else") as ServiceResult.Ok).data.isEmpty())
    }

    @Test
    fun wearable_permissionStatesAreTraceable() = runBlocking {
        val repo = DemoRepository()
        listOf("not_requested", "granted", "denied", "revoked").forEach { state ->
            val w = (repo.setWearablePermission(A, state) as ServiceResult.Ok).data
            assertEquals(state, w.permissionState)
            if (state == "granted") {
                assertEquals("授权后来源应为手环", "band", w.source)
            } else {
                assertEquals("未授权应退回示例来源", "demo", w.source)
            }
        }
    }

    // ---------------- 真实网络：线程 / 失败 / 认证 ----------------

    private var server: StubServer? = null
    private var baseUrl: String = ""

    @Before
    fun startServer() {
        val s = StubServer()
        s.route("/v1/session") {
            200 to """{"user_id":"u-42","display_name":"小 mori","token":"tok-abc","onboarding_complete":true}"""
        }
        s.route("/v1/account") { headers ->
            if (headers["authorization"] == "Bearer tok-abc") {
                200 to """{"user_id":"u-42","display_name":"小 mori","onboarding_complete":true}"""
            } else {
                401 to """{"error":{"message":"unauthorized"}}"""
            }
        }
        s.route("/v1/onboarding") {
            200 to """{"draft":{"id":"draft-1","status":"draft"}}"""
        }
        s.route("/v1/diaries/draft-1") { headers ->
            if (headers["authorization"] == "Bearer tok-abc") {
                200 to """{"id":"draft-1","status":"confirmed"}"""
            } else {
                401 to """{"error":{"message":"unauthorized"}}"""
            }
        }
        s.route("/v1/reports/daily") {
            200 to """{"period":"daily","scope":"physical","start_date":"2026-12-11","end_date":"2026-12-11",
                "sections":[{"id":"metrics","title":"基础生理状况","rows":[{"label":"睡眠","value":"7h","source":"wearable"},{"label":"血氧","value":null,"source":"wearable"}]}],
                "tasks":[],"previous_tasks":[],"has_demo_data":false}"""
        }
        server = s
        baseUrl = s.baseUrl
    }

    @After
    fun stopServer() {
        server?.close()
        server = null
    }

    @Test
    fun onboardingDraftResponseKeepsTheCreatedAccount() = runBlocking {
        val repo = ApiRepository(baseUrl)
        val created = repo.createSession("小 mori", "Asia/Shanghai") as ServiceResult.Ok
        val onboarded = repo.completeOnboarding("小 mori", false, "第一章") as ServiceResult.Ok
        assertEquals(created.data.userId, onboarded.data.userId)
        assertEquals(created.data.token, onboarded.data.token)
        assertTrue(onboarded.data.onboardingComplete)
    }

    @Test
    fun missingDiaryIdCannotDropTheAnswers() = runBlocking {
        server!!.route("/v1/onboarding") { 200 to """{"ok":true}""" }
        val repo = ApiRepository(baseUrl)
        repo.createSession("mori", "Asia/Shanghai")
        assertTrue(repo.completeOnboarding("mori", false, "第一章") is ServiceResult.Err)
    }

    @Test
    fun onboardingDoesNotHideDiarySaveFailure() = runBlocking {
        server!!.route("/v1/diaries/draft-1") { 500 to """{"error":{"message":"save failed"}}""" }
        val repo = ApiRepository(baseUrl)
        repo.createSession("mori", "Asia/Shanghai")
        assertTrue(repo.completeOnboarding("mori", false, "第一章") is ServiceResult.Err)
    }

    @Test
    fun api_networkRunsOffCallerThread() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok-abc")
        val seen = mutableListOf<String>()
        repo.threadProbe = { seen += it }
        val callerThread = Thread.currentThread().name

        val r = repo.getReport("daily", "physical", "2026-12-11")
        assertTrue("报告应解析成功", r is ServiceResult.Ok)
        assertEquals("应恰好发起一次网络 I/O", 1, seen.size)
        assertNotEquals("网络 I/O 不得在调用线程（主线程）执行", callerThread, seen.first())
        assertTrue("应在 Dispatchers.IO 工作线程，实际=${seen.first()}", seen.first().startsWith("DefaultDispatcher"))
    }

    @Test
    fun api_jsonNullBecomesMissingValue_notLiteralNull() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok-abc")
        val r = repo.getReport("daily", "physical", "2026-12-11")
        assertTrue(r is ServiceResult.Ok)
        val rows = (r as ServiceResult.Ok).data.sections.first().rows
        assertEquals("7h", rows[0].value)
        assertEquals("JSON null 应解析为缺失值，而不是字符串 null", null, rows[1].value)
    }

    @Test
    fun api_httpError_returnsErrWithoutDemoFallback() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok-abc")
        // /v1/chat/physical 未注册 → HttpServer 返回 404；必须得到 Err，不能拿演示消息顶替
        val r = repo.getChat("u-42", "physical")
        assertTrue("服务端错误必须返回 Err", r is ServiceResult.Err)
        assertEquals(ServiceResult.Err.Kind.HTTP, (r as ServiceResult.Err).kind)
    }

    @Test
    fun api_unreachableService_returnsOfflineErr() = runBlocking {
        val port = ServerSocket(0).use { it.localPort } // 当前无人监听的端口
        val repo = ApiRepository("http://127.0.0.1:$port", "tok-abc")
        val r = repo.ping()
        assertTrue("断网/服务未启动必须返回 Err", r is ServiceResult.Err)
        assertEquals(ServiceResult.Err.Kind.OFFLINE, (r as ServiceResult.Err).kind)
    }

    @Test
    fun api_sessionTokenIsPersistedAndUsedAsBearer() = runBlocking {
        val repo = ApiRepository(baseUrl, "")
        assertTrue("无 token 时 getAccount 应直接报认证错误", repo.getAccount() is ServiceResult.Err)

        val created = repo.createSession("小 mori", "Asia/Shanghai")
        assertTrue("createSession 失败：${(created as? ServiceResult.Err)?.message}", created is ServiceResult.Ok)
        assertEquals("tok-abc", (created as ServiceResult.Ok).data.token)
        assertTrue("createSession 后应持有 token", repo.hasToken())

        val account = repo.getAccount()
        assertTrue("带 Bearer 的账号请求应成功", account is ServiceResult.Ok)
        assertEquals("u-42", (account as ServiceResult.Ok).data.userId)
    }

    @Test
    fun api_readsMemoryListAndRecycleBinWithTheirOwnIdentifiers() = runBlocking {
        server!!.route("/v1/memories") {
            200 to """[{"kind":"diary","ref_id":"diary-1","label":"我的记忆"}]"""
        }
        server!!.route("/v1/memories/recycle") {
            200 to """{"items":[{"id":"recycle-1","kind":"diary","ref_id":"diary-2","label":"已删除","deleted_at":"2026-12-11"}]}"""
        }
        val repo = ApiRepository(baseUrl, "tok-abc")
        val memories = repo.getMemories("u-42").getOrNull()!!
        assertEquals(listOf("diary-1", "recycle-1"), memories.map { it.id })
        assertEquals("我的记忆", memories.first().content)
        assertEquals("2026-12-11", memories.last().deletedAt)
    }

    @Test
    fun api_pauseAndGenerateWatchTurnUseServerEndpoints() = runBlocking {
        server!!.route("/v1/chat/watch/pause") { 200 to """{"paused":false}""" }
        server!!.route("/v1/chat/watch/turn") {
            200 to """{"messages":[{"id":"turn-1","speaker":"physical","text":"已生成"}]}"""
        }
        val repo = ApiRepository(baseUrl, "tok-abc")
        assertEquals(false, repo.setWatchPaused("u-42", false).getOrNull())
        val round = repo.sendTurn("u-42", "watch", null, "news").getOrNull()!!
        assertEquals("已生成", round.single().text)
    }

}

/**
 * 最小 HTTP 桩：只用 java.net，避免依赖 com.sun.net.httpserver（Android 单测类路径里没有）。
 * 按**字节**读取请求头与请求体——中文 UTF-8 的字节数大于字符数，按字符读会读不干净、
 * 导致服务端提前关闭连接，客户端收到 SocketException。
 */
private class StubServer {
    private val socket = ServerSocket(0, 50, InetAddress.getLoopbackAddress())
    private val routes = ConcurrentHashMap<String, (Map<String, String>) -> Pair<Int, String>>()
    val baseUrl = "http://127.0.0.1:${socket.localPort}"

    private val worker = Thread {
        while (!socket.isClosed) {
            try {
                socket.accept().use { client ->
                    client.soTimeout = 5000
                    val input = client.getInputStream()
                    val headerBytes = java.io.ByteArrayOutputStream()
                    var tail = 0
                    while (true) {
                        val b = input.read()
                        if (b < 0) break
                        headerBytes.write(b)
                        tail = (tail shl 8) or b
                        if (tail == 0x0D0A0D0A) break // \r\n\r\n
                    }
                    val headerText = headerBytes.toString("UTF-8")
                    val lines = headerText.split("\r\n")
                    val requestLine = lines.firstOrNull() ?: ""
                    val headers = mutableMapOf<String, String>()
                    lines.drop(1).forEach { line ->
                        val i = line.indexOf(':')
                        if (i > 0) headers[line.substring(0, i).trim().lowercase()] = line.substring(i + 1).trim()
                    }
                    // 按字节把请求体读干净，再回响应
                    var remaining = headers["content-length"]?.toIntOrNull() ?: 0
                    val buf = ByteArray(4096)
                    while (remaining > 0) {
                        val n = input.read(buf, 0, minOf(buf.size, remaining))
                        if (n < 0) break
                        remaining -= n
                    }
                    val path = requestLine.split(" ").getOrNull(1)?.substringBefore('?') ?: "/"
                    val (code, body) = routes[path]?.invoke(headers)
                        ?: (404 to """{"error":{"message":"not found"}}""")
                    val bytes = body.trimIndent().toByteArray(Charsets.UTF_8)
                    client.getOutputStream().apply {
                        write(("HTTP/1.1 $code OK\r\nContent-Type: application/json; charset=utf-8\r\n" +
                            "Content-Length: ${bytes.size}\r\nConnection: close\r\n\r\n").toByteArray(Charsets.UTF_8))
                        write(bytes)
                        flush()
                    }
                }
            } catch (_: Exception) {
                // 关闭或超时都忽略，循环继续
            }
        }
    }.apply { isDaemon = true; start() }

    fun route(path: String, handler: (Map<String, String>) -> Pair<Int, String>) {
        routes[path] = handler
    }

    fun close() {
        runCatching { socket.close() }
    }
}
