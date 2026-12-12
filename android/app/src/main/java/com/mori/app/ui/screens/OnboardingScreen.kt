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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.OnboardingAnswers
import com.mori.app.ui.components.DemoBadge
import com.mori.app.ui.theme.Cream
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.Ink
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MutedInk
import com.mori.app.ui.theme.PaleGreen

private val MOODS = listOf("平静", "有点累", "开心", "焦虑", "专注")
private val INTERESTS = listOf("阅读", "摄影", "运动", "音乐", "科研", "旅行", "追剧", "烹饪")
private val RESEARCH = listOf("人工智能", "心理学", "生物", "经济", "文学", "暂未确定")
private val CONCERNS = listOf("学业压力", "经济压力", "情感困扰", "社交焦虑", "睡眠问题")
private val SPORTS = listOf("散步", "跑步", "球类", "瑜伽", "几乎没有")
private val PRESSURE_LEVELS = listOf("无", "轻度", "中度", "较重")

/**
 * 四步问卷。修复项：全跳过时不得写入"平静/reading/科研/散步"等默认值。
 * 每步是否作答用 answered 标记，草稿由真实选择动态生成，未答则写"（已跳过）"。
 */
@Composable
fun OnboardingScreen(
    initialDisplayName: String = "MORI 用户",
    realMode: Boolean = false,
    onFinish: (displayName: String, skipped: Boolean, draft: String, answers: OnboardingAnswers) -> Unit
) {
    var step by remember { mutableIntStateOf(0) }
    var nickname by remember { mutableStateOf(initialDisplayName) }
    var mood by remember { mutableStateOf<String?>(null) }
    var interests by remember { mutableStateOf(setOf<String>()) }
    var research by remember { mutableStateOf(setOf<String>()) }
    var concerns by remember { mutableStateOf(setOf<String>()) }
    var sports by remember { mutableStateOf(setOf<String>()) }
    var emotionalPressure by remember { mutableStateOf<String?>(null) }
    var financialPressure by remember { mutableStateOf<String?>(null) }
    var heightText by remember { mutableStateOf("") }
    var weightText by remember { mutableStateOf("") }
    var draftEdited by remember { mutableStateOf<String?>(null) }
    var answeredAny by remember { mutableStateOf(false) }

    val draft = draftEdited ?: buildDraft(mood, interests, research, concerns, sports)

    fun buildAnswers() = OnboardingAnswers(
        mood = mood,
        interests = interests.toList(),
        researchTopics = research.toList(),
        concerns = concerns.toList(),
        emotionalPressure = emotionalPressure,
        financialPressure = financialPressure,
        favoriteSports = sports.toList(),
        heightCm = heightText.toDoubleOrNull(),
        weightKg = weightText.toDoubleOrNull()
    )

    Column(Modifier.fillMaxSize().background(Cream).padding(20.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("MORI", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = DeepGreen)
        Spacer(Modifier.height(4.dp))
        Text("双 AI 搭子 · 认识你自己", fontSize = 13.sp, color = MutedInk)
        if (realMode) {
            Spacer(Modifier.height(8.dp))
            DemoBadge("真实服务模式：确认后会向 8000 建立会话，失败会停在可重试状态")
        }
        Spacer(Modifier.height(18.dp))
        Row {
            repeat(5) { index ->
                Box(Modifier.height(4.dp).weight(1f).clip(RoundedCornerShape(2.dp))
                    .background(if (index <= step) DeepGreen else LineColor))
                if (index < 4) Spacer(Modifier.width(4.dp))
            }
        }
        Spacer(Modifier.height(24.dp))

        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            when (step) {
                0 -> OnboardStep("此刻的状态", "先给自己一个标签，稍后可以改。") {
                    LabeledField("怎么称呼你", nickname) { nickname = it }
                    ChoiceChips("心情（可跳过）", MOODS, mood?.let { setOf(it) } ?: emptySet()) {
                        mood = it; answeredAny = true
                    }
                }
                1 -> OnboardStep("兴趣与科研方向", "选几个你愿意聊的话题，可跳过。") {
                    ChoiceChips("兴趣", INTERESTS, interests) { interests = toggle(interests, it); answeredAny = true }
                    ChoiceChips("科研方向", RESEARCH, research) { research = toggle(research, it); answeredAny = true }
                }
                2 -> OnboardStep("压力与情绪", "这部分可以跳过，不会强迫回答。") {
                    ChoiceChips("最近在意的事", CONCERNS, concerns) { concerns = toggle(concerns, it); answeredAny = true }
                    Spacer(Modifier.height(8.dp))
                    ChoiceChips("情感压力（可跳过）", PRESSURE_LEVELS, emotionalPressure?.let { setOf(it) } ?: emptySet()) {
                        emotionalPressure = it; answeredAny = true
                    }
                    ChoiceChips("经济压力（可跳过）", PRESSURE_LEVELS, financialPressure?.let { setOf(it) } ?: emptySet()) {
                        financialPressure = it; answeredAny = true
                    }
                    Text("敏感项可跳过，之后在日记里自愿补充。", fontSize = 12.sp, color = MutedInk)
                }
                3 -> OnboardStep("运动与基础生理", "这些信息只进入健康档案，可跳过。") {
                    ChoiceChips("喜欢的运动", SPORTS, sports) { sports = toggle(sports, it); answeredAny = true }
                    Spacer(Modifier.height(8.dp))
                    LabeledField("身高 cm（可跳过）", heightText) { heightText = it; answeredAny = true }
                    LabeledField("体重 kg（可跳过）", weightText) { weightText = it; answeredAny = true }
                }
                else -> {
                    Text("第一章 · 认识自己", fontSize = 19.sp, fontWeight = FontWeight.Bold, color = Ink)
                    Spacer(Modifier.height(6.dp))
                    DemoBadge(if (answeredAny) "AI 草稿 · 基于你的选择 · 可编辑" else "AI 草稿 · 全部跳过 · 可编辑")
                    Spacer(Modifier.height(12.dp))
                    OutlinedTextField(
                        value = draft, onValueChange = { draftEdited = it },
                        modifier = Modifier.fillMaxWidth().height(190.dp), shape = RoundedCornerShape(12.dp)
                    )
                    Spacer(Modifier.height(8.dp))
                    Text("确认后进入心理日记，草稿将保存为可编辑条目。", fontSize = 12.sp, color = MutedInk)
                }
            }
        }

        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            if (step > 0) TextButton(onClick = { step-- }, Modifier.weight(0.6f)) { Text("上一步", color = MutedInk) }
            if (step < 4) {
                TextButton(onClick = { step++ }, Modifier.weight(0.7f)) { Text("跳过", color = MutedInk) }
                Button(onClick = { step++ }, Modifier.weight(1f),
                    colors = ButtonDefaults.buttonColors(containerColor = DeepGreen),
                    shape = RoundedCornerShape(12.dp)) { Text("下一步") }
            } else {
                Button(onClick = { onFinish(nickname, !answeredAny, draft, buildAnswers()) }, Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(containerColor = DeepGreen),
                    shape = RoundedCornerShape(12.dp)) { Text("确认保存，进入心理日记") }
            }
        }
        Spacer(Modifier.height(12.dp))
    }
}

