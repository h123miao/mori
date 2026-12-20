package com.mori.app.ui.screens

import android.Manifest
import android.app.DatePickerDialog
import android.content.pm.PackageManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.LineBreak
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.OnboardingAnswers
import com.mori.app.data.WelcomeResponses
import com.mori.app.data.islandIds
import com.mori.app.data.welcomeSurvey
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import kotlin.math.*

private val Paper = Color(0xFFFBF8EF)
private val Pine = Color(0xFF284A39)
private val Sage = Color(0xFF67795F)
private val Olive = Color(0xFF738957)
private val Mist = Color(0xFFE6EAD9)

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun OnboardingScreen(
    initialDisplayName: String = "MORI 用户",
    realMode: Boolean = false,
    onFinish: (displayName: String, skipped: Boolean, draft: String, answers: OnboardingAnswers) -> Unit
) {
    var step by rememberSaveable { mutableIntStateOf(0) }
    var nickname by rememberSaveable { mutableStateOf(initialDisplayName.takeUnless { it == "MORI 用户" }.orEmpty()) }
    var birthday by rememberSaveable { mutableStateOf("") }
    var marks by rememberSaveable { mutableStateOf(LongArray(welcomeSurvey.size)) }
    val context = LocalContext.current
    val focus = LocalFocusManager.current
    val coarse = Manifest.permission.ACCESS_COARSE_LOCATION
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        if (step == 3) step++
    }
    val question = welcomeSurvey.getOrNull(step)
    val number = step + 1
    val selected = marks.getOrNull(step) ?: 0L
    val count = java.lang.Long.bitCount(selected)
    val canAdvance = when (number) {
        1 -> nickname.isNotBlank()
        2 -> birthday.isNotEmpty()
        4 -> true
        else -> selected != 0L || question == null
    }
    fun back() {
        focus.clearFocus()
        if (step > 0) step--
    }
    fun next() {
        if (!canAdvance) return
        focus.clearFocus()
        if (question == null) {
            val result = WelcomeResponses(marks)
            val chapter = result.chapter()
            onFinish(nickname.trim(), chapter.isBlank(), chapter, result.answers(birthday))
        } else if (number == 4 && context.checkSelfPermission(coarse) != PackageManager.PERMISSION_GRANTED) {
            permission.launch(coarse)
        } else step++
    }
    BackHandler(step > 0) { back() }

    Box(Modifier.fillMaxSize().background(Paper)) {
        PaperSprigs()
        Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding().padding(horizontal = 20.dp),
            horizontalAlignment = Alignment.CenterHorizontally) {
            Wordmark()
            Box(Modifier.fillMaxWidth().height(48.dp), contentAlignment = Alignment.Center) {
                if (step > 0) IconButton(onClick = ::back, modifier = Modifier.align(Alignment.CenterStart)
                    .background(Mist.copy(alpha = .72f), CircleShape)) {
                    Icon(Icons.AutoMirrored.Rounded.ArrowBack, "上一题", tint = Pine, modifier = Modifier.size(21.dp))
                }
                if (question != null) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text("$number / ${welcomeSurvey.size}", color = Sage, fontSize = 12.sp)
                        Spacer(Modifier.height(6.dp))
                        Box(Modifier.width(112.dp).height(4.dp).clip(CircleShape).background(Mist)) {
                            Box(Modifier.fillMaxHeight().fillMaxWidth(number.toFloat() / welcomeSurvey.size)
                                .clip(CircleShape).background(Pine))
                        }
                    }
                    if (step > 0) TextButton(onClick = {
                        if (number == 2) birthday = ""
                        marks = marks.copyOf().also { it[step] = 0 }
                        step++
                    }, modifier = Modifier.align(Alignment.CenterEnd)) {
                        Text("跳过", color = Sage)
                    }
                }
            }
            key(step) {
                if (question == null) {
                    WelcomeCircle(nickname.trim(), Modifier.weight(1f), realMode)
                } else {
                    Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
                        horizontalAlignment = Alignment.CenterHorizontally) {
                        Spacer(Modifier.height(32.dp))
                        val title = if (number == 9) question.title.replace("感情连接", "\n感情连接") else question.title
                        Text(title, style = LocalTextStyle.current.copy(lineBreak = LineBreak.Heading), color = Pine, fontSize = 27.sp, fontWeight = FontWeight.Bold,
                            lineHeight = 38.sp, textAlign = TextAlign.Center,
                            modifier = Modifier.padding(horizontal = 5.dp).semantics { heading() })
                        Spacer(Modifier.height(10.dp))
                        val hint = when (number) {
                            1 -> "在森屿岛，大家都这样称呼你"
                            2 -> "选择年、月、日，生日仅保存在本机"
                            3 -> "请选择一项，仅保存在本机"
                            4 -> "你可以自己决定是否开启"
                            5 -> "选择符合你的，可多选 · 已选 $count 项"
                            else -> if (question.limit == 3) "最多选 3 项 · 已选 $count 项" else "选一个最符合你感受的答案"
                        }
                        Text(hint, fontSize = 15.sp, color = Sage, textAlign = TextAlign.Center)
                        Spacer(Modifier.height(32.dp))
                        Spacer(Modifier.weight(1f))
                        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                            when (number) {
                                1 -> OutlinedTextField(
                                    value = nickname,
                                    onValueChange = { if (it.length <= 32) nickname = it },
                                    singleLine = true, placeholder = { Text("输入你的名字或昵称", color = Sage) },
                                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
                                    keyboardActions = KeyboardActions(onNext = { next() }),
                                    textStyle = TextStyle(color = Pine, fontSize = 20.sp, textAlign = TextAlign.Center),
                                    shape = CircleShape, modifier = Modifier.fillMaxWidth(.93f),
                                    colors = OutlinedTextFieldDefaults.colors(
                                        focusedBorderColor = Olive, unfocusedBorderColor = Color(0xFFDADCCB),
                                        focusedContainerColor = Color.White, unfocusedContainerColor = Color.White,
                                        cursorColor = Pine
                                    )
                                )
                                2 -> BirthdayField(birthday) { birthday = it }
                                4 -> Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                    Icon(Icons.Rounded.LocationOn, null, tint = Olive, modifier = Modifier.size(52.dp))
                                    Spacer(Modifier.height(20.dp))
                                    Text("MORI 希望用大致位置，帮你发现附近的活动、美食和新鲜事。", fontSize = 18.sp,
                                        lineHeight = 30.sp, color = Pine, textAlign = TextAlign.Center,
                                        modifier = Modifier.padding(horizontal = 18.dp))
                                    Spacer(Modifier.height(14.dp))
                                    Text("点「继续」申请大致位置权限。\n拒绝或跳过也能继续使用。", color = Sage,
                                        fontSize = 14.sp, lineHeight = 23.sp, textAlign = TextAlign.Center)
                                }
                                else -> FlowRow(
                                    Modifier.fillMaxWidth().padding(horizontal = 2.dp, vertical = 6.dp),
                                    horizontalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterHorizontally),
                                    verticalArrangement = Arrangement.spacedBy(14.dp),
                                    maxItemsInEachRow = if (number == 3) 1 else 2
                                ) {
                                    question.choices.forEachIndexed { i, text ->
                                        val active = selected and (1L shl i) != 0L
                                        val possible = question.toggle(selected, i)
                                        val ownLine = number == 7 && i < 2
                                        Box(if (ownLine) Modifier.fillMaxWidth() else Modifier, contentAlignment = Alignment.Center) {
                                            AnswerChip(text, active, enabled = possible != selected, single = question.limit == 1) {
                                                marks = marks.copyOf().also { it[step] = possible }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        Spacer(Modifier.weight(1f))
                        Spacer(Modifier.height(44.dp))
                    }
                }
            }
            Button(onClick = ::next, enabled = canAdvance, shape = CircleShape,
                modifier = Modifier.padding(vertical = 20.dp).widthIn(max = 260.dp).fillMaxWidth(.90f).heightIn(min = 60.dp),
                colors = ButtonDefaults.buttonColors(containerColor = Pine, contentColor = Color.White,
                    disabledContainerColor = Color(0xFFDDE4D4), disabledContentColor = Color(0xFF6A7761))) {
                Text(if (question == null) "选择我的搭子" else "继续", fontSize = 19.sp, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

@Composable
private fun BirthdayField(birthday: String, change: (String) -> Unit) {
    val context = LocalContext.current
    val value = if (birthday.isBlank()) null else LocalDate.parse(birthday)
    Surface(onClick = {
        val start = value ?: LocalDate.of(2000, 1, 1)
        DatePickerDialog(context, { _, y, m, d -> change(LocalDate.of(y, m + 1, d).toString()) },
            start.year, start.monthValue - 1, start.dayOfMonth).apply {
            datePicker.maxDate = System.currentTimeMillis()
            show()
        }
    }, color = Color.White, shape = CircleShape, shadowElevation = 2.dp) {
        Row(Modifier.padding(horizontal = 28.dp, vertical = 18.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.CalendarMonth, null, tint = Olive)
            Spacer(Modifier.width(14.dp))
            Text(value?.format(DateTimeFormatter.ofPattern("yyyy 年 M 月 d 日")) ?: "选择生日",
                fontSize = 18.sp, color = Pine)
        }
    }
}

@Composable
private fun AnswerChip(text: String, active: Boolean, enabled: Boolean, single: Boolean, choose: () -> Unit) {
    Row(Modifier.widthIn(min = 110.dp).shadow(if (active) 3.dp else 1.dp, CircleShape,
            ambientColor = Olive, spotColor = Olive).clip(CircleShape)
        .background(if (active) Olive else Color.White)
        .semantics { selected = active }
        .clickable(enabled = enabled, role = if (single) Role.RadioButton else Role.Checkbox, onClick = choose)
        .padding(horizontal = if (active) 12.dp else 23.dp, vertical = 13.dp), horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically) {
        if (active) {
            Icon(Icons.Rounded.Check, null, tint = Color.White, modifier = Modifier.size(17.dp))
            Spacer(Modifier.width(5.dp))
        }
        Text(text, color = if (active) Color.White else if (enabled) Pine else Color(0xFF919989),
            fontWeight = FontWeight.Medium, textAlign = TextAlign.Center, fontSize = 16.sp)
    }
}

@Composable
private fun Wordmark() {
    Row(Modifier.height(62.dp), verticalAlignment = Alignment.CenterVertically) {
        Canvas(Modifier.size(28.dp)) {
            val u = size.width / 28
            drawLine(Pine, Offset(13*u, 23*u), Offset(15*u, 11*u), 2*u)
            rotate(-44f, Offset(8*u, 14*u)) {
                drawOval(Pine, Offset(4*u, 7*u), Size(8*u, 14*u))
            }
            rotate(43f, Offset(19*u, 9*u)) {
                drawOval(Olive, Offset(14.5f*u, 1*u), Size(9*u, 16*u))
            }
        }
        Spacer(Modifier.width(6.dp))
        Text("MORI", fontSize = 22.sp, fontWeight = FontWeight.Bold, letterSpacing = 3.sp, color = Pine)
    }
}

@Composable
private fun PaperSprigs() {
    Canvas(Modifier.fillMaxSize()) {
        for (side in listOf(1, -1)) {
            val base = if (side == 1) 0f else size.width
            val u = 1.dp.toPx()
            val tint = Olive.copy(alpha = .13f)
            val foot = Offset(base - side*6*u, size.height)
            drawLine(tint, foot, foot + Offset(side*48*u, -125*u), u)
            for (i in 0..6) {
                val x = if (i % 2 == 0) 1 else -1
                val p = foot + Offset(side*(i*6 + 7 + x*10)*u, -(i*16 + 30)*u)
                rotate(side*(18f + 38f*x), p) {
                    drawOval(tint, p - Offset(7*u, 19*u), Size(14*u, 38*u))
                }
            }
        }
    }
}

@Composable
private fun WelcomeCircle(name: String, modifier: Modifier, realMode: Boolean) {
    Column(modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
        BoxWithConstraints(Modifier.widthIn(max = 430.dp).fillMaxWidth().aspectRatio(1f),
            contentAlignment = Alignment.Center) {
            Canvas(Modifier.fillMaxSize()) {
                drawCircle(Brush.radialGradient(listOf(Color.White, Mist.copy(alpha = .45f), Color.Transparent),
                    radius = size.minDimension / 2))
            }
            val r = maxWidth * .42f
            islandIds.forEachIndexed { i, id ->
                val angle = 2 * PI * i / islandIds.size - PI / 2
                AnimalArt(id, Modifier.offset(x = r * cos(angle).toFloat(), y = r * sin(angle).toFloat())
                    .size(maxWidth * .155f))
            }
            Text(name, Modifier.fillMaxWidth(.61f).semantics { heading() }, fontWeight = FontWeight.Bold,
                fontSize = when { name.length <= 6 -> 34.sp; name.length <= 12 -> 26.sp; else -> 18.sp },
                textAlign = TextAlign.Center, color = Pine, maxLines = 4, overflow = TextOverflow.Ellipsis)
        }
        Spacer(Modifier.height(28.dp))
        Text("HELLO MORI！", color = Pine, fontWeight = FontWeight.Bold, fontSize = 32.sp,
            letterSpacing = 1.sp, textAlign = TextAlign.Center)
        Spacer(Modifier.height(12.dp))
        Text(if (realMode) "继续后，第 5 至 16 题中你愿意分享的回答将保存到服务端的心理日记里。"
            else "选两位岛民，一起开启岛上的生活吧。", fontSize = 15.sp,
            textAlign = TextAlign.Center, color = Sage, modifier = Modifier.padding(horizontal = 18.dp))
    }
}
