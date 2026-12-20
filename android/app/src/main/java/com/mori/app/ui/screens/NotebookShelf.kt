package com.mori.app.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.*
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
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import kotlin.math.*
import kotlinx.coroutines.launch

internal const val islandBook = "island"
internal val defaultBooks = listOf(
    "psychological" to "心理手账", islandBook to "动物手账", "physical" to "生理手账"
).map { (id, name) ->
    DiaryNotebooks.first().copy(id = id, name = name, ink = Ink, paper = CreamCard,
        bg = Cream, accent = DeepGreen, line = LineColor, accentSoft = PaleGreen, muted = MutedInk)
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun NotebookShelf(
    books: List<DiaryNotebook>, selected: Int, onSelect: (String) -> Unit,
    onOpen: (String) -> Unit, onAdd: () -> Unit
) {
    val pager = rememberPagerState(initialPage = selected) { books.size }
    val scope = rememberCoroutineScope()
    val current = books[pager.currentPage]
    LaunchedEffect(pager.settledPage) { onSelect(books[pager.settledPage].id) }
    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 10.dp, top = 12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Text("我的手账", Modifier.weight(1f), color = Ink, fontSize = 26.sp, fontWeight = FontWeight.Bold)
            IconButton(onClick = onAdd) { Icon(Icons.Default.AddCircleOutline, "新建手账", tint = DeepGreen) }
        }
        HorizontalDivider(Modifier.padding(18.dp), color = LineColor)
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val width = minOf(maxWidth * .62f, 295.dp)
            HorizontalPager(state = pager, contentPadding = PaddingValues(horizontal = (maxWidth - width) / 2),
                pageSpacing = 0.dp, modifier = Modifier.padding(top = 32.dp, bottom = 22.dp)) { index ->
                val book = books[index]
                val distance = (pager.currentPage - index + pager.currentPageOffsetFraction).coerceIn(-1f, 1f)
                val zoom = 1f - .18f * abs(distance)
                BookCover(book, distance, Modifier.fillMaxWidth().aspectRatio(.76f)
                    .graphicsLayer {
                        scaleX = zoom
                        scaleY = zoom
                        translationX = size.width * distance * .05f
                    }
                    .clickable {
                        if (index == pager.currentPage) onOpen(book.id)
                        else scope.launch { pager.animateScrollToPage(index) }
                    }.semantics { contentDescription = "打开" + book.name })
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            books.indices.filter { abs(it - pager.currentPage) <= 4 }.forEach { index ->
                Box(Modifier.size(7.dp).background(if (pager.currentPage == index) DeepGreen else LineColor, CircleShape))
            }
        }
        Text(current.name, Modifier.clickable { onOpen(current.id) }.padding(top = 20.dp, bottom = 6.dp),
            fontSize = 21.sp, fontWeight = FontWeight.SemiBold, color = Ink)
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (current.id == islandBook) Icon(Icons.Default.Lock, null, Modifier.size(16.dp), tint = MutedInk)
            Text(when (current.id) {
                islandBook -> " 只读"
                "physical" -> "生理搭子 · 身体与作息"
                "psychological" -> "心理搭子 · 心情与感受"
                else -> "我的手账"
            }, color = MutedInk, fontSize = 14.sp)
        }
        HorizontalDivider(Modifier.padding(horizontal = 24.dp, vertical = 18.dp), color = LineColor)
        OutlinedButton(onClick = onAdd, modifier = Modifier.fillMaxWidth(.8f).height(50.dp),
            border = BorderStroke(1.dp, DeepGreen)) {
            Icon(Icons.Default.Add, null, tint = DeepGreen)
            Text(" 新建手账", color = DeepGreen, fontSize = 16.sp)
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun BookCover(book: DiaryNotebook, distance: Float, modifier: Modifier) {
    val shape = RoundedCornerShape(4.dp, 16.dp, 16.dp, 4.dp)
    val color = when (book.id) {
        "physical" -> Color(0xffadc88e)
        "psychological" -> Color(0xffe98484)
        islandBook -> Color(0xff9bccea)
        else -> book.cover.first()
    }
    val ink = when (book.id) {
        "psychological" -> Color(0xff611e20)
        islandBook -> Color(0xff36291e)
        else -> Color(0xff233819)
    }
    BoxWithConstraints(modifier.shadow(6.dp, shape).background(color, shape), contentAlignment = Alignment.Center) {
        Row(Modifier.fillMaxHeight().align(Alignment.CenterStart).padding(start = 9.dp)) {
            Spacer(Modifier.width(2.dp).fillMaxHeight().background(ink.copy(alpha = .25f)))
            Spacer(Modifier.width(4.dp).fillMaxHeight().background(Color.White.copy(alpha = .32f)))
        }
        if (book.id == islandBook) {
            val radius = maxWidth * .377f
            val side = maxWidth * .151f
            islandIds.forEachIndexed { i, id ->
                val angle = (i + .5) * PI / 8
                AnimalArt(id, Modifier.offset(x = radius * sin(angle).toFloat(),
                    y = -radius * cos(angle).toFloat()).size(side))
            }
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text("MORI", Modifier.border(1.dp, ink, CircleShape).padding(horizontal = 9.dp, vertical = 2.dp),
                    color = ink, fontSize = 11.sp, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(5.dp))
                Text("Island\nLife\nJournal", color = ink, textAlign = TextAlign.Center,
                    fontFamily = FontFamily.Serif, fontSize = 19.sp, lineHeight = 22.sp, fontWeight = FontWeight.SemiBold)
            }
        } else {
            Box(Modifier.offset(x = maxWidth * (.33f * distance), y = -maxHeight * .08f)
                .graphicsLayer {
                    scaleX = 1f - .40f * abs(distance)
                    scaleY = scaleX
                }) {
                when (book.id) {
                    "psychological" -> Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Icon(Icons.Default.FavoriteBorder, null, Modifier.size(19.dp), tint = ink)
                        Icon(Icons.Default.MailOutline, null, Modifier.size(55.dp), tint = ink)
                    }
                    "physical" -> SproutPulse(ink)
                    else -> Text(book.emoji, fontSize = 42.sp)
                }
            }
            Column(Modifier.align(Alignment.BottomCenter).padding(bottom = 34.dp, start = 20.dp, end = 12.dp)
                .graphicsLayer { alpha = 1f - abs(distance) },
                horizontalAlignment = Alignment.CenterHorizontally) {
                Text(book.name, color = ink, fontSize = 18.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
                HorizontalDivider(Modifier.width(84.dp).padding(top = 7.dp), color = ink)
            }
        }
    }
}

@Composable
private fun SproutPulse(ink: Color) {
    Canvas(Modifier.size(98.dp, 55.dp)) {
        val x = size.width / 100
        val path = Path().apply {
            moveTo(8*x, 35*x); lineTo(44*x, 35*x); lineTo(49*x, 27*x)
            lineTo(55*x, 50*x); lineTo(63*x, 13*x); lineTo(70*x, 40*x)
            lineTo(74*x, 35*x); lineTo(97*x, 35*x)
            moveTo(23*x, 35*x); lineTo(23*x, 18*x)
            quadraticTo(6*x, 19*x, 3*x, 6*x)
            quadraticTo(18*x, 4*x, 23*x, 18*x)
            quadraticTo(29*x, 3*x, 44*x, 4*x)
            quadraticTo(39*x, 18*x, 23*x, 18*x)
        }
        drawPath(path, ink, style = Stroke(width = 1.7f*x, cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
}
