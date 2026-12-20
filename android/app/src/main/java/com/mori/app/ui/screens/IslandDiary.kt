package com.mori.app.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.*
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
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
import java.time.LocalDate
import kotlinx.coroutines.delay

@Composable
internal fun JournalHeader(title: String, onBack: () -> Unit, actions: @Composable RowScope.() -> Unit = {}) {
    Box(Modifier.fillMaxWidth().padding(vertical = 8.dp), contentAlignment = Alignment.Center) {
        IconButton(onBack, Modifier.align(Alignment.CenterStart)) {
            Icon(Icons.AutoMirrored.Filled.KeyboardArrowLeft, "返回", tint = DeepGreen)
        }
        Text(title, color = DeepGreen, fontWeight = FontWeight.Bold, fontSize = 21.sp,
            maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
            modifier = Modifier.fillMaxWidth(.52f), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Row(Modifier.align(Alignment.CenterEnd), verticalAlignment = Alignment.CenterVertically, content = actions)
    }
    HorizontalDivider(color = LineColor)
}

@Composable
internal fun IslandDiary(repo: MoriRepository, firstDay: String, onBack: (LocalDate) -> Unit) {
    var date by remember { mutableStateOf(LocalDate.parse(firstDay)) }
    var chosen by remember { mutableStateOf<String?>(null) }
    var expanded by remember(date) { mutableStateOf<String?>(null) }
    var data by remember(date) { mutableStateOf<Island?>(null) }
    var error by remember(date) { mutableStateOf<String?>(null) }
    var retry by remember { mutableIntStateOf(0) }
    var residents by remember { mutableStateOf<Map<String,AnimalOption>>(emptyMap()) }
    var pair by remember { mutableStateOf(listOf<String>()) }
    var showAll by remember { mutableStateOf(false) }
    val today = LocalDate.parse(Clock.today())
    LaunchedEffect(date, retry, repo) {
        error = null
        if (date > today) return@LaunchedEffect
        val animals = repo.listAnimals().getOrNull()
        val buddies = repo.getCompanions().getOrNull()?.sortedBy { it.role }
        if (animals == null || buddies == null) {
            error = "暂时无法读取岛民资料"
            return@LaunchedEffect
        }
        residents = (animals + buddies.map { it.asResident() }).associateBy { it.id }
        pair = buddies.mapNotNull { it.animalId }
        if (pair.size != 2) {
            error = "请先选择两位搭子"
            return@LaunchedEffect
        }
        while (true) {
            val day = date.toString()
            if (repo is ApiRepository) {
                when (val response = repo.island(day)) {
                    is ServiceResult.Ok -> data = response.data
                    is ServiceResult.Err -> { error = response.message; break }
                }
            } else {
                data = previewIsland(day, if (day == Clock.today()) Clock.nowTime() else "23:59", pair,
                    residents, repo.getTasks().getOrNull().orEmpty(), repo.getJournalMonth(day.take(7)).getOrNull()?.entries.orEmpty())
            }
            if (day != Clock.today()) break
            delay(30000)
        }
    }
    val snapshot = data
    fun name(id: String) = snapshot?.names?.get(id) ?: residents[id]?.nameCn ?: id
    val leads = snapshot?.pair?.ifEmpty { pair } ?: pair
    val ids = (leads + islandIds + snapshot?.names.orEmpty().keys).distinct()
    val events = snapshot?.events.orEmpty().filter { chosen == null || chosen in it.actors }
    androidx.activity.compose.BackHandler { onBack(date) }
    Column(Modifier.fillMaxSize().background(Cream).padding(horizontal = 16.dp)) {
        JournalHeader("动物手账", { onBack(date) }) {
            Icon(Icons.Default.Lock, null, Modifier.size(15.dp), tint = MutedInk)
            Text(" 只读", color = MutedInk, fontSize = 13.sp)
        }
        DateStepper("${date.monthValue}月${date.dayOfMonth}日", { date = date.minusDays(1) },
            if (date < today) ({ date = date.plusDays(1) }) else null, { date = today })
        Row(verticalAlignment = Alignment.CenterVertically) {
            Row(Modifier.weight(1f).horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                Tag("全部", chosen == null) { chosen = null }
                (leads + listOfNotNull(chosen)).distinct().forEach { id ->
                    Tag(name(id), chosen == id) { chosen = id }
                }
            }
            IconButton({ showAll = true }) { Icon(Icons.Default.FilterList, "筛选岛民", tint = DeepGreen) }
        }
        if (showAll) AlertDialog(onDismissRequest = { showAll = false }, title = { Text("选择岛民") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    ids.forEach { id ->
                        Row(Modifier.fillMaxWidth().clickable { chosen = id; showAll = false }.padding(6.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            AnimalArt(id, Modifier.size(40.dp))
                            Text(name(id), Modifier.padding(start = 12.dp), color = Ink)
                        }
                    }
                }
            }, confirmButton = { TextButton({ chosen = null; showAll = false }) { Text("全部岛民") } })
        key(date, chosen) {
            Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(rememberScrollState()).padding(vertical = 16.dp)) {
                error?.let {
                    Text(it, color = WarmOrange)
                    TextButton({ retry++ }) { Text("重试") }
                }
                chosen?.let { id ->
                    snapshot?.locations?.get(id)?.let { region ->
                        Text(name(id) + (if (date == today) "现在在" else "最后出现在") + districts[region],
                            color = DeepGreen, modifier = Modifier.padding(bottom = 14.dp))
                    }
                }
                if (error == null && events.isEmpty() && snapshot?.diaries?.get(chosen).isNullOrBlank()) Text(when {
                    date > today -> "这一天还没到。"
                    snapshot == null -> "正在翻开手账…"
                    else -> "这一天还没有活动记录。"
                }, color = MutedInk)
                events.forEach { visit ->
                    val actor = chosen ?: visit.actors.firstOrNull().orEmpty()
                    Column(Modifier.fillMaxWidth().clickable {
                        expanded = if (expanded == visit.id) null else visit.id
                    }) {
                        Text("○  " + visit.time, color = DeepGreen, fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
                        Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min).padding(start = 5.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            VerticalDivider(color = LineColor)
                            AnimalArt(actor, Modifier.padding(10.dp).size(64.dp))
                            Column(Modifier.weight(1f)) {
                                Text(visit.actors.joinToString(" · ") { name(it) } + "  /  " + districts[visit.region],
                                    fontSize = 12.sp, color = MutedInk)
                                Text(visit.title, fontSize = 17.sp, color = Ink)
                            }
                            if (visit.lines.isNotEmpty()) Icon(if (expanded == visit.id) Icons.Default.ExpandLess
                                else Icons.Default.ExpandMore, "查看对话", tint = DeepGreen)
                        }
                        if (expanded == visit.id) visit.lines.forEach {
                            Text(name(it.actor) + "　" + it.text, Modifier.padding(start = 16.dp, bottom = 8.dp), color = Ink)
                        }
                    }
                    HorizontalDivider(Modifier.padding(start = 18.dp, bottom = 12.dp), color = LineColor)
                }
                snapshot?.diaries?.forEach { (id, note) ->
                    if ((chosen == null || chosen == id) && note.isNotBlank()) {
                        var open by remember(id) { mutableStateOf(false) }
                        TextButton({ open = !open }) { Text(name(id) + "的日记 " + if (open) "－" else "＋", color = DeepGreen) }
                        if (open) Text(note, color = Ink, modifier = Modifier.padding(horizontal = 14.dp))
                    }
                }
            }
        }
    }
}
