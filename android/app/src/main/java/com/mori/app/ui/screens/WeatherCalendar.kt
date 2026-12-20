package com.mori.app.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.*
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import com.mori.app.data.*
import com.mori.app.ui.theme.*
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.zIndex
import java.time.LocalDate
import java.time.YearMonth
import kotlin.math.*

private val skies = listOf("晴", "多云", "雨", "雷阵雨", "雪")

@Composable
private fun WeatherIcon(kind: String, modifier: Modifier) {
    Canvas(modifier.semantics { contentDescription = kind }) {
        val unit = size.minDimension / 48f
        val pen = Color(0xFF493329)
        fun point(x: Float, y: Float) = Offset(x*unit, y*unit)
        fun line(a: Offset, b: Offset, color: Color = pen) =
            drawLine(color, a, b, 1.7f*unit, StrokeCap.Round)
        fun face(x: Float, y: Float) {
            for (dx in listOf(-5f, 5f)) drawCircle(pen, 1.3f*unit, point(x+dx, y))
            drawArc(pen, 12f, 156f, false, point(x-3,y), Size(6*unit, 5*unit), style = Stroke(1.4f*unit))
        }
        if (kind == "晴" || kind == "多云") {
            val center = if (kind == "晴") point(24f,24f) else point(18f,19f)
            val radius = (if (kind == "晴") 14 else 10)*unit
            repeat(8) {
                val angle = PI * it / 4
                val ray = Offset(cos(angle).toFloat(), sin(angle).toFloat())
                line(center + ray*(radius+3*unit), center + ray*(radius+7*unit))
            }
            drawCircle(Color(0xFFFFD26A), radius, center)
            drawCircle(pen, radius, center, style = Stroke(1.7f*unit))
            if (kind == "晴") face(24f,22f)
        }
        if (kind == "晴") return@Canvas
        val cloud = Path().apply {
            moveTo(12f,31f)
            cubicTo(1f,31f, 1f,14f, 13f,15f)
            cubicTo(16f,4f, 31f,4f, 34f,15f)
            cubicTo(46f,14f, 48f,31f, 36f,31f)
            close()
            transform(Matrix().apply { scale(unit,unit) })
            if (kind == "多云") translate(point(1f,10f))
        }
        val fill = when (kind) {
            "雨" -> Color(0xffb9c9d6)
            "雷阵雨" -> Color(0xffb4a6ad)
            else -> Color(0xfffffbeb)
        }
        drawPath(cloud, fill)
        drawPath(cloud, pen, style = Stroke(1.7f*unit))
        if (kind == "雨" || kind == "雪") {
            face(24f,20f)
            val blue = Color(0xff6198b9)
            for (x in listOf(13f,24f,35f)) {
                if (kind == "雨") line(point(x,35f), point(x-3,41f),blue)
                else repeat(3) {
                    val ray = Offset(cos(PI*it/3).toFloat(),sin(PI*it/3).toFloat()) * (4*unit)
                    line(point(x,39f)-ray,point(x,39f)+ray,blue)
                }
            }
        }
        if (kind == "雷阵雨") {
            val bolt = Path().apply {
                moveTo(21*unit,28*unit); lineTo(31*unit,28*unit); lineTo(25*unit,34*unit)
                lineTo(31*unit,34*unit); lineTo(17*unit,46*unit); lineTo(21*unit,37*unit)
                lineTo(16*unit,37*unit); close()
            }
            drawPath(bolt, Color(0xffffcc59))
            drawPath(bolt, pen, style = Stroke(1.5f*unit, join = StrokeJoin.Round))
        }
    }
}

