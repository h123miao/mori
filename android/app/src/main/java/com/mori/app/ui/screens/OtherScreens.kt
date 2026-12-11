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
import com.mori.app.data.Companion
import com.mori.app.data.DiaryEntry
import com.mori.app.data.MoriRepository
import com.mori.app.data.ServiceResult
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
    val coroutineScope = rememberCoroutineScope()

    LaunchedEffect(Unit) {
        when (val r = repo.getCompanions()) { is ServiceResult.Ok -> companions = r.data; else -> {} }
    }

    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(20.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("探索", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Ink)
        Spacer(Modifier.height(18.dp))

        SectionTitle("两本人生书 · 按年龄摘要")
        Spacer(Modifier.height(10.dp))
        companions.forEach { c ->
            val accent = if (c.role == "physical") DeepGreen else WarmOrange
            val bg = if (c.role == "physical") PaleGreen else PaleOrange
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(bg).padding(16.dp)) {
                Text("${c.name} · ${c.age} 岁 · ${c.role}", fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = accent)
                Spacer(Modifier.height(4.dp))
                Text(c.keywords.joinToString(" · "), fontSize = 12.sp, color = MutedInk)
                Spacer(Modifier.height(8.dp))
                when (c.bookStatus) {
                    "ready" -> {
                        Text("人生书：已生成（可到 ${c.bookMaxAge} 岁）", fontSize = 12.sp, color = DeepGreen)
                        c.bookChapters.take(2).forEach { ch ->
                            Text("· ${ch.age} 岁《${ch.title}》：${ch.summary}", fontSize = 11.sp, color = MutedInk)
                        }
                    }
                    "generating" -> {
                        Text("人生书：生成中 ${c.bookProgress}%", fontSize = 12.sp, color = WarmOrange)
                        Spacer(Modifier.height(4.dp))
                        Box(Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp))
                            .background(CreamCard)) {
                            Box(Modifier.fillMaxWidth(c.bookProgress / 100f).height(6.dp)
                                .clip(RoundedCornerShape(3.dp)).background(WarmOrange))
                        }
                        Text("进度来自 GET /v1/companions/${c.role}/book", fontSize = 10.sp, color = MutedInk)
                    }
                    "failed" -> Text("人生书：生成失败，可重试", fontSize = 12.sp, color = WarmOrange)
                    else -> Text("人生书：尚未生成", fontSize = 12.sp, color = MutedInk)
                }
                c.bookUpdatedAt?.let {
                    Spacer(Modifier.height(4.dp))
                    Text("更新于 $it", fontSize = 10.sp, color = MutedInk)
                }
                Spacer(Modifier.height(8.dp))
                Button(onClick = {
                    coroutineScope.launch {
                        when (val r = repo.generateBook(c.role, 30)) {
                            is ServiceResult.Ok -> companions = companions.map { if (it.role == c.role) r.data else it }
                            is ServiceResult.Err -> testResult = "生成失败：${r.message}"
                        }
                    }
                }, Modifier.height(36.dp), colors = ButtonDefaults.buttonColors(containerColor = accent),
                    shape = RoundedCornerShape(10.dp)) { Text("生成到 30 岁", fontSize = 12.sp) }
            }
            Spacer(Modifier.height(10.dp))
        }

        SectionTitle("关键词与年龄年表")
        Spacer(Modifier.height(10.dp))
        OutlinedTextField(value = keywords, onValueChange = { keywords = it },
            modifier = Modifier.fillMaxWidth(), placeholder = { Text("例如：阅读、散步、期末") }, shape = RoundedCornerShape(12.dp))
        Spacer(Modifier.height(10.dp))
        Text("18 ── 22 ── 26 ── 30 ── 40 ── 60 ── 80", fontSize = 12.sp, color = MintText)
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
fun DiaryScreen(repo: MoriRepository, onOpenChat: (String) -> Unit) {
    var kind by remember { mutableStateOf("ai") }
    var mine by remember { mutableStateOf(false) }
    var entries by remember { mutableStateOf<List<DiaryEntry>>(emptyList()) }

    LaunchedEffect(kind) {
        when (val r = repo.getDiaries(kind)) { is ServiceResult.Ok -> entries = r.data; else -> {} }
    }

    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(20.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("日记", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Ink)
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
                Text(e.body, fontSize = 13.sp, color = MutedInk)
                Spacer(Modifier.height(8.dp))
                Text(if (e.readonly) "只读 · ${e.day}" else "状态 ${e.status} · ${e.day}", fontSize = 11.sp, color = MintText)
            }
            Spacer(Modifier.height(10.dp))
        }
        Spacer(Modifier.height(8.dp))
        Button(onClick = { onOpenChat(kind) }, Modifier.fillMaxWidth(),
            colors = ButtonDefaults.buttonColors(containerColor = DeepGreen), shape = RoundedCornerShape(12.dp)) {
            Text("通过对话生成日记")
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
fun RoomScreen() {
    var mood by remember { mutableStateOf("neutral") }
    val faces = mapOf("neutral" to "◡", "happy" to "☺", "angry" to "◕")

    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(20.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("小家", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Ink)
        Spacer(Modifier.height(4.dp))
        DemoBadge("动图等待资源包 · 当前为已标记占位状态")
        Spacer(Modifier.height(18.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            RoomCharacter("阿衡", faces[mood] ?: "◡", DeepGreen, PaleGreen, Modifier.weight(1f))
            RoomCharacter("小栖", faces[mood] ?: "◡", WarmOrange, PaleOrange, Modifier.weight(1f))
        }
        Spacer(Modifier.height(20.dp))
        SectionTitle("表情状态（占位可切换）")
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("neutral", "happy", "angry").forEach { m ->
                Box(Modifier.clip(RoundedCornerShape(10.dp)).background(if (mood == m) DeepGreen else CreamCard)
                    .clickable { mood = m }.padding(horizontal = 16.dp, vertical = 9.dp)) {
                    Text(m, fontSize = 12.sp, color = if (mood == m) Color.White else Ink)
                }
            }
        }
        Spacer(Modifier.height(20.dp))
        SectionTitle("形象库与试穿")
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            listOf("日常", "运动", "读书").forEach {
                Box(Modifier.clip(RoundedCornerShape(10.dp)).background(CreamCard)
                    .border(1.dp, LineColor, RoundedCornerShape(10.dp)).clickable { }
                    .padding(horizontal = 14.dp, vertical = 9.dp)) { Text(it, fontSize = 12.sp, color = Ink) }
            }
        }
        Spacer(Modifier.height(20.dp))
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
            Text("阿衡", fontSize = 12.sp, color = MintText)
            Text("我们散步回来啦，今天步数不错。", fontSize = 14.sp, color = Ink)
        }
        Spacer(Modifier.height(10.dp))
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
            Text("小栖", fontSize = 12.sp, color = WarmOrange)
            Text("我也看到啦，要不要记进日记？", fontSize = 14.sp, color = Ink)
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun RoomCharacter(name: String, face: String, color: Color, bg: Color, modifier: Modifier) {
    Column(modifier.clip(RoundedCornerShape(16.dp)).background(bg).padding(16.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(84.dp).clip(CircleShape).background(color.copy(alpha = 0.2f)), contentAlignment = Alignment.Center) {
            Text(face, fontSize = 40.sp, color = color)
        }
        Spacer(Modifier.height(10.dp))
        Text(name, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = Ink)
        Spacer(Modifier.height(4.dp))
        Text("状态：${if (face == "☺") "happy" else if (face == "◕") "angry" else "neutral"}",
            fontSize = 11.sp, color = MutedInk)
    }
}
