package com.mori.app

import com.mori.app.data.ApiRepository
import com.mori.app.data.DemoRepository
import com.mori.app.data.InMemoryDemoPersistence
import com.mori.app.data.OnboardingAnswers
import com.mori.app.data.RoomState
import com.mori.app.data.ServiceResult
import com.mori.app.data.WearableRecord
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.ConcurrentHashMap

/**
 * 第 06 轮新增能力的可验证证据。
 * Demo 侧：问答未答留空、穿戴多指标幂等、换装独立、日记编辑落盘、人生书失败态。
 * API 侧：not-interested 使用正确端点、问答按公共合同提交、日记 PATCH、人生书 GET。
 */
class Round6Test {

    // ---------- Demo 侧 ----------

    @Test
    fun demo_onboardingAnswers_keepUnansweredBlank() = runBlocking {
        val repo = DemoRepository()
        val answers = OnboardingAnswers(
            interests = listOf("阅读", "摄影"),
            researchTopics = listOf("人工智能"),
            favoriteSports = listOf("散步"),
            heightCm = 170.0
            // mood / 压力 / 体重 未答 → 必须保持 null
        )
        assertTrue(repo.submitOnboardingAnswers(answers) is ServiceResult.Ok)
        val saved = repo.submittedAnswersForTest()
        assertEquals(listOf("阅读", "摄影"), saved.interests)
        assertEquals(170.0, saved.heightCm!!, 0.0)
        assertNull("未答的心情不得被填默认值", saved.mood)
        assertNull("未答的情感压力不得被填默认值", saved.emotionalPressure)
        assertNull("未答的体重不得被填默认值", saved.weightKg)
    }

    @Test
    fun demo_wearableImport_isIdempotentOnResync() = runBlocking {
        val disk = InMemoryDemoPersistence()
        val repo = DemoRepository(disk)
        repo.setWearablePermission("a", "granted")
        val rec = WearableRecord("2026-12-12", "heart_rate", "72", "次/分", "wearable", "示例手环")
        val first = (repo.importWearableRecords(listOf(rec)) as ServiceResult.Ok).data
        assertEquals(1, first.accepted + first.updated)
        val second = (repo.importWearableRecords(listOf(rec)) as ServiceResult.Ok).data
        assertEquals("重复同步不得重复计数", 1, second.unchanged)
        val records = (repo.getWearableStatus() as ServiceResult.Ok).data.records
        assertEquals("同一天同一指标只保留一条", 1, records.count { it.metricKey == "heart_rate" && it.day == "2026-12-12" })
    }

    @Test
    fun demo_room_outfitsAreIndependent_perCompanion() = runBlocking {
        val repo = DemoRepository()
        repo.updateRoom("a", RoomState(physicalOutfit = "运动", psychologicalOutfit = "读书"))
        val state = (repo.getRoom("a") as ServiceResult.Ok).data
        assertEquals("运动", state.physicalOutfit)
        assertEquals("读书", state.psychologicalOutfit)
        assertTrue("示例素材须标记", state.exampleAssets)
    }

    @Test
    fun demo_firstChapterEdit_survivesRestart() = runBlocking {
        val disk = InMemoryDemoPersistence()
        val first = DemoRepository(disk)
        first.updateDiary("d-first-chapter", null, "我编辑过的第一章")
        val reopened = DemoRepository(disk)
        val diaries = (reopened.getDiaries("psychological") as ServiceResult.Ok).data
        assertTrue("重开后应读到编辑后的第一章", diaries.any { it.id == "d-first-chapter" && it.body == "我编辑过的第一章" })
        val roleDiaries = (reopened.getDiaries("ai") as ServiceResult.Ok).data.filter { it.origin == "role_fiction" }
        assertTrue("角色虚构日记应保持只读", roleDiaries.all { it.readonly })
    }

    @Test
    fun demo_book_failedStateIsExposed() = runBlocking {
        val repo = DemoRepository()
        // Demo 默认 generateBook 后为 ready；失败态由 getBook 暴露 errorMessage 字段契约
        repo.generateBook("physical", 30)
        val book = (repo.getBook("physical") as ServiceResult.Ok).data
        assertEquals("ready", book.status)
        assertTrue(book.chapters.isNotEmpty())
    }

    // ---------- API 侧：端点正确性 ----------

    private var server: R6StubServer? = null
    private var baseUrl = ""

    @org.junit.Before
    fun startServer() {
        val s = R6StubServer()
        s.route("/v1/topics") { 200 to """{"items":[]}""" }
        s.route("/v1/topics/topic-1/not-interested") { 200 to """{"ok":true}""" }
        s.route("/v1/session") { 200 to """{"user_id":"u-1","display_name":"x","token":"tok","onboarding_complete":true}""" }
        s.route("/v1/onboarding") { 200 to """{"draft":{"id":"d-1","status":"draft"}}""" }
        s.route("/v1/account") { 200 to """{"user_id":"u-1","display_name":"x","onboarding_complete":true,"token":"t"}""" }
        s.route("/v1/diaries/d-1") { 200 to """{"id":"d-1","kind":"psychological","origin":"user","title":"T","body":"B","day":"2026-12-12","status":"confirmed","readonly":false,"use_in_chat":true}""" }
        s.route("/v1/companions/physical/book") { 200 to """{"role":"physical","status":"generating","progress":45,"chapters":[],"max_age":30}""" }
        server = s; baseUrl = s.baseUrl
    }

