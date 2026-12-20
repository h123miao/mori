package com.mori.app

import com.mori.app.data.ApiRepository
import com.mori.app.data.ChatImage
import com.mori.app.data.OnboardingAnswers
import com.mori.app.data.ServiceResult
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket
import java.util.Collections.synchronizedList
import java.util.concurrent.ConcurrentHashMap

/**
 * 第九轮分工 01 客户端证据（R9-01 首章回写、R9-04 语音确认/餐照分析）。
 * 用最小 TCP HTTP 桩验证路径、方法与请求体；桩不是真实业务服务。
 */
class Round9Test {

    private var server: R9StubServer? = null
    private var baseUrl = ""

    @org.junit.Before
    fun startServer() {
        val s = R9StubServer()
        s.route("/v1/voice/transcript/confirm") { _, body ->
            200 to """{"message":{"id":"m-u","speaker":"user","text":"修订稿","created_at":"x"},"messages":[{"id":"m-u","speaker":"user","text":"修订稿","created_at":"x"},{"id":"m-r","speaker":"psychological","text":"小栖：我听到你说修订稿","created_at":"x"}],"mode_used":"mock","state":"confirmed"}"""
        }
        s.route("/v1/meals/analyze") { _, _ ->
            200 to """{"ingredients":["米饭（示例候选）"],"portion":null,"portion_known":false,"estimate_range_kcal":null,"note":"本地 mock：示例候选","mode_used":"mock","example":true}"""
        }
        s.route("/v1/session") { _, _ -> 200 to """{"user_id":"u-9","display_name":"x","token":"tok","onboarding_complete":true}""" }
        s.route("/v1/account") { _, _ -> 200 to """{"user_id":"u-9","display_name":"x","onboarding_complete":true,"token":"t"}""" }
        s.route("/v1/onboarding") { _, _ -> 200 to """{"draft":{"id":"d-9","kind":"psychological","origin":"user","title":"第一章","body":"旧稿","day":"2026-12-13","status":"draft","readonly":false,"use_in_chat":false}}""" }
        s.route("/v1/diaries/d-9") { _, _ -> 200 to """{"id":"d-9","kind":"psychological","origin":"user","title":"第一章","body":"编辑后的正文","day":"2026-12-13","status":"confirmed","readonly":false,"use_in_chat":false}""" }
        server = s; baseUrl = s.baseUrl
    }

    @org.junit.After
    fun stopServer() { server?.close(); server = null }

    @Test
    fun api_confirmVoiceTranscript_postsEditedTextAndReadsModelReply() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok")
        val r = repo.confirmVoiceTranscript("u-9", "psychological", "tr-1", "req-1", "我把转写改过了")
        assertTrue("确认接口应成功：${(r as? ServiceResult.Err)?.message}", r is ServiceResult.Ok)
        val bodies = server!!.seenBodies.filter { it.contains("transcript_id") }
        assertTrue("必须提交 transcript_id", bodies.count { it.contains("tr-1") } > 0)
        assertTrue("必须提交修订稿而非原始转写", bodies.count { it.contains("我把转写改过了") } > 0)
        assertTrue("必须提交 request_id 保证幂等", bodies.count { it.contains("req-1") } > 0)
        assertTrue("必须调用确认端点", server!!.seenPaths.count { it == "/v1/voice/transcript/confirm" } > 0)
        val msgs = (r as ServiceResult.Ok).data
        assertTrue("须返回搭子回复", msgs.any { it.speaker == "psychological" })
    }

    @Test
    fun api_analyzeMeal_usesEndpointAndReadsExampleMarker() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok")
        val r = repo.analyzeMeal(ChatImage("dGVzdA==", "image/jpeg"), null, "physical")
        assertTrue("餐照分析应成功：${(r as? ServiceResult.Err)?.message}", r is ServiceResult.Ok)
        assertTrue("必须调用餐照分析端点", server!!.seenPaths.count { it == "/v1/meals/analyze" } > 0)
        val a = (r as ServiceResult.Ok).data
        assertTrue("示例结果须标记", a.example)
        assertTrue("须返回食材候选", a.ingredients.isNotEmpty())
        assertFalse("未补份量不应有确定范围", a.portionKnown)
    }

    @Test
    fun welcomeProfileIsNeverInTheSessionOrDiaryRequests() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok")
        repo.createSession("x", "Asia/Shanghai")
        val answers = OnboardingAnswers(localBirthday = "2001-10-10", localGender = "女", interests = listOf("写作"))
        val saved = repo.completeOnboardingWithAnswers(answers, "x", "写作")
        assertTrue(saved is ServiceResult.Ok)
        val bodies = server!!.seenBodies.joinToString()
        assertTrue(bodies.contains("写作"))
        assertFalse(bodies.contains("女") || bodies.contains("2001-10-10"))
    }

    @Test
    fun api_onboarding_patchesEditedFirstChapterBack() = runBlocking {
        val repo = ApiRepository(baseUrl, "tok")
        repo.createSession("x", "Asia/Shanghai")
        val r = repo.completeOnboardingWithAnswers(OnboardingAnswers(interests = listOf("阅读")), "x", "用户编辑后的第一章")
        assertTrue(r is ServiceResult.Ok)
        assertTrue("首章须经 PATCH 回写", server!!.seenMethods.count { it == "PATCH" } > 0)
        val patchBodies = server!!.seenBodies.filter { it.contains("\"body\"") }
        assertTrue("PATCH 须带编辑稿正文", patchBodies.count { it.contains("用户编辑后的第一章") } > 0)
    }
}

/** 记录路径/方法/请求体的最小 HTTP 桩（仅 java.net），handler 额外拿到 body。 */
private class R9StubServer {
    private val socket = ServerSocket(0, 50, InetAddress.getLoopbackAddress())
    private val routes = ConcurrentHashMap<String, (Map<String, String>, String) -> Pair<Int, String>>()
    val baseUrl = "http://127.0.0.1:${socket.localPort}"
    val seenPaths = synchronizedList(mutableListOf<String>())
    val seenMethods = synchronizedList(mutableListOf<String>())
    val seenBodies = synchronizedList(mutableListOf<String>())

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
                    val body = bodyBytes.toString("UTF-8")
                    seenPaths += path; seenMethods += method; seenBodies += body
                    val (code, resp) = routes[path]?.invoke(headers, body) ?: (404 to """{"error":{"message":"not found"}}""")
                    val bytes = resp.trimIndent().toByteArray(Charsets.UTF_8)
                    client.getOutputStream().apply {
                        write(("HTTP/1.1 $code OK\r\nContent-Type: application/json; charset=utf-8\r\n" +
                            "Content-Length: ${bytes.size}\r\nConnection: close\r\n\r\n").toByteArray(Charsets.UTF_8))
                        write(bytes); flush()
                    }
                }
            } catch (_: Exception) { }
        }
    }.apply { isDaemon = true; start() }

    fun route(path: String, handler: (Map<String, String>, String) -> Pair<Int, String>) { routes[path] = handler }
    fun close() { runCatching { socket.close() } }
}