@Composable
internal fun DateStepper(label: String, previous: () -> Unit, next: (() -> Unit)?, reset: () -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween) {
        IconButton(previous) { Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft,"上一页", tint = DeepGreen) }
        Text(label, Modifier.clickable(onClickLabel = "回到今天", onClick = reset).padding(8.dp),
            fontSize = 21.sp, color = Ink, fontWeight = FontWeight.Bold)
        IconButton(onClick = { next?.invoke() }, enabled = next != null) {
            Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight,"下一页", tint = if (next == null) LineColor else DeepGreen)
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun WeatherCalendar(
    book: String, month: YearMonth, prefs: LocalDiaryPrefs,
    pages: List<JournalEntry>, categories: List<JournalCategory>, anniversaries: Set<String>,
    onOpen: (String) -> Unit, onLongPress: (String) -> Unit
) = key(month, book) {
    val animals = book == islandBook
    val cells = remember { mutableMapOf<String,Rect>() }
    val marks = remember { mutableStateMapOf<String,Set<String>>().apply {
        for (i in 1..month.lengthOfMonth()) {
            val day = month.atDay(i).toString()
            put(day, prefs.weather(book, day))
        }
    } }
    val today = Clock.today()
    var selected by remember { mutableStateOf(if (today.startsWith(month.toString())) today else month.atDay(1).toString()) }
    var hover by remember { mutableStateOf<String?>(null) }
    var manage by remember { mutableStateOf<String?>(null) }
    fun change(day:String, kind:String, toggle:Boolean) {
        val current = marks[day].orEmpty()
        val updated = if (toggle && kind in current) current - kind else current + kind
        marks[day] = updated
        prefs.setWeather(book, day, updated)
        selected = day
    }
    val offset = month.atDay(1).dayOfWeek.value - 1
    val entries = pages.groupBy { it.day }
    val weeks = (offset + month.lengthOfMonth() + 6) / 7
    val screen = androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp.dp
    val rowHeight = ((screen - 455.dp) / weeks).coerceIn(67.dp, 94.dp)
    Row(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
        "一二三四五六日".forEach { label ->
            Box(Modifier.weight(1f), contentAlignment = Alignment.Center) {
                Text(label.toString(), color = MutedInk, fontWeight = FontWeight.SemiBold)
            }
        }
    }
    HorizontalDivider(color = LineColor)
    repeat(weeks) { row ->
        Row {
            repeat(7) { col ->
                val number = 1 + row*7 + col - offset
                val modifier = Modifier.weight(1f).height(rowHeight)
                if (number !in 1..month.lengthOfMonth()) {
                    Spacer(modifier)
                } else {
                    val day = month.atDay(number).toString()
                    val stickers = marks[day].orEmpty()
                    val items = entries[day].orEmpty()
                    val shade = when (day) {
                        hover -> LeafGreen
                        selected -> PaleGreen
                        else -> Color.Transparent
                    }
                    Column(modifier.onGloballyPositioned { cells[day] = it.boundsInRoot() }
                        .padding(1.dp).clip(RoundedCornerShape(11.dp)).background(shade)
                        .combinedClickable(onClick = { selected = day; onOpen(day) },
                            onLongClick = if (animals) null else ({ selected = day; onLongPress(day) }))
                        .semantics { contentDescription = day },
                        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
                        Text(number.toString(), fontSize = 18.sp, color = if (day == today) DeepGreen else Ink,
                            fontWeight = if (day == today) FontWeight.Black else FontWeight.SemiBold)
                        if (!animals) {
                            Row(Modifier.height(29.dp), verticalAlignment = Alignment.CenterVertically) {
                                stickers.take(2).forEach { WeatherIcon(it, Modifier.size(if (stickers.size == 1) 29.dp else 17.dp)) }
                                if (stickers.size > 2) Text("+", fontSize = 10.sp, color = Ink)
                                if (day in anniversaries && stickers.isEmpty()) Icon(Icons.Default.Star, "纪念日", Modifier.size(15.dp), tint = WarmOrange)
                            }
                            val todos = items.flatMap { it.todos }
                            if (todos.isEmpty() && items.isNotEmpty()) Box(Modifier.size(5.dp).background(DeepGreen, CircleShape))
                            todos.take(3).forEach { todo ->
                                val color = categoryColor(categories.find { it.id == todo.categoryId })
                                Box(Modifier.padding(top = 1.dp).fillMaxWidth(.82f).height(3.dp)
                                    .background(color.copy(alpha = if (todo.done) .45f else 1f), CircleShape))
                            }
                        }
                    }
                }
            }
        }
    }
    if (!animals) {
        HorizontalDivider(color = LineColor)
        Box(Modifier.fillMaxWidth().padding(top = 10.dp), contentAlignment = Alignment.Center) {
            Text("拖到日期上", color = MutedInk, fontSize = 13.sp)
        }
        Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            skies.forEach { kind ->
                var shift by remember { mutableStateOf(Offset.Zero) }
                var origin by remember { mutableStateOf(Offset.Zero) }
                val dragging = shift != Offset.Zero
                Box(Modifier.weight(1f).height(52.dp).zIndex(if (dragging) 1f else 0f)
                    .onGloballyPositioned { origin = it.positionInRoot() }
                    .pointerInput(kind) {
                        detectDragGestures(
                            onDragStart = { start -> shift = start - Offset(size.width/2f, size.height/2f) },
                            onDragEnd = {
                                hover?.let { change(it, kind, false) }
                                shift = Offset.Zero; hover = null
                            },
                            onDragCancel = { shift = Offset.Zero; hover = null }
                        ) { event, delta ->
                            event.consume()
                            shift += delta
                            hover = cells.entries.firstOrNull { it.value.contains(origin + event.position) }?.key
                        }
                    }.clickable { change(selected, kind, true) },
                    contentAlignment = Alignment.Center) {
                    WeatherIcon(kind, Modifier.size(46.dp).graphicsLayer {
                        translationX = shift.x; translationY = shift.y
                        scaleX = if (dragging) 1.18f else 1f; scaleY = scaleX
                    })
                }
            }
            IconButton(onClick = { manage = selected }) {
                Icon(Icons.Default.AddCircleOutline, "管理天气贴纸", tint = DeepGreen)
            }
        }
        manage?.let { day ->
            AlertDialog(onDismissRequest = { manage = null }, title = { Text("$day 天气贴纸") },
                text = {
                    Column {
                        skies.forEach { kind ->
                            Row(Modifier.fillMaxWidth().clickable { change(day, kind, true) },
                                verticalAlignment = Alignment.CenterVertically) {
                                WeatherIcon(kind,Modifier.size(32.dp))
                                Text(kind, Modifier.weight(1f).padding(8.dp))
                                Checkbox(kind in marks[day].orEmpty(), { change(day, kind, true) })
                            }
                        }
                    }
                }, confirmButton = { TextButton({ manage = null }) { Text("完成") } })
        }
    }
}
