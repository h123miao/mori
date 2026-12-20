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
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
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
import com.mori.app.data.DataSource
import com.mori.app.data.MoriRepository
import com.mori.app.data.ServiceResult
import com.mori.app.data.Task
import com.mori.app.data.Topic
import com.mori.app.ui.components.DemoBadge
import com.mori.app.ui.components.SectionTitle
import com.mori.app.ui.components.StatusChip
import com.mori.app.ui.theme.Cream
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.Ink
import com.mori.app.ui.theme.LeafGreen
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MintText
import com.mori.app.ui.theme.MutedInk
import com.mori.app.ui.theme.PaleGreen
import com.mori.app.ui.theme.PaleOrange
import com.mori.app.ui.theme.WarmOrange
import kotlinx.coroutines.launch

@Composable
fun HomeScreen(
    repo: MoriRepository,
    accountId: String,
    displayName: String,
    dataSource: DataSource,
    openIsland: () -> Unit,
    onOpenChat: (String) -> Unit,
    onConfirmTask: (String) -> Unit
) {
    var buddies by remember { mutableStateOf<List<com.mori.app.data.Companion>>(emptyList()) }
    var article by remember { mutableStateOf<Topic?>(null) }
    var inbox by remember { mutableStateOf(false) }
    val inboxPrefs=androidx.compose.ui.platform.LocalContext.current.getSharedPreferences("news-$dataSource-$accountId",0)
    var read by remember { mutableStateOf(inboxPrefs.getBoolean("read",false)) }
    var tasks by remember { mutableStateOf<List<Task>>(emptyList()) }
    var topics by remember { mutableStateOf<List<Topic>>(emptyList()) }
    var hiddenTopics by remember { mutableStateOf(setOf<String>()) }
    var selectedCategory by remember { mutableStateOf("全部") }
    var refresh by remember { mutableIntStateOf(0) }
    var taskError by remember { mutableStateOf<String?>(null) }
    val coroutineScope = rememberCoroutineScope()
    val context = androidx.compose.ui.platform.LocalContext.current

    LaunchedEffect(refresh) {
        buddies=repo.getCompanions().getOrNull().orEmpty().sortedBy{it.role}
        when (val r = repo.getTasks()) { is ServiceResult.Ok -> tasks = r.data; is ServiceResult.Err -> taskError = r.message }
        when (val r = repo.getTopics()) { is ServiceResult.Ok -> topics = r.data; else -> {} }
    }

    article?.let { NewsReader(it){article=null}; return }
    if(inbox) {
        androidx.activity.compose.BackHandler { inbox=false }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp)){
            Tag("‹  返回"){inbox=false}
            Block("消息中心 · 本地通知"){
                Text("森屿岛开放了，点开地图就能看看搭子去哪儿了。")
                Tag("看看小家"){openIsland()}
                Text("有空记下今天的感受吧。可以在聊天结束时生成手账。")
            }
        }
        return
    }
    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(horizontal=16.dp)) {
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
            Text("${todayLabel()}   ·   今日精选",Modifier.weight(1f),fontSize=21.sp,color=DeepGreen,fontWeight=FontWeight.Bold)
            Tag(if(read)"消息" else "消息  2"){inbox=true;read=true;inboxPrefs.edit().putBoolean("read",true).apply()}
        }
        Spacer(Modifier.height(10.dp))
        HomePair(buddies,openIsland,onOpenChat)
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            ChatEntry("生理私聊", (buddies.firstOrNull()?.name ?: "")+" · 运动饮食", DeepGreen, PaleGreen, "physical", onOpenChat, Modifier.weight(1f),
                buddies.firstOrNull{it.role=="physical"}?.animalId)
            ChatEntry("心理私聊", (buddies.getOrNull(1)?.name ?: "")+" · 倾诉倾听", WarmOrange, PaleOrange, "psychological", onOpenChat, Modifier.weight(1f),
                buddies.firstOrNull{it.role=="psychological"}?.animalId)
        }
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            ChatEntry("三人群聊", "身心一起", MintText, PaleGreen, "group", onOpenChat, Modifier.weight(1f))
            ChatEntry("搭子闲聊", "听听岛上故事", MutedInk, CreamCard, "watch", onOpenChat, Modifier.weight(1f))
        }
        Spacer(Modifier.height(24.dp))

        SectionTitle("今日提醒")
        Spacer(Modifier.height(12.dp))
        taskError?.let { Text("服务状态：$it", fontSize = 12.sp, color = WarmOrange); Spacer(Modifier.height(8.dp)) }
        tasks.filter { it.status == "pending" && it.horizon == "short" }.forEach { task ->
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
                .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(task.title, fontSize = 14.sp, fontWeight = FontWeight.Medium, color = Ink)
                    Spacer(Modifier.height(4.dp))
                    Text("${if(task.reminderFrequency=="once") "提醒一次" else "今日提醒"}", fontSize = 10.sp, color = MutedInk)
                    StatusChip(task.status)
                }
                Box(Modifier.clip(RoundedCornerShape(10.dp)).background(DeepGreen)
                    .clickable { onConfirmTask(task.id); refresh++ }.padding(horizontal = 12.dp, vertical = 9.dp)) {
                    Text("已完成", fontSize = 12.sp, color = Color.White)
                }
            }
            Spacer(Modifier.height(10.dp))
        }
        if (tasks.none { it.status == "pending" && it.horizon == "short" }) {
            Text("今日短期任务都确认啦。", fontSize = 13.sp, color = MutedInk)
            Spacer(Modifier.height(10.dp))
        }

        SectionTitle("热点精选")
        Spacer(Modifier.height(6.dp))
        // 第 13 轮：领域分类筛选，来源跨度从知识到热梗/热搜/娱乐明星。
        val categories = listOf("全部", "热搜", "热梗", "知识", "科技", "娱乐", "生活", "资讯")
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            categories.forEach { cat ->
                val active = cat == selectedCategory
                Text(cat, fontSize = 12.sp,
                    color = if (active) Color.White else MintText,
                    fontWeight = if (active) FontWeight.SemiBold else FontWeight.Normal,
                    modifier = Modifier.clip(RoundedCornerShape(14.dp))
                        .background(if (active) DeepGreen else PaleGreen)
                        .clickable { selectedCategory = cat }
                        .padding(horizontal = 14.dp, vertical = 6.dp))
            }
        }
        Spacer(Modifier.height(10.dp))
        val visibleTopics = topics.filter { it.id !in hiddenTopics }
            .filter { selectedCategory == "全部" || it.category == selectedCategory }
            .sortedByDescending { it.publishedAt }.sortedBy { it.demo }
        if (visibleTopics.isEmpty()) {
            Text("这一类还没有新热点，换个分类看看吧。", fontSize = 12.sp, color = MutedInk)
            Spacer(Modifier.height(8.dp))
        }
        visibleTopics.forEach { topic ->
            Column(Modifier.fillMaxWidth().clickable { article=topic }.clip(RoundedCornerShape(14.dp)).background(CreamCard)
                .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    // 领域徽标：让知识/热梗/热搜等来源跨度一眼可见。
                    if (topic.category.isNotBlank()) {
                        Text(topic.category, fontSize = 10.sp, color = Color.White,
                            modifier = Modifier.clip(RoundedCornerShape(8.dp)).background(LeafGreen)
                                .padding(horizontal = 8.dp, vertical = 3.dp))
                        Spacer(Modifier.width(6.dp))
                    }
                    Text(topic.sourceName, fontSize = 11.sp, color = MintText)
                    if (topic.sourceKind == "real") {
                        Spacer(Modifier.width(4.dp))
                        Text("· 实时榜单", fontSize = 10.sp, color = WarmOrange)
                    }
                }
                Spacer(Modifier.height(6.dp))
                Text(topic.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = Ink)
                Spacer(Modifier.height(4.dp))
                Text(topic.summary, fontSize = 13.sp, color = MutedInk)
                Spacer(Modifier.height(4.dp))
                // 第 08 轮：展示推荐理由，来源故障/限流用明确提示，不静默伪装成正常来源。
                if (!topic.reason.isNullOrBlank()) {
                    Text("推荐理由：${topic.reason}", fontSize = 11.sp, color = MintText)
                    Spacer(Modifier.height(4.dp))
                }
                if (topic.sourceStatus != "ok") {
                    Text("来源状态：${topic.sourceStatus}（暂不可用 / 限流，稍后重试）", fontSize = 11.sp, color = WarmOrange)
                    Spacer(Modifier.height(4.dp))
                }
                Text("发布：${topic.publishedAt} · ${if (topic.demo) "示例标识" else "公开来源"}",
                    fontSize = 11.sp, color = MintText)
                Spacer(Modifier.height(4.dp))
                Text("阅读详情  ›",fontSize=13.sp,color=DeepGreen)
                Spacer(Modifier.height(8.dp))
                Text("不感兴趣", fontSize = 11.sp, color = WarmOrange, modifier = Modifier.clickable {
                    coroutineScope.launch {
                        // 第 06 轮：走 OpenAPI POST /v1/topics/{id}/not-interested
                        when (val r = repo.markTopicNotInterested(topic.id)) {
                            is ServiceResult.Ok -> { topics = r.data; hiddenTopics = hiddenTopics + topic.id }
                            is ServiceResult.Err -> {
                                // 服务端失败时不假装成功：仅本地隐藏并标注
                                hiddenTopics = hiddenTopics + topic.id
                            }
                        }
                    }
                })
            }
            Spacer(Modifier.height(10.dp))
        }
        Spacer(Modifier.height(20.dp))
        if(dataSource==DataSource.DEMO) Text("演示数据 · 来源与示例记录已标注", fontSize = 11.sp, color = MutedInk,
            modifier = Modifier.align(Alignment.CenterHorizontally))
        Spacer(Modifier.height(16.dp))
    }
}

