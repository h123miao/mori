package com.mori.app.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.BookJob
import com.mori.app.data.Companion
import com.mori.app.data.DiaryEntry
import com.mori.app.data.MoriRepository
import com.mori.app.data.RoomState
import com.mori.app.data.ServiceResult
import com.mori.app.data.WatchRoom
import com.mori.app.ui.components.DemoBadge
import com.mori.app.ui.components.SectionTitle
import com.mori.app.ui.components.SourceTag
import com.mori.app.ui.theme.Cream
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.Ink
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MintText
import com.mori.app.ui.theme.MutedInk
import com.mori.app.ui.theme.PaleGreen
import com.mori.app.ui.theme.PaleOrange
import com.mori.app.ui.theme.WarmOrange
import kotlinx.coroutines.launch

@Composable
fun ExploreScreen(repo: MoriRepository) {
    var keywords by remember { mutableStateOf("") }
    var provider by remember { mutableStateOf("mock") }
    var modelRole by remember { mutableStateOf("physical") }
    var modelText by remember { mutableStateOf("") }
    var apiKey by remember { mutableStateOf("") }
    var testResult by remember { mutableStateOf("尚未测试") }
    var companions by remember { mutableStateOf(emptyList<Companion>()) }
    // 第 07 轮：按角色维护可追踪人生书任务；只有摘要/进度，不含正文。
    var bookJobs by remember { mutableStateOf(emptyMap<String, BookJob>()) }
    var bookBusy by remember { mutableStateOf("") }
    // 第 08 轮：角色卡编辑（角色名/年龄/关键词），年龄即生成目标末龄。
    var editingCard by remember { mutableStateOf<String?>(null) }
    var cardName by remember { mutableStateOf("") }
    var cardAge by remember { mutableStateOf("") }
    var cardKeywords by remember { mutableStateOf("") }
    var cardHint by remember { mutableStateOf<String?>(null) }
    // 逐龄摘要展开：默认看前 6 条，点开后可见第 7 岁直至末龄。
    var expandedBook by remember { mutableStateOf<String?>(null) }
    val coroutineScope = rememberCoroutineScope()

    suspend fun refreshBookJobs() {
        listOf("physical", "psychological").forEach { role ->
            when (val b = repo.bookProgress(role)) {
                is ServiceResult.Ok -> bookJobs = bookJobs + (role to b.data)
                else -> {}
            }
        }
    }

    LaunchedEffect(Unit) {
        when (val r = repo.getCompanions()) { is ServiceResult.Ok -> companions = r.data; else -> {} }
        // 第 07 轮：改用 GET /v1/companions/{role}/book/progress 读取进度与逐龄摘要。
        refreshBookJobs()
    }

    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(20.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("探索", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Ink)
        Spacer(Modifier.height(18.dp))

        SectionTitle("两本人生书 · 逐龄摘要与进度")
        Spacer(Modifier.height(6.dp))
        Text("探索 → 人生卡 → 生成 → 逐龄查看 → 继续生成；断点从未完成章恢复，重复开始复用当前任务。",
            fontSize = 11.sp, color = MutedInk)
        Spacer(Modifier.height(10.dp))
        companions.forEach { c ->
            val accent = if (c.role == "physical") DeepGreen else WarmOrange
            val bg = if (c.role == "physical") PaleGreen else PaleOrange
            val job = bookJobs[c.role]
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(bg).padding(16.dp)) {
                Text("${c.name} · ${c.age} 岁 · ${c.role}", fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = accent)
                Spacer(Modifier.height(4.dp))
                Text(c.keywords.joinToString(" · ").ifBlank { "（未设置关键词）" }, fontSize = 12.sp, color = MutedInk)
                Spacer(Modifier.height(8.dp))

                // 第 08 轮：编辑角色卡（保存后年龄用于生成，不再固定 30 岁）。
                if (editingCard == c.role) {
                    OutlinedTextField(value = cardName, onValueChange = { cardName = it },
                        modifier = Modifier.fillMaxWidth(), singleLine = true, label = { Text("角色名") })
                    Spacer(Modifier.height(6.dp))
                    OutlinedTextField(value = cardAge, onValueChange = { cardAge = it },
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                        label = { Text("年龄（生成末龄，1-120）") })
                    Spacer(Modifier.height(6.dp))
                    OutlinedTextField(value = cardKeywords, onValueChange = { cardKeywords = it },
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                        label = { Text("关键词（逗号分隔）") })
                    Spacer(Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("保存", fontSize = 12.sp, color = DeepGreen, modifier = Modifier.clickable {
                            val age = cardAge.toIntOrNull()
                            if (cardName.isBlank() || age == null || age !in 1..120) {
                                cardHint = "请填写角色名与 1-120 的年龄"
                            } else {
                                val kws = cardKeywords.split("，", ",").map { it.trim() }.filter { it.isNotBlank() }
                                coroutineScope.launch {
                                    cardHint = when (val r = repo.updateCompanion(c.role, cardName.trim(), age, kws)) {
                                        is ServiceResult.Ok -> {
                                            val idx = companions.indexOfFirst { it.role == c.role }
                                            if (idx >= 0) companions = companions.toMutableList().also { it[idx] = r.data }.toList()
                                            editingCard = null
                                            "角色卡已保存：${r.data.name} · ${r.data.age} 岁"
                                        }
                                        is ServiceResult.Err -> "保存失败：${r.message}"
                                    }
                                }
                            }
                        })
                        Text("取消", fontSize = 12.sp, color = MutedInk,
                            modifier = Modifier.clickable { editingCard = null; cardHint = null })
                    }
                    cardHint?.let { Spacer(Modifier.height(4.dp)); Text(it, fontSize = 10.sp, color = WarmOrange) }
                }

                when {
                    job == null || job.status == "empty" -> Text("人生书：尚未生成", fontSize = 12.sp, color = MutedInk)
                    else -> {
                        Text("人生书：${job.status}　进度 ${job.progress}%（${job.totalChars}/${job.targetChars} 字）",
                            fontSize = 12.sp, color = accent)
                        Spacer(Modifier.height(4.dp))
                        Box(Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp))
                            .background(CreamCard)) {
                            Box(Modifier.fillMaxWidth(job.progress / 100f).height(6.dp)
                                .clip(RoundedCornerShape(3.dp)).background(accent))
                        }
                        Spacer(Modifier.height(4.dp))
                        Text("下一个断点：${job.nextAge} 岁 / 共 ${job.maxAge} 岁", fontSize = 11.sp, color = MutedInk)
                        // 第 08 轮：逐龄摘要可查看第 7 岁直至末龄；App 只展示摘要，正文留在书稿内部。
                        val summaries = job.chapters.filter { it.summary.isNotBlank() }
                        val shown = if (expandedBook == c.role) summaries else summaries.take(6)
                        shown.forEach { ch ->
                            Text("· ${ch.age} 岁《${ch.title}》：${ch.summary}", fontSize = 11.sp, color = MutedInk)
                        }
                        if (summaries.size > 6) {
                            val expandLabel = if (expandedBook == c.role) "收起逐龄摘要" else "查看第 7 岁起全部摘要（共 ${summaries.size} 条）"
                            Text(expandLabel, fontSize = 11.sp, color = DeepGreen,
                                modifier = Modifier.clickable {
                                    expandedBook = if (expandedBook == c.role) null else c.role
                                })
                        }
                        // 已完成书显示可阅读状态（可阅读 = 逐龄摘要全部可见，正文不进入 App）。
                        if (job.status == "ready") {
                            Spacer(Modifier.height(4.dp))
                            Text("可阅读 · 共 ${job.maxAge} 岁逐龄梗概（正文仅在角色书稿内）",
                                fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = accent)
                        }
                        job.notice?.let {
                            Spacer(Modifier.height(2.dp)); Text(it, fontSize = 10.sp, color = WarmOrange)
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = {
                        coroutineScope.launch {
                            bookBusy = c.role
                            val r = if (job == null || job.status == "empty")
                                repo.bookStart(c.role, c.age.coerceIn(1, 120), 60000)
                            else repo.bookContinue(c.role, 1)
                            when (r) {
                                is ServiceResult.Ok -> {
                                    bookJobs = bookJobs + (c.role to r.data)
                                    testResult = "人生书已更新：${c.name}（以 ${c.age} 岁生成，${r.data.status}，断点 ${r.data.nextAge} 岁）"
                                }
                                is ServiceResult.Err -> testResult = "人生书失败：${r.message}"
                            }
                            bookBusy = ""
                        }
                    }, Modifier.height(36.dp), enabled = bookBusy.isEmpty() && job?.status != "ready",
                        colors = ButtonDefaults.buttonColors(containerColor = accent),
                        shape = RoundedCornerShape(10.dp)) {
                        val label = when {
                            bookBusy == c.role -> "处理中…"
                            job?.status == "ready" -> "生成完成"
                            job?.canContinue == true -> "继续生成"
                            else -> "开始生成"
                        }
                        Text(label, fontSize = 12.sp)
                    }
                    OutlinedButton(onClick = {
                        editingCard = c.role
                        cardName = c.name; cardAge = c.age.toString()
                        cardKeywords = c.keywords.joinToString("，"); cardHint = null
                    }, Modifier.height(36.dp), enabled = bookBusy.isEmpty(),
                        shape = RoundedCornerShape(10.dp)) { Text("编辑角色卡", fontSize = 12.sp) }
                    OutlinedButton(onClick = {
                        coroutineScope.launch { refreshBookJobs() }
                    }, Modifier.height(36.dp), enabled = bookBusy.isEmpty(),
                        shape = RoundedCornerShape(10.dp)) { Text("刷新进度", fontSize = 12.sp) }
                }
            }
            Spacer(Modifier.height(10.dp))
        }

        SectionTitle("关键词与年龄年表")
        Spacer(Modifier.height(10.dp))
        OutlinedTextField(value = keywords, onValueChange = { keywords = it },
            modifier = Modifier.fillMaxWidth(), placeholder = { Text("例如：阅读、散步、期末") }, shape = RoundedCornerShape(12.dp))
        Spacer(Modifier.height(6.dp))
        // 第 08 轮：生成末龄来自上方角色卡设定，不再有固定 30 岁入口。
        Text("生成末龄取各自角色卡的设定年龄；关键词可在角色卡中分别编辑。", fontSize = 11.sp, color = MintText)
        Spacer(Modifier.height(20.dp))

        SectionTitle("模型接入")
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("physical" to "阿衡", "psychological" to "小栖").forEach { (role, label) ->
                androidx.compose.material3.FilterChip(selected = role == modelRole,
                    onClick = { modelRole = role }, label = { Text(label) })
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("mock", "deepseek", "doubao").forEach { p ->
                Box(Modifier.clip(RoundedCornerShape(10.dp)).background(if (provider == p) DeepGreen else CreamCard)
                    .clickable { provider = p }.padding(horizontal = 14.dp, vertical = 8.dp)) {
                    Text(p, fontSize = 12.sp, color = if (provider == p) Color.White else Ink)
                }
            }
        }
        Spacer(Modifier.height(10.dp))
        OutlinedTextField(value = modelText, onValueChange = { modelText = it },
            modifier = Modifier.fillMaxWidth(), placeholder = { Text("模型名（可选）") }, shape = RoundedCornerShape(12.dp))
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(value = apiKey, onValueChange = { apiKey = it },
            modifier = Modifier.fillMaxWidth(), placeholder = { Text("密钥（仅本次输入，不保存本地）") },
            shape = RoundedCornerShape(12.dp), singleLine = true,
            visualTransformation = androidx.compose.ui.text.input.PasswordVisualTransformation())
        Spacer(Modifier.height(8.dp))
        Button(onClick = {
            val api = repo as? com.mori.app.data.ApiRepository
            if (api == null) testResult = "当前为免后端演示，切换真实服务后可发送探针"
            else if (provider != "mock" && apiKey.isBlank()) {
                testResult = "请填写该提供方的 API 密钥"
            } else {
                val key = apiKey.trim()
                val role = modelRole
                val selectedProvider = provider
                val model = modelText.trim()
                apiKey = ""
                coroutineScope.launch {
                    testResult = "正在测试连接"
                    testResult = when (val response = api.configureAndProbeModel(role, selectedProvider, model, key)) {
                        is ServiceResult.Ok -> response.data
                        is ServiceResult.Err -> response.message
                    }
                }
            }
        }, Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = DeepGreen),
            shape = RoundedCornerShape(12.dp)) { Text("测试连接") }
        Spacer(Modifier.height(6.dp))
        Text(testResult, fontSize = 12.sp, color = MintText)
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
fun EarlierDiaries(repo: MoriRepository, onOpenChat: (String) -> Unit, onBack: () -> Unit) {
    var kind by remember { mutableStateOf("ai") }
    var mine by remember { mutableStateOf(false) }
    var entries by remember { mutableStateOf<List<DiaryEntry>>(emptyList()) }
    var editingId by remember { mutableStateOf<String?>(null) }
    var editBody by remember { mutableStateOf("") }
    var editHint by remember { mutableStateOf<String?>(null) }
    val editScope = rememberCoroutineScope()

    suspend fun reloadDiaries() {
        when (val r = repo.getDiaries(kind)) { is ServiceResult.Ok -> entries = r.data; else -> {} }
    }
    LaunchedEffect(kind) { reloadDiaries() }

    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(20.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("‹ 返回月历", color = DeepGreen, modifier = Modifier.clickable(onClick = onBack).padding(8.dp))
        Spacer(Modifier.height(18.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("ai" to "AI 日记", "physical" to "生理手账", "psychological" to "心理手账").forEach { (k, label) ->
                Box(Modifier.clip(RoundedCornerShape(10.dp)).background(if (kind == k) DeepGreen else CreamCard)
                    .clickable { kind = k }.padding(horizontal = 12.dp, vertical = 8.dp)) {
                    Text(label, fontSize = 12.sp, color = if (kind == k) Color.White else Ink)
                }
            }
        }
        Spacer(Modifier.height(14.dp))
        if (kind != "ai") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(false to "我的记录", true to "AI 总结").forEach { (m, label) ->
                    Box(Modifier.clip(RoundedCornerShape(10.dp)).background(if (mine == m) PaleGreen else CreamCard)
                        .clickable { mine = m }.padding(horizontal = 12.dp, vertical = 8.dp)) {
                        Text(label, fontSize = 12.sp, color = if (mine == m) DeepGreen else MutedInk)
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
        // 分开渲染：心理日记(origin=user) / AI 总结(origin=ai) / 角色虚构(origin=role_fiction)
        entries.filter {
            when (kind) {
                "ai" -> it.origin == "ai" || it.origin == "role_fiction"
                else -> (it.origin == "ai") == mine
            }
        }.forEach { e ->
            val originLabel = when (e.origin) {
                "ai" -> "AI 总结"
                "role_fiction" -> "角色虚构日记"
                else -> "我的记录"
            }
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
                .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(e.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = Ink, modifier = Modifier.weight(1f))
                    SourceTag(e.source)
                }
                Spacer(Modifier.height(4.dp))
                Text("分类：$originLabel${if (e.role != null) " · ${e.role}" else ""}", fontSize = 11.sp, color = MintText)
                Spacer(Modifier.height(8.dp))
                if (editingId == e.id) {
                    OutlinedTextField(value = editBody, onValueChange = { editBody = it },
                        modifier = Modifier.fillMaxWidth(), minLines = 4, label = { Text("编辑第一章") })
                    Spacer(Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text("保存", fontSize = 12.sp, color = DeepGreen, modifier = Modifier.clickable {
                            editScope.launch {
                                when (val r = repo.updateDiary(e.id, null, editBody)) {
                                    is ServiceResult.Ok -> { editingId = null; editHint = "已保存，重开后仍可读取"; reloadDiaries() }
                                    is ServiceResult.Err -> editHint = "保存失败：${r.message}"
                                }
                            }
                        })
                        Text("取消", fontSize = 12.sp, color = MutedInk, modifier = Modifier.clickable { editingId = null })
                    }
                } else {
                    Text(e.body, fontSize = 13.sp, color = MutedInk)
                }
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(if (e.readonly) "只读 · ${e.day}" else "状态 ${e.status} · ${e.day}",
                        fontSize = 11.sp, color = MintText, modifier = Modifier.weight(1f))
                    // 第 06 轮：本人记录可编辑；AI 总结与角色虚构日记保持只读
                    if (!e.readonly && e.origin == "user") {
                        Text("编辑", fontSize = 11.sp, color = DeepGreen, modifier = Modifier.clickable {
                            editingId = e.id; editBody = e.body; editHint = null
                        })
                    }
                }
                if (editHint != null && editingId != e.id) {
                    Spacer(Modifier.height(4.dp)); Text(editHint!!, fontSize = 10.sp, color = MintText)
                }
            }
            Spacer(Modifier.height(10.dp))
        }
        Spacer(Modifier.height(8.dp))
        Button(onClick = { onOpenChat(if (kind == "ai") "psychological" else kind) }, Modifier.fillMaxWidth(),
            colors = ButtonDefaults.buttonColors(containerColor = DeepGreen), shape = RoundedCornerShape(12.dp)) {
            Text("通过对话生成日记")
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
fun RoomScreen(repo: MoriRepository, accountId: String) {
    var state by remember { mutableStateOf(RoomState()) }
    var watch by remember { mutableStateOf(WatchRoom()) }
    var hint by remember { mutableStateOf<String?>(null) }
    var topic by remember { mutableStateOf("wellbeing") }
    var paused by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val faces = mapOf("neutral" to "◡", "happy" to "☺", "angry" to "◕")
    // 第 08 轮：按情绪切换对应 GIF（示例符号，真机资源包由项目组补）。
    val gifs = mapOf("neutral" to "▤", "happy" to "✦", "angry" to "◈")
    val topics = listOf("wellbeing" to "健康生活", "news" to "公开热点", "fiction" to "虚构故事")

    suspend fun persist(next: RoomState) {
        when (val r = repo.updateRoom(accountId, next)) {
            is ServiceResult.Ok -> { state = r.data; hint = null }
            is ServiceResult.Err -> hint = "换装未保存：${r.message}"
        }
    }

    suspend fun refreshWatch() {
        when (val r = repo.watchRoom()) {
            is ServiceResult.Ok -> {
                watch = r.data
                // 气泡所属角色的情绪驱动对应搭子表情（按情绪切 GIF）。
                r.data.moodTags.forEach { tag ->
                    if (tag.basis == "fictional") {
                        if (tag.role == "physical") state = state.copy(physicalEmotion = tag.mood)
                        if (tag.role == "psychological") state = state.copy(psychologicalEmotion = tag.mood)
                    }
                }
            }
            is ServiceResult.Err -> hint = "旁观气泡读取失败：${r.message}"
        }
    }

    LaunchedEffect(accountId, repo) {
        when (val r = repo.getRoom(accountId)) { is ServiceResult.Ok -> state = r.data; else -> {} }
        paused = repo.isWatchPaused(accountId)
        topic = repo.getWatchTopic(accountId).ifBlank { "wellbeing" }
        refreshWatch()
    }

    // 本轮两条公开发言气泡（只取每角色最近一条，不混入私聊原文）。
    val physBubble = watch.bubbles.lastOrNull { it.role == "physical" }?.text.orEmpty()
    val psychBubble = watch.bubbles.lastOrNull { it.role == "psychological" }?.text.orEmpty()

    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(20.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("小家", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Ink)
        Spacer(Modifier.height(4.dp))
        DemoBadge(if (state.exampleAssets) "2D 形象与情绪 GIF 为已标记示例素材 · 换装/双气泡/独立表情可复现 · 真机资源包待补" else "真实服务 · 换装与情绪已同步")
        Spacer(Modifier.height(18.dp))

        // 两位搭子各自独立的 2D 形象、换装与情绪
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            RoomCharacter("阿衡 · ${state.physicalOutfit}", faces[state.physicalEmotion] ?: "◡",
                gifs[state.physicalEmotion] ?: "▤", DeepGreen, PaleGreen, Modifier.weight(1f))
            RoomCharacter("小栖 · ${state.psychologicalOutfit}", faces[state.psychologicalEmotion] ?: "◡",
                gifs[state.psychologicalEmotion] ?: "✦", WarmOrange, PaleOrange, Modifier.weight(1f))
        }
        Spacer(Modifier.height(20.dp))

        SectionTitle("阿衡 · 换装与情绪（独立）")
        Spacer(Modifier.height(10.dp))
        RoomControls(state.physicalOutfit, state.physicalEmotion, DeepGreen,
            onOutfit = { scope.launch { persist(state.copy(physicalOutfit = it)) } },
            onEmotion = { scope.launch { persist(state.copy(physicalEmotion = it)) } })
        Spacer(Modifier.height(16.dp))

        SectionTitle("小栖 · 换装与情绪（独立）")
        Spacer(Modifier.height(10.dp))
        RoomControls(state.psychologicalOutfit, state.psychologicalEmotion, WarmOrange,
            onOutfit = { scope.launch { persist(state.copy(psychologicalOutfit = it)) } },
            onEmotion = { scope.launch { persist(state.copy(psychologicalEmotion = it)) } })
        Spacer(Modifier.height(20.dp))

        // 第 08 轮：一轮互动 → 两气泡 → 表情变化 → 两搭子分别形成 AI 日记。
        SectionTitle("一轮互动 · 双气泡 · 表情 · 两位搭子各自的 AI 日记")
        Spacer(Modifier.height(10.dp))
        Text("话题", fontSize = 12.sp, color = MutedInk)
        Spacer(Modifier.height(6.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            topics.forEach { (id, label) ->
                Box(Modifier.clip(RoundedCornerShape(10.dp))
                    .background(if (topic == id) DeepGreen else CreamCard)
                    .clickable(enabled = !busy) {
                        topic = id
                        scope.launch { repo.setWatchTopic(accountId, id) }
                    }.padding(horizontal = 12.dp, vertical = 8.dp)) {
                    Text(label, fontSize = 12.sp, color = if (topic == id) Color.White else Ink)
                }
            }
        }
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                scope.launch {
                    busy = true
                    hint = null
                    when (val r = repo.sendTurn(accountId, "watch", null, topic)) {
                        is ServiceResult.Ok -> {
                            refreshWatch()
                            hint = "本轮互动完成：两条公开发言已入气泡，表情已更新；两位搭子分别形成一条只读 AI 虚构日记（到「其他日记」查看）"
                        }
                        is ServiceResult.Err -> hint = "互动失败：${r.message}"
                    }
                    busy = false
                }
            }, Modifier.height(36.dp), enabled = !busy && !paused,
                colors = ButtonDefaults.buttonColors(containerColor = DeepGreen),
                shape = RoundedCornerShape(10.dp)) {
                Text(if (busy) "生成中…" else "生成一轮互动", fontSize = 12.sp)
            }
            OutlinedButton(onClick = {
                scope.launch {
                    val next = !paused
                    when (val r = repo.setWatchPaused(accountId, next)) {
                        is ServiceResult.Ok -> { paused = r.data; hint = if (paused) "已暂停互动" else "已恢复互动" }
                        is ServiceResult.Err -> hint = "暂停切换失败：${r.message}"
                    }
                }
            }, Modifier.height(36.dp), enabled = !busy, shape = RoundedCornerShape(10.dp)) {
                Text(if (paused) "恢复互动" else "暂停", fontSize = 12.sp)
            }
            OutlinedButton(onClick = { scope.launch { refreshWatch() } }, Modifier.height(36.dp),
                enabled = !busy, shape = RoundedCornerShape(10.dp)) { Text("刷新气泡", fontSize = 12.sp) }
        }
        if (paused) {
            Spacer(Modifier.height(4.dp))
            Text("旁观已暂停：先恢复或换话题，再开始新一轮。", fontSize = 11.sp, color = WarmOrange)
        }
        Spacer(Modifier.height(12.dp))

        // 旁观发言气泡：来自两位搭子各自的旁观窗口，只含本轮公开发言。
        SectionTitle("旁观发言气泡（仅每轮公开发言）")
        Spacer(Modifier.height(10.dp))
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
            Text("阿衡", fontSize = 12.sp, color = MintText)
            Text(physBubble.ifBlank { "（本轮尚无公开发言）" }, fontSize = 14.sp, color = Ink)
        }
        Spacer(Modifier.height(10.dp))
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
            Text("小栖", fontSize = 12.sp, color = WarmOrange)
            Text(psychBubble.ifBlank { "（本轮尚无公开发言）" }, fontSize = 14.sp, color = Ink)
        }
        hint?.let { Spacer(Modifier.height(8.dp)); Text(it, fontSize = 11.sp, color = WarmOrange) }
        Spacer(Modifier.height(8.dp))
        Text("两位搭子本轮各形成一条 AI 虚构日记（只读），到「其他日记 → AI 日记」按角色查看。",
            fontSize = 11.sp, color = MintText)
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun RoomControls(outfit: String, emotion: String, accent: Color,
                         onOutfit: (String) -> Unit, onEmotion: (String) -> Unit) {
    Text("换装", fontSize = 12.sp, color = MutedInk)
    Spacer(Modifier.height(8.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf("日常", "运动", "读书").forEach { o ->
            Box(Modifier.clip(RoundedCornerShape(10.dp)).background(if (outfit == o) accent else CreamCard)
                .clickable { onOutfit(o) }.padding(horizontal = 14.dp, vertical = 9.dp)) {
                Text(o, fontSize = 12.sp, color = if (outfit == o) Color.White else Ink)
            }
        }
    }
    Spacer(Modifier.height(12.dp))
    Text("情绪 GIF（示例）", fontSize = 12.sp, color = MutedInk)
    Spacer(Modifier.height(8.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        listOf("neutral", "happy", "angry").forEach { m ->
            Box(Modifier.clip(RoundedCornerShape(10.dp)).background(if (emotion == m) accent else CreamCard)
                .clickable { onEmotion(m) }.padding(horizontal = 14.dp, vertical = 9.dp)) {
                Text(m, fontSize = 12.sp, color = if (emotion == m) Color.White else Ink)
            }
        }
    }
}

@Composable
private fun RoomCharacter(name: String, face: String, gif: String, color: Color, bg: Color, modifier: Modifier) {
    Column(modifier.clip(RoundedCornerShape(16.dp)).background(bg).padding(16.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(84.dp).clip(CircleShape).background(color.copy(alpha = 0.2f)), contentAlignment = Alignment.Center) {
            Text(face, fontSize = 40.sp, color = color)
        }
        Spacer(Modifier.height(10.dp))
        Text(name, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Ink)
        Spacer(Modifier.height(4.dp))
        Text("情绪 $gif", fontSize = 11.sp, color = MutedInk)
    }
}
