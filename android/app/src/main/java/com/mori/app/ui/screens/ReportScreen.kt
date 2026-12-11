package com.mori.app.ui.screens

import androidx.compose.foundation.Canvas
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
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.Milestone
import com.mori.app.data.MoriRepository
import com.mori.app.data.Report
import com.mori.app.data.ReportRow
import com.mori.app.data.ServiceResult
import com.mori.app.data.Task
import com.mori.app.ui.components.BackTopBar
import com.mori.app.ui.components.DemoBadge
import com.mori.app.ui.components.ReportTable
import com.mori.app.ui.components.ScopeTabs
import com.mori.app.ui.components.SectionTitle
import com.mori.app.ui.components.SourceTag
import com.mori.app.ui.components.StatusChip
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

/** 六种报告：daily/monthly/yearly × physical/psychological。 */
@Composable
fun ReportScreen(
    repo: MoriRepository,
    period: String,
    initialScope: String,
    onBack: () -> Unit,
    onTaskConfirmed: (String) -> Unit
) {
    var scope by remember { mutableStateOf(initialScope) }
    var report by remember { mutableStateOf<Report?>(null) }
    var milestones by remember { mutableStateOf<List<Milestone>>(emptyList()) }
    var showMilestones by remember { mutableStateOf(false) }
    var refresh by remember { mutableIntStateOf(0) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    // 真实日期基准：报告区间与「昨日任务回顾」都按当天推算，不再写死夹具日期
    val anchor = remember { com.mori.app.data.Clock.today() }

    LaunchedEffect(period, scope, refresh) {
        loading = true
        when (val r = repo.getReport(period, scope, anchor)) {
            is ServiceResult.Ok -> { report = r.data; error = null }
            is ServiceResult.Err -> { report = null; error = r.message }
        }
        when (val r = repo.getMilestones()) {
            is ServiceResult.Ok -> milestones = r.data
            else -> {}
        }
        loading = false
    }

    val title = when (period) { "daily" -> "本日报告"; "monthly" -> "本月报告"; else -> "年度报告" }
    val subtitle = when (period) {
        "daily" -> "$anchor · 上一周期回顾"
        "monthly" -> "${anchor.take(7)}"
        else -> "${anchor.take(4)} 年"
    }

    Scaffold(topBar = { BackTopBar(title, subtitle, onBack) }, containerColor = Cream) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp)) {
            ScopeTabs(scope) { scope = it }
            Spacer(Modifier.height(18.dp))
            error?.let {
                Box(Modifier.fillMaxWidth().background(WarmOrange.copy(alpha = 0.18f)).padding(12.dp)) {
                    Column {
                        Text("报告加载失败：$it", fontSize = 12.sp, color = WarmOrange)
                        Text("重试只会请求当前数据源；不会用示例数据填充。", fontSize = 10.sp, color = MutedInk)
                        Spacer(Modifier.height(8.dp))
                        Box(Modifier.clip(RoundedCornerShape(9.dp)).background(DeepGreen)
                            .clickable { refresh++ }.padding(horizontal = 14.dp, vertical = 7.dp)) {
                            Text("重新加载", fontSize = 11.sp, color = Color.White)
                        }
                    }
                }
                Spacer(Modifier.height(12.dp))
            }
            if (loading && report == null) {
                Row(Modifier.fillMaxWidth().padding(vertical = 40.dp), horizontalArrangement = Arrangement.Center) {
                    Text("正在拉取报告…", fontSize = 12.sp, color = MutedInk)
                }
            }
            if (showMilestones) {
                MilestonesView(milestones) { showMilestones = false }
            } else {
                report?.let { r ->
                    ReportHero(period, scope, r.source)
                    Spacer(Modifier.height(10.dp))
                    Text("统计区间：${r.startDate} 至 ${r.endDate}", fontSize = 11.sp, color = MutedInk)
                    Spacer(Modifier.height(18.dp))
                    r.sections.forEach { section ->
                        SectionTitle(section.title)
                        Spacer(Modifier.height(10.dp))
                        when (section.id) {
                            "trends" -> TrendChart(section.rows, scope)
                            "analysis", "day_log", "diary_summary" -> TextRowsCard(section.rows)
                            else -> ReportTable(section.rows, sectionHeader(period))
                        }
                        Spacer(Modifier.height(20.dp))
                    }
                    // 修复：仅日报告展示「昨日任务回顾」；月/年展示本周期任务与上一周期回顾
                    TaskReviewCard(
                        period = period,
                        tasks = r.tasks,
                        previous = r.previousTasks,
                        onConfirm = { taskId ->
                            onTaskConfirmed(taskId)
                            refresh++
                        }
                    )
                    if (period == "yearly") {
                        Spacer(Modifier.height(8.dp))
                        Button(onClick = { showMilestones = true }, Modifier.fillMaxWidth().height(52.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = DeepGreen),
                            shape = RoundedCornerShape(16.dp)) { Text("查看年度足迹  →") }
                    }
                    Spacer(Modifier.height(24.dp))
                }
            }
        }
    }
}

/** 修复：表头按周期区分，年度不再误用「本月记录」。 */
private fun sectionHeader(period: String): Pair<String, String> = when (period) {
    "daily" -> "指标" to "记录"
    "monthly" -> "指标" to "本月记录"
    else -> "指标" to "年度记录"
}

