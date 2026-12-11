package com.mori.app.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.ReportRow
import com.mori.app.ui.theme.ChipGreen
import com.mori.app.ui.theme.ChipOrange
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.Ink
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MintText
import com.mori.app.ui.theme.MutedInk
import com.mori.app.ui.theme.PaleGreen
import com.mori.app.ui.theme.WarmOrange

@Composable
fun SectionTitle(title: String, modifier: Modifier = Modifier) {
    Row(modifier = modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Box(
            Modifier.size(width = 4.dp, height = 18.dp)
                .clip(RoundedCornerShape(2.dp))
                .background(DeepGreen)
        )
        Spacer(Modifier.width(8.dp))
        Text(title, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = Ink)
    }
}

@Composable
fun DemoBadge(text: String = "示例数据") {
    Box(
        Modifier.clip(RoundedCornerShape(10.dp)).background(PaleGreen).padding(horizontal = 8.dp, vertical = 2.dp)
    ) {
        Text(text, fontSize = 11.sp, color = MintText)
    }
}

@Composable
fun SourceTag(source: String?) {
    if (source == null) return
    val (label, bg, fg) = when {
        source.contains("demo") -> Triple("示例数据", PaleGreen, MintText)
        source.contains("wearable") -> Triple("手表记录", PaleGreen, MintText)
        source.contains("chat") -> Triple("与阿衡的聊天", ChipOrange, WarmOrange)
        source.contains("self") -> Triple("自述与聊天", ChipOrange, WarmOrange)
        else -> Triple(source, ChipGreen, MintText)
    }
    Box(Modifier.clip(RoundedCornerShape(8.dp)).background(bg).padding(horizontal = 6.dp, vertical = 2.dp)) {
        Text(label, fontSize = 10.sp, color = fg)
    }
}

@Composable
fun StatusChip(status: String) {
    val (label, bg, fg) = when (status) {
        "completed" -> Triple("已完成", ChipGreen, MintText)
        "skipped" -> Triple("已跳过", ChipOrange, WarmOrange)
        else -> Triple("待确认", ChipOrange, WarmOrange)
    }
    Box(Modifier.clip(RoundedCornerShape(10.dp)).background(bg).padding(horizontal = 10.dp, vertical = 3.dp)) {
        Text(label, fontSize = 11.sp, color = fg, fontWeight = FontWeight.Medium)
    }
}

@Composable
fun ScopeTabs(scope: String, onScopeChange: (String) -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(20.dp)).padding(4.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp)
    ) {
        ScopeTab("生理报告", "physical", scope, DeepGreen, onScopeChange, Modifier.weight(1f))
        ScopeTab("心理报告", "psychological", scope, WarmOrange, onScopeChange, Modifier.weight(1f))
    }
}

@Composable
private fun ScopeTab(
    label: String, value: String, current: String, activeColor: Color,
    onClick: (String) -> Unit, modifier: Modifier
) {
    val active = current == value
    Box(
        modifier.clip(RoundedCornerShape(16.dp))
            .background(if (active) activeColor else Color.Transparent)
            .clickable { onClick(value) }
            .padding(vertical = 9.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(label, fontSize = 14.sp, fontWeight = FontWeight.Medium,
            color = if (active) Color.White else MutedInk)
    }
}

@Composable
fun ReportTable(rows: List<ReportRow>, header: Pair<String, String> = "指标" to "记录") {
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
            .background(CreamCard).border(1.dp, LineColor, RoundedCornerShape(12.dp))
    ) {
        Row(Modifier.fillMaxWidth().background(PaleGreen).padding(horizontal = 14.dp, vertical = 10.dp)) {
            Text(header.first, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = MintText,
                modifier = Modifier.weight(1f))
            Text(header.second, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = MintText,
                modifier = Modifier.weight(1f), textAlign = TextAlign.End)
        }
        rows.forEachIndexed { index, row ->
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 11.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(row.label, fontSize = 14.sp, color = Ink, modifier = Modifier.weight(1f))
                Row(Modifier.weight(1f), horizontalArrangement = Arrangement.End,
                    verticalAlignment = Alignment.CenterVertically) {
                    // 缺失指标显式标注，而不是留空或显示 "null"
                    Text(
                        row.value ?: "暂无记录",
                        fontSize = 14.sp,
                        color = if (row.value == null) MutedInk else Ink,
                        textAlign = TextAlign.End
                    )
                    Spacer(Modifier.width(6.dp))
                    SourceTag(row.source)
                }
            }
            if (index < rows.lastIndex) {
                Box(Modifier.fillMaxWidth().height(1.dp).background(LineColor))
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BackTopBar(title: String, subtitle: String? = null, onBack: () -> Unit, actions: @Composable RowScope.() -> Unit = {}) {
    TopAppBar(
        title = {
            Column {
                Text(title, fontSize = 18.sp, fontWeight = FontWeight.SemiBold, color = Ink)
                subtitle?.let { Text(it, fontSize = 11.sp, color = MutedInk) }
            }
        },
        navigationIcon = {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回", tint = Ink)
            }
        },
        actions = actions,
        colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.Transparent)
    )
}