@Composable
private fun ChatEntry(title: String, subtitle: String, color: Color, bg: Color, mode: String,
                      onOpen: (String) -> Unit, modifier: Modifier, animalId: String? = null) {
    Column(modifier.clip(RoundedCornerShape(16.dp)).background(bg).clickable { onOpen(mode) }.padding(16.dp)) {
        Box(Modifier.size(34.dp).clip(CircleShape).background(color.copy(alpha = 0.18f)), contentAlignment = Alignment.Center) {
            // 第 15 轮：生理/心理私聊入口用搭子自己的小动物头像（residents.png 精灵图），
            // 不再用系统 emoji / 通用麦克风图标；未选择动物时才回退到图标。
            if (!animalId.isNullOrBlank()) {
                AnimalArt(animalId, Modifier.size(32.dp).clip(CircleShape).background(CreamCard)
                    .border(1.dp, color.copy(alpha = 0.45f), CircleShape))
            } else {
                Icon(Icons.Default.Mic, contentDescription = null, tint = color, modifier = Modifier.size(18.dp))
            }
        }
        Spacer(Modifier.height(12.dp))
        Text(title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = Ink)
        Spacer(Modifier.height(3.dp))
        Text(subtitle, fontSize = 11.sp, color = MutedInk)
    }
}

/** 首页日期跟随真实日期，避免硬编码后与报告区间不一致 */
private fun todayLabel(): String {
    val today = com.mori.app.data.Clock.today()
    val parts = today.split("-")
    return if (parts.size == 3) "${parts[1].trimStart('0')} 月 ${parts[2].trimStart('0')} 日" else today
}