/** 草稿只反映真实作答；未答不写默认值。 */
private fun buildDraft(
    mood: String?, interests: Set<String>, research: Set<String>,
    concerns: Set<String>, sports: Set<String>
): String {
    val lines = mutableListOf("第一章 · 认识自己", "")
    if (mood == null && interests.isEmpty() && research.isEmpty() && concerns.isEmpty() && sports.isEmpty()) {
        lines += "你跳过了这一步。这里先留白——想说的时候，随时回来补充。"
        return lines.joinToString("\n")
    }
    lines += "基于你刚才的选择，先记下这些："
    mood?.let { lines += "· 此刻的状态：$it" }
    if (interests.isNotEmpty()) lines += "· 有兴趣：${interests.joinToString("、")}"
    if (research.isNotEmpty()) lines += "· 科研方向：${research.joinToString("、")}"
    if (concerns.isNotEmpty()) lines += "· 最近在意：${concerns.joinToString("、")}"
    if (sports.isNotEmpty()) lines += "· 喜欢的运动：${sports.joinToString("、")}"
    lines += ""
    lines += "这是草稿，你可以随时修改。AI 不代替你说话。"
    return lines.joinToString("\n")
}

@Composable
private fun OnboardStep(title: String, subtitle: String, content: @Composable () -> Unit) {
    Column {
        Text(title, fontSize = 20.sp, fontWeight = FontWeight.Bold, color = Ink)
        Spacer(Modifier.height(4.dp))
        Text(subtitle, fontSize = 13.sp, color = MutedInk)
        Spacer(Modifier.height(20.dp))
        content()
    }
}

@Composable
private fun LabeledField(label: String, value: String, onChange: (String) -> Unit) {
    var text by remember { mutableStateOf(value) }
    Column {
        Text(label, fontSize = 13.sp, color = MutedInk)
        Spacer(Modifier.height(6.dp))
        OutlinedTextField(value = text, onValueChange = { text = it; onChange(it) },
            modifier = Modifier.fillMaxWidth(), singleLine = true, shape = RoundedCornerShape(10.dp))
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
private fun ChoiceChips(label: String, options: List<String>, selected: Set<String>, onToggle: (String) -> Unit) {
    Column {
        Text(label, fontSize = 13.sp, color = MutedInk)
        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            options.chunked(2).forEach { pair ->
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    pair.forEach { option ->
                        val active = option in selected
                        Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                            .background(if (active) PaleGreen else CreamCard)
                            .border(1.dp, if (active) DeepGreen else LineColor, RoundedCornerShape(10.dp))
                            .clickable { onToggle(option) }.padding(vertical = 10.dp, horizontal = 12.dp),
                            contentAlignment = Alignment.Center) {
                            Text(option, fontSize = 13.sp, color = if (active) DeepGreen else Ink,
                                fontWeight = if (active) FontWeight.Medium else FontWeight.Normal,
                                textAlign = TextAlign.Center)
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(14.dp))
    }
}

private fun toggle(set: Set<String>, item: String): Set<String> =
    if (item in set) set - item else set + item