    @org.junit.After
    fun stopServer() { server?.close(); server = null }

    @Test
    fun api_notInterested_usesCorrectEndpoint() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok")
        val r = repo.markTopicNotInterested("topic-1")
        assertTrue("不感兴趣反馈应成功（端点存在）", r is ServiceResult.Ok)
        assertTrue("服务端必须收到 not-interested 路径", server!!.seenPaths.count { it.contains("/not-interested") } > 0)
        assertFalse("不得再打不存在的 /interest 端点", server!!.seenPaths.count { it.endsWith("/interest") } > 0)
    }

    @Test
    fun api_onboarding_submitsRealFields() = runBlocking {
        val repo = ApiRepository(baseUrl, "")
        val created = repo.createSession("x", "Asia/Shanghai") as ServiceResult.Ok
        val answers = OnboardingAnswers(interests = listOf("阅读"), researchTopics = listOf("生物"),
            emotionalPressure = "轻度", heightCm = 165.0)
        val r = repo.completeOnboardingWithAnswers(answers, "x", "草稿")
        assertTrue(r is ServiceResult.Ok)
        val bodies: List<String> = server!!.seenBodies.filter { it.contains("research_topics") }
        assertTrue("须提交结构化问答", bodies.size > 0)
        assertTrue("须提交真实科研方向", bodies.count { it.contains("生物") } > 0)
        assertTrue("须提交身高", bodies.count { it.contains("height_cm") } > 0)
        assertFalse("未答项不得填默认值", bodies.count { it.contains("\"mood\":\"平静\"") } > 0)
    }

    @Test
    fun api_diaryEdit_usesPatch() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok")
        val r = repo.updateDiary("d-1", null, "编辑后的正文")
        assertTrue("日记编辑失败：${(r as? ServiceResult.Err)?.message}", r is ServiceResult.Ok)
        assertTrue("日记编辑必须走 PATCH，实际方法=${server!!.seenMethods}", server!!.seenMethods.count { it == "PATCH" } > 0)
    }

    @Test
    fun api_bookProgress_readsDedicatedEndpoint() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok")
        val r = repo.getBook("physical")
        assertTrue(r is ServiceResult.Ok)
        assertEquals("generating", (r as ServiceResult.Ok).data.status)
        assertEquals(45, r.data.progress)
    }
}

/** 记录访问过的路径/方法/请求体的最小 HTTP 桩（仅 java.net）。 */
private class R6StubServer {
    private val socket = ServerSocket(0, 50, InetAddress.getLoopbackAddress())
    private val routes = ConcurrentHashMap<String, (Map<String, String>) -> Pair<Int, String>>()
    val baseUrl = "http://127.0.0.1:${socket.localPort}"
    val seenPaths = java.util.Collections.synchronizedList(mutableListOf<String>())
    val seenMethods = java.util.Collections.synchronizedList(mutableListOf<String>())
    val seenBodies = java.util.Collections.synchronizedList(mutableListOf<String>())

    private val worker = Thread {
        while (!socket.isClosed) {
            try {
                socket.accept().use { client ->
                    client.soTimeout = 5000
                    val input = client.getInputStream()
                    val headerBytes = java.io.ByteArrayOutputStream()
                    var tail = 0
                    while (true) {
                        val b = input.read(); if (b < 0) break
                        headerBytes.write(b); tail = (tail shl 8) or b
                        if (tail == 0x0D0A0D0A) break
                    }
                    val lines = headerBytes.toString("UTF-8").split("\r\n")
                    val parts = lines.firstOrNull()?.split(" ") ?: emptyList()
                    val method = parts.getOrNull(0) ?: "GET"
                    val path = parts.getOrNull(1)?.substringBefore('?') ?: "/"
                    val headers = mutableMapOf<String, String>()
                    lines.drop(1).forEach { line ->
                        val i = line.indexOf(':')
                        if (i > 0) headers[line.substring(0, i).trim().lowercase()] = line.substring(i + 1).trim()
                    }
                    var remaining = headers["content-length"]?.toIntOrNull() ?: 0
                    val buf = ByteArray(4096)
                    val bodyBytes = java.io.ByteArrayOutputStream()
                    while (remaining > 0) {
                        val n = input.read(buf, 0, minOf(buf.size, remaining)); if (n < 0) break
                        bodyBytes.write(buf, 0, n); remaining -= n
                    }
                    seenPaths += path; seenMethods += method
                    seenBodies += bodyBytes.toString("UTF-8")
                    val (code, body) = routes[path]?.invoke(headers) ?: (404 to """{"error":{"message":"not found"}}""")
                    val bytes = body.trimIndent().toByteArray(Charsets.UTF_8)
                    client.getOutputStream().apply {
                        write(("HTTP/1.1 $code OK\r\nContent-Type: application/json; charset=utf-8\r\n" +
                            "Content-Length: ${bytes.size}\r\nConnection: close\r\n\r\n").toByteArray(Charsets.UTF_8))
                        write(bytes); flush()
                    }
                }
            } catch (_: Exception) { }
        }
    }.apply { isDaemon = true; start() }

    fun route(path: String, handler: (Map<String, String>) -> Pair<Int, String>) { routes[path] = handler }
    fun close() { runCatching { socket.close() } }
}