@Composable
private fun ReportHero(period: String, scope: String, source: String) {
    val accent = if (scope == "physical") PaleGreen else PaleOrange
    val accentText = if (scope == "physical") DeepGreen else WarmOrange
    val heroTitle = when {
        period == "yearly" && scope == "physical" -> "年度生理总览"
        period == "yearly" -> "年度情绪总览"
        period == "monthly" && scope == "physical" -> "本月生理概览"
        period == "monthly" -> "本月心理概览"
        scope == "physical" -> "今日生理概览"
        else -> "今日心理概览"
    }
    Box(Modifier.fillMaxWidth().height(140.dp).clip(RoundedCornerShape(18.dp)).background(accent)) {
        Box(Modifier.size(100.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.25f)).align(Alignment.TopEnd))
        Column(Modifier.align(Alignment.CenterStart).padding(horizontal = 20.dp)) {
            Text(heroTitle, fontSize = 21.sp, fontWeight = FontWeight.Bold, color = accentText)
            Spacer(Modifier.height(10.dp))
            DemoBadge(if (source == "demo") "示例数据 · 来源已标注" else "真实服务 · 来源已标注")
        }
        Text("MORI", fontSize = 12.sp, color = accentText.copy(alpha = 0.6f),
            modifier = Modifier.align(Alignment.BottomEnd).padding(16.dp))
    }
}

@Composable
private fun TextRowsCard(rows: List<ReportRow>) {
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(12.dp)).padding(14.dp)) {
        rows.forEach { row ->
            Row(Modifier.fillMaxWidth().padding(vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(6.dp).clip(CircleShape).background(DeepGreen))
                Spacer(Modifier.width(10.dp))
                Text(row.label, fontSize = 14.sp, color = Ink, modifier = Modifier.weight(1f))
                SourceTag(row.source)
            }
        }
    }
}

@Composable
private fun TrendChart(rows: List<ReportRow>, scope: String) {
    val color = if (scope == "physical") DeepGreen else WarmOrange
    val values = rows.mapNotNull { it.value?.toFloatOrNull() }
    if (values.size < 2) return
    val min = values.minOrNull()!!
    val max = values.maxOrNull()!!
    val range = (max - min).coerceAtLeast(0.1f)
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(12.dp)).padding(16.dp)) {
        Canvas(Modifier.fillMaxWidth().height(120.dp)) {
            val w = size.width; val h = size.height
            val topPad = 12.dp.toPx(); val bottomPad = 12.dp.toPx()
            val pts = values.mapIndexed { i, v ->
                val x = w * i / (values.size - 1)
                val y = h - bottomPad - ((v - min) / range) * (h - topPad - bottomPad)
                Offset(x, y)
            }
            val path = Path().apply { moveTo(pts.first().x, pts.first().y); pts.drop(1).forEach { lineTo(it.x, it.y) } }
            drawPath(path, color = color, style = Stroke(width = 2.5.dp.toPx()))
            pts.forEach { drawCircle(color = color, radius = 4.dp.toPx(), center = it) }
        }
        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            rows.forEach { Text(it.label, fontSize = 10.sp, color = MutedInk) }
        }
    }
}

@Composable
private fun TaskReviewCard(period: String, tasks: List<Task>, previous: List<Task>, onConfirm: (String) -> Unit) {
    var showBasis by remember { mutableStateOf<String?>(null) }
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
        SectionTitle(if (period == "daily") "今日任务" else "本周期任务")
        Spacer(Modifier.height(10.dp))
        tasks.filter { it.horizon == "short" }.forEach { task ->
            Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(task.title, fontSize = 14.sp, color = Ink)
                    Text("提醒：${task.reminderFrequency} · ${task.dueDate}", fontSize = 10.sp, color = MutedInk)
                }
                if (task.status == "pending") {
                    Text("确认完成", fontSize = 12.sp, color = DeepGreen, fontWeight = FontWeight.Medium,
                        modifier = Modifier.clickable { onConfirm(task.id) })
                } else StatusChip(task.status)
            }
        }
        Spacer(Modifier.height(6.dp))
        // 修复：月/年不再写「昨日任务回顾」
        SectionTitle(if (period == "daily") "昨日任务回顾" else "上一周期回顾")
        Spacer(Modifier.height(8.dp))
        if (previous.isEmpty()) {
            Text("暂无记录", fontSize = 12.sp, color = MutedInk)
        }
        previous.forEach { task ->
            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(task.title, fontSize = 14.sp, color = Ink, modifier = Modifier.weight(1f))
                Text("已完成 · ${task.confirmedOn ?: ""}", fontSize = 11.sp, color = MintText)
            }
            Text("点看依据", fontSize = 10.sp, color = MintText,
                modifier = Modifier.clickable { showBasis = "任务 ${task.id} · 事件 ${task.eventId ?: "—"} · 确认于 ${task.confirmedOn ?: "—"}" })
        }
        showBasis?.let {
            Spacer(Modifier.height(6.dp))
            Text(it, fontSize = 11.sp, color = MutedInk)
        }
    }
}

@Composable
private fun MilestonesView(items: List<Milestone>, onBack: () -> Unit) {
    val icons = mapOf("calendar" to "▦", "people" to "●", "book" to "▤", "camera" to "◎")
    items.forEach { m ->
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(44.dp).clip(RoundedCornerShape(12.dp)).background(PaleGreen), contentAlignment = Alignment.Center) {
                Text(icons[m.icon] ?: "◆", fontSize = 20.sp, color = DeepGreen)
            }
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(m.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = Ink)
                Spacer(Modifier.height(3.dp))
                Text(m.detail, fontSize = 13.sp, color = MutedInk)
            }
        }
        Spacer(Modifier.height(12.dp))
    }
    Spacer(Modifier.height(8.dp))
    Button(onClick = onBack, Modifier.fillMaxWidth().height(50.dp),
        colors = ButtonDefaults.buttonColors(containerColor = DeepGreen), shape = RoundedCornerShape(14.dp)) {
        Text("返回年度报告")
    }
}
