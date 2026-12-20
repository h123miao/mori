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
