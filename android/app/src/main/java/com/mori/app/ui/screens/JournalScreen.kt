package com.mori.app.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.*
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import com.mori.app.data.*
import com.mori.app.ui.theme.*
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.font.FontFamily
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.YearMonth
import java.util.UUID

@Composable
fun DiaryScreen(accountKey: String, repo: MoriRepository, target: JournalEntry?,
                onConsumed: () -> Unit, onOpenChat: (String) -> Unit) {
    CompositionLocalProvider(LocalJournalAccount provides accountKey) {
        key(accountKey) { JournalRoot(accountKey, repo, target, onConsumed, onOpenChat) }
    }
}

@Composable
private fun JournalRoot(accountKey: String, repo: MoriRepository, target: JournalEntry?,
                        onConsumed: () -> Unit, onOpenChat: (String) -> Unit) {
    val today = LocalDate.parse(Clock.today())
    val context = LocalContext.current
    val prefs = remember { LocalDiaryPrefs(context, accountKey) }
    val haptic = LocalHapticFeedback.current
    var customSpecs by remember { mutableStateOf(prefs.customNotebooks()) }
    val notebooks = remember(customSpecs) {
        defaultBooks + customSpecs.map { resolveDiaryNotebook(it.id, it.name, it.emoji, it.themeId) }
    }
    var selectedBookId by remember { mutableStateOf(target?.role ?: prefs.selectedNotebookId ?: islandBook) }
    val nb = notebooks.firstOrNull { it.id == selectedBookId } ?: defaultBooks[1]
    var shelf by remember { mutableStateOf(target == null) }
    var editing by remember { mutableStateOf(target) }
    var month by remember { mutableStateOf(YearMonth.from(target?.day?.let(LocalDate::parse) ?: today)) }
    var calendar by remember(month, nb.id) { mutableStateOf<JournalMonth?>(null) }
    var error by remember(month, nb.id) { mutableStateOf<String?>(null) }
    var retry by remember { mutableIntStateOf(0) }
    var showNewNotebook by remember { mutableStateOf(false) }
    var animalDay by remember { mutableStateOf<String?>(null) }
    var earlier by remember { mutableStateOf(false) }
    var manageCategories by remember { mutableStateOf(false) }
    var anniversaries by remember { mutableStateOf(prefs.anniversaries) }
    var pendingStreakBadge by remember { mutableStateOf<String?>(null) }
    var streakBadges by remember { mutableStateOf(prefs.claimedStreakBadges) }
    LaunchedEffect(Unit) { if (target != null) onConsumed() }
    LaunchedEffect(nb.id) { prefs.selectedNotebookId = nb.id }
    LaunchedEffect(repo, month, retry, shelf, nb.id) {
        if (shelf || nb.id == islandBook) return@LaunchedEffect
        error = null
        when (val result = repo.getJournalMonth(month.toString())) {
            is ServiceResult.Ok -> calendar = result.data
            is ServiceResult.Err -> error = result.message
        }
    }
    if (showNewNotebook) {
        NewNotebookDialog(nb, notebooks.map { it.name }.toSet(), { showNewNotebook = false }) { spec, _ ->
            customSpecs = customSpecs + spec
            prefs.saveCustomNotebooks(customSpecs)
            selectedBookId = spec.id
            showNewNotebook = false
            shelf = false
        }
    }
    if (shelf) {
        NotebookShelf(notebooks, notebooks.indexOf(nb), { selectedBookId = it }, {
            selectedBookId = it
            shelf = false
        }, { showNewNotebook = true })
        return
    }
    BackHandler { shelf = true }
    animalDay?.let { day ->
        IslandDiary(repo, day) { month = YearMonth.from(it); animalDay = null }
        return
    }
    if (earlier) {
        EarlierDiaries(repo, onOpenChat) { earlier = false }
        return
    }
    val categories = calendar?.categories.orEmpty()
    val mapping = remember(calendar, nb.id) { prefs.entryNotebookMap }
    val pages = calendar?.entries.orEmpty().filter { page ->
        page.notebookId(mapping, customSpecs) == nb.id
    }
    fun newPage(day: String) = JournalEntry("new-" + UUID.randomUUID(),
        if (nb.id == "physical") nb.id else "psychological", day, "", "", emptyList(), "", "manual")
    if (manageCategories) {
        JournalCategories(repo, nb, categories, onSaved = { updated ->
            calendar = calendar?.let { it.copy(categories = (it.categories + updated).associateBy(JournalCategory::id).values.toList()) }
        }, onClose = { manageCategories = false })
    }
    editing?.let { entry ->
        key(entry.id) {
            JournalEditor(repo, nb, entry, categories, pages.filter { it.day == entry.day },
                onCancel = { editing = null }, onSwitch = { editing = it ?: newPage(entry.day) },
                onSaved = { saved ->
                    if (entry.id.startsWith("new-")) prefs.assignEntry(saved.id, nb.id)
                    if (calendar == null) retry++
                    calendar = calendar?.let { it.copy(entries = it.entries.filterNot { page -> page.id == saved.id } + saved) }
                    editing = null
                })
        }
        return
    }
    var query by remember { mutableStateOf("") }
    var showFilterPanel by remember { mutableStateOf(false) }
    var quickMenuDay by remember { mutableStateOf<String?>(null) }
    var filterCategoryIds by remember { mutableStateOf(setOf<String>()) }
    var filterMoods by remember { mutableStateOf(setOf<String>()) }
    var filterHasTodo by remember { mutableStateOf(false) }
    var filterSources by remember { mutableStateOf(setOf<String>()) }
    var searchOpen by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var statistics by remember { mutableStateOf(false) }
    val active = ActiveFilters(filterCategoryIds, filterMoods, filterHasTodo, filterSources)
    val byId = categories.associateBy { it.id }
    val visiblePages = pages.filter { matchesFilters(it, active, byId) }
    val animals = nb.id == islandBook
    // 连续打卡一次性贴纸：连续 7 / 30 天且未领取时提示一次。
    LaunchedEffect(calendar, today) {
        if (animals) return@LaunchedEffect
        val written = calendar?.entries.orEmpty()
            .mapNotNull { runCatching { LocalDate.parse(it.day) }.getOrNull() }.toSet()
        var d = today; var n = 0
        while (d in written && n < 60) { n++; d = d.minusDays(1) }
        val key = when {
            n >= 30 && "30" !in streakBadges -> "30"
            n >= 7 && "7" !in streakBadges -> "7"
            else -> null
        }
        if (key != null) pendingStreakBadge = key
    }

    if (showFilterPanel) {
        FilterPanelDialog(
            nb = nb, categories = categories,
            initialCategories = filterCategoryIds, initialMoods = filterMoods,
            initialHasTodo = filterHasTodo, initialSources = filterSources,
            onApply = { cats, moods, todo, sources ->
                filterCategoryIds = cats; filterMoods = moods
                filterHasTodo = todo; filterSources = sources
                showFilterPanel = false
            },
            onClear = {
                filterCategoryIds = emptySet(); filterMoods = emptySet()
                filterHasTodo = false; filterSources = emptySet()
            },
            onDismiss = { showFilterPanel = false }
        )
    }



    pendingStreakBadge?.let { key ->
        StreakBadgeDialog(nb, key, onClaim = {
            prefs.claimStreakBadge(key)
            streakBadges = prefs.claimedStreakBadges
            pendingStreakBadge = null
            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
        })
    }


    quickMenuDay?.let { day ->
        QuickDayMenu(nb, day, day in anniversaries,
            onWrite = { quickMenuDay = null; editing = newPage(day) },
            onAddTodo = { quickMenuDay = null; editing = pages.lastOrNull { it.day == day } ?: newPage(day) },
            onToggleAnniversary = {
                prefs.toggleAnniversary(day)
                anniversaries = prefs.anniversaries
            }, onDismiss = { quickMenuDay = null })
    }
    Column(Modifier.fillMaxSize().background(nb.bg).verticalScroll(rememberScrollState()).padding(horizontal = 15.dp)) {
        JournalHeader(nb.name, { shelf = true }) {
            if (animals) {
                Icon(Icons.Default.Lock, null, Modifier.size(16.dp), tint = MutedInk)
                Text(" 只读", color = MutedInk)
            } else {
                Box {
                    IconButton({ menu = true }) { Icon(Icons.Default.MoreHoriz, "手账工具", tint = DeepGreen) }
                    DropdownMenu(menu, { menu = false }) {
                        DropdownMenuItem({ Text("搜索本月") }, { menu = false; searchOpen = true })
                        DropdownMenuItem({ Text("筛选记录") }, { menu = false; showFilterPanel = true })
                        DropdownMenuItem({ Text("任务分类") }, { menu = false; manageCategories = true })
                        DropdownMenuItem({ Text("心情统计") }, { menu = false; statistics = true })
                        DropdownMenuItem({ Text("早期日记") }, { menu = false; earlier = true })
                    }
                }
            }
        }
        if (nb.id=="physical") {
            var showMeals by remember { mutableStateOf(false) }
            TextButton(onClick={showMeals=!showMeals}) {Text(if(showMeals)"收起饮食记录" else "饮食与饮水记录")}
            if(showMeals) MealHistory(repo)
        }
        DateStepper("${month.year}年${month.monthValue}月", { month = month.minusMonths(1) },
            { month = month.plusMonths(1) }, { month = YearMonth.from(today) })
        error?.takeUnless { animals }?.let {
            Text(it, color = WarmOrange)
            TextButton({ retry++ }) { Text("重试") }
        }
        if (filterCategoryIds.isNotEmpty() || filterMoods.isNotEmpty() || filterHasTodo || filterSources.isNotEmpty()) {
            TextButton({ showFilterPanel = true }) { Text("已筛选 · ${visiblePages.size} 篇，点此调整") }
        }
        if (searchOpen) {
            OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(), label = { Text("搜索本月") },
                trailingIcon = { IconButton({ query = ""; searchOpen = false }) { Icon(Icons.Default.Close,"关闭搜索") } })
            if (query.isNotBlank()) SearchResults(nb, query, visiblePages, categories) { editing = it }
        } else if (statistics) {
            TextButton({ statistics = false }) { Text("返回月历") }
            MoodStats(nb, visiblePages)
        } else if (animals || calendar != null) {
            WeatherCalendar(nb.id, month, prefs, visiblePages, categories, anniversaries,
                onOpen = { day ->
                    if (animals) animalDay = day
                    else editing = visiblePages.lastOrNull { it.day == day } ?: newPage(day)
                },
                onLongPress = { quickMenuDay = it })
        } else if (error == null) {
            LinearProgressIndicator(Modifier.fillMaxWidth(), color = DeepGreen)
        }
    }
}

@Composable
private fun Fold(title: String, icon: androidx.compose.ui.graphics.vector.ImageVector,
                 initial: Boolean = false, content: @Composable ColumnScope.() -> Unit) {
    var open by remember { mutableStateOf(initial) }
    HorizontalDivider(color = LineColor)
    Row(Modifier.fillMaxWidth().clickable { open = !open }.padding(vertical = 16.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, null, tint = DeepGreen)
        Text(title, Modifier.weight(1f).padding(start = 12.dp), fontWeight = FontWeight.Medium,
            fontSize = 17.sp, color = Ink)
        Icon(if (open) Icons.Default.ExpandLess else Icons.AutoMirrored.Filled.KeyboardArrowRight, if (open) "收起" else "展开", tint = DeepGreen)
    }
    if (open) Column(Modifier.fillMaxWidth().padding(bottom = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp), content = content)
}

@Composable
private fun JournalEditor(
    repo: MoriRepository, nb: DiaryNotebook, entry: JournalEntry, categories: List<JournalCategory>,
    sameDay: List<JournalEntry>, onCancel: () -> Unit, onSwitch: (JournalEntry?) -> Unit,
    onSaved: (JournalEntry) -> Unit
) {
    var draft by remember { mutableStateOf(entry) }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val date = LocalDate.parse(entry.day)
    val isNew = entry.id.startsWith("new-")
    var joined by remember { mutableStateOf(setOf<String>()) }
    var discard by remember { mutableStateOf<(() -> Unit)?>(null) }
    fun leave(action: () -> Unit) {
        if (!saving) {
            if (draft != entry) discard = action else action()
        }
    }
    BackHandler { leave(onCancel) }
    discard?.let { exit ->
        AlertDialog(onDismissRequest = { discard = null }, title = { Text("放弃未保存的修改？") },
            confirmButton = { TextButton({ discard = null; exit() }) { Text("放弃修改") } },
            dismissButton = { TextButton({ discard = null }) { Text("继续写") } })
    }
    LaunchedEffect(entry.id) {
        entry.todos.forEach { item ->
            if (repo.getTodoPlanStatus(entry.id, item.id).getOrNull()?.joined == true) joined = joined + item.id
        }
    }
    Column(Modifier.fillMaxSize().background(nb.bg).imePadding().padding(horizontal = 18.dp)) {
        JournalHeader("${date.monthValue}月${date.dayOfMonth}日", { leave(onCancel) }) {
            TextButton(enabled = !saving && draft.todos.none { it.title.isBlank() }, onClick = {
                saving = true
                scope.launch {
                    try {
                        when (val result = repo.editJournal(draft)) {
                            is ServiceResult.Ok -> onSaved(result.data)
                            is ServiceResult.Err -> error = result.message
                        }
                    } finally { saving = false }
                }
            }) { Text(if (saving) "保存中…" else "保存", color = DeepGreen, fontSize = 17.sp) }
        }
        error?.let { Text(it, color = WarmOrange, fontSize = 13.sp) }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(vertical = 16.dp)) {
            if (sameDay.size > 1 || isNew && sameDay.isNotEmpty()) {
                Row(Modifier.horizontalScroll(rememberScrollState()).padding(bottom = 12.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    sameDay.forEachIndexed { i, page ->
                        Tag("第${i+1}篇", page.id == entry.id) { if (page.id != entry.id) leave { onSwitch(page) } }
                    }
                }
            }
            Column(Modifier.fillMaxWidth().background(nb.paper, RoundedCornerShape(15.dp))
                .border(1.dp, nb.line, RoundedCornerShape(15.dp)).padding(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(if (nb.id == "physical") Icons.Default.MonitorHeart else Icons.Default.MailOutline, null, tint = DeepGreen)
                    Text("  我的记录", color = Ink, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                }
                Spacer(Modifier.height(14.dp))
                BasicTextField(value = draft.feelings, onValueChange = { draft = draft.copy(feelings = it.take(2000)) },
                    enabled = !saving, textStyle = TextStyle(color = Ink, fontSize = 17.sp, lineHeight = 34.sp, fontFamily = FontFamily.Serif),
                    modifier = Modifier.fillMaxWidth().heightIn(min = 307.dp).drawBehind {
                        val step = 34.sp.toPx()
                        var y = step
                        while (y <= size.height) {
                            drawLine(nb.line, Offset(0f,y), Offset(size.width,y), 1.dp.toPx())
                            y += step
                        }
                    }.semantics { contentDescription = "我的记录与感受" },
                    decorationBox = { field ->
                        Box(Modifier.fillMaxWidth()) {
                            if (draft.feelings.isEmpty()) Text("写下今天的感受…", color = nb.muted, lineHeight = 34.sp)
                            field()
                        }
                    })
            }
            Spacer(Modifier.height(18.dp))
            Fold("搭子小结", Icons.Default.Edit, entry.feelings.isBlank() && entry.summary.isNotBlank()) {
                OutlinedTextField(draft.summary, { draft = draft.copy(summary = it.take(2000)) },
                    modifier = Modifier.fillMaxWidth(), label = { Text("摘要") }, minLines = 2, enabled = !saving)
            }
            Fold(if (draft.todos.isEmpty()) "待办" else "待办 · ${draft.todos.count { it.done }}/${draft.todos.size}", Icons.Default.Checklist) {
                draft.todos.forEach { item ->
                    androidx.compose.runtime.key(item.id) {
                        var menu by remember { mutableStateOf(false) }
                        fun update(value: JournalTodo) {
                            draft = draft.copy(todos = draft.todos.map { if (it.id == item.id) value else it })
                        }
                        OutlinedTextField(item.title, { update(item.copy(title = it.take(160))) },
                            Modifier.fillMaxWidth(), label = { Text("待办名称") }, enabled = !saving)
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(item.done, { update(item.copy(done = it)) }, enabled = !saving)
                            Box(Modifier.weight(1f)) {
                                TextButton(onClick = { menu = true }, enabled = !saving) {
                                    Text(categories.find { it.id == item.categoryId }?.name ?: "选择分类",
                                        color = nb.accent)
                                }
                                DropdownMenu(menu, onDismissRequest = { menu = false }) {
                                    categories.forEach { category ->
                                        DropdownMenuItem(text = { Text(category.name) }, onClick = {
                                            update(item.copy(categoryId = category.id)); menu = false
                                        })
                                    }
                                }
                            }
                            TextButton(enabled = !saving, onClick = {
                                draft = draft.copy(todos = draft.todos.filterNot { it.id == item.id })
                            }) { Text("移除", color = nb.accent) }
                        }
                        if (!isNew && item in entry.todos) {
                            TextButton(enabled = !saving && item.id !in joined, onClick = {
                                saving = true
                                scope.launch {
                                    try {
                                        when (val result = repo.planFromTodo(entry.id, item.id)) {
                                            is ServiceResult.Ok -> joined = joined + item.id
                                            is ServiceResult.Err -> error = result.message
                                        }
                                    } finally { saving = false }
                                }
                            }) { Text(if (item.id in joined) "已加入" else "加入计划") }
                        }
                    }
                }
                TextButton(enabled = !saving && categories.isNotEmpty() && draft.todos.size < 30, onClick = {
                    draft = draft.copy(todos = draft.todos + JournalTodo(
                        UUID.randomUUID().toString(), "", categories.first().id))
                }) { Text("＋ 添加待办", color = nb.accent) }
            }
            Fold("搭子留言", Icons.Default.Lock) {
                Text(entry.companionMessage.ifBlank { "这页还没有搭子留言。" }, color = Ink)
            }
            HorizontalDivider(color = LineColor)
            if (!isNew) {
                JournalPictures(entry.id)
                TextButton({ leave { onSwitch(null) } }) { Text("＋ 再写一篇", color = DeepGreen) }
            }
        }
    }
}
@Composable
private fun JournalCategories(
    repo: MoriRepository,
    nb: DiaryNotebook,
    categories: List<JournalCategory>,
    onSaved: (JournalCategory) -> Unit,
    onClose: () -> Unit
) {
    var id by remember { mutableStateOf<String?>(null) }
    var name by remember { mutableStateOf("") }
    var color by remember { mutableStateOf("#73B66A") }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!saving) onClose() },
        title = { Text("任务分类", color = nb.ink) },
        text = {
            Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState())) {
                categories.forEach { category ->
                    TextButton(enabled = !saving, onClick = {
                        id = category.id; name = category.name; color = category.color; error = null
                    }) {
                        Box(Modifier.size(12.dp).clip(CircleShape).background(categoryColor(category)))
                        Spacer(Modifier.width(8.dp)); Text(category.name, color = nb.ink)
                    }
                }
                TextButton(enabled = !saving, onClick = { id = null; name = ""; color = "#73B66A"; error = null }) {
                    Text("＋ 新增分类", color = nb.accent)
                }
                OutlinedTextField(name, { name = it.take(24) }, label = { Text("分类名称") },
                    singleLine = true, enabled = !saving)
                OutlinedTextField(color, { color = it.take(7) }, label = { Text("颜色（#RRGGBB）") },
                    singleLine = true, enabled = !saving)
                Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    listOf("#73B66A", "#63A9D6", "#E8AD4C", "#C47BA2", "#8674CC").forEach { preset ->
                        Box(Modifier.size(26.dp).clip(CircleShape).background(categoryColor(JournalCategory("", "", preset)))
                            .semantics { contentDescription = "选择颜色 $preset" }
                            .clickable(enabled = !saving) { color = preset })
                    }
                }
                error?.let { Text(it, color = nb.accent, fontSize = 12.sp) }
            }
        },
        confirmButton = {
            val valid = name.isNotBlank() && Regex("#[0-9a-fA-F]{6}").matches(color)
            TextButton(enabled = valid && !saving, onClick = {
                saving = true
                scope.launch {
                    try {
                        when (val result = repo.saveJournalCategory(id, name, color)) {
                            is ServiceResult.Ok -> { onSaved(result.data); onClose() }
                            is ServiceResult.Err -> error = result.message
                        }
                    } finally {
                        saving = false
                    }
                }
            }) { Text(if (saving) "保存中…" else if (id == null) "添加分类" else "保存分类", color = nb.accent) }
        },
        dismissButton = { TextButton(enabled = !saving, onClick = onClose) { Text("取消", color = nb.muted) } }
    )
}

@Composable
private fun NewNotebookDialog(
    base: DiaryNotebook,
    existingNames: Set<String>,
    onDismiss: () -> Unit,
    onCreate: (CustomNotebookSpec, String) -> Unit
) {
    var name by remember { mutableStateOf("") }
    var emoji by remember { mutableStateOf("📔") }
    var themeId by remember { mutableStateOf(DiaryNotebooks.first().id) }
    var error by remember { mutableStateOf<String?>(null) }
    val trimmed = name.trim()
    val validName = trimmed.isNotEmpty() && trimmed.length <= 12 && trimmed !in existingNames
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("新建日记本", color = base.ink) },
        text = {
            Column(
                Modifier.heightIn(max = 460.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Text("选个封面和基础风格，重启后也会保留（本地保存）", fontSize = 12.sp, color = base.muted)
                OutlinedTextField(
                    name, { name = it.take(12) },
                    label = { Text("日记本名字（最多 12 字）") }, singleLine = true,
                    isError = name.isNotEmpty() && !validName
                )
                if (trimmed in existingNames) {
                    Text("已有同名日记本，换一个吧", fontSize = 11.sp, color = base.accent)
                }
                Text("封面图标", fontSize = 11.sp, color = base.muted)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("📔", "🍀", "🐻", "🌈", "🫧", "🍂").forEach { e ->
                        Box(Modifier.size(36.dp).clip(RoundedCornerShape(10.dp))
                            .background(if (emoji == e) base.accent else base.accentSoft)
                            .clickable { emoji = e }
                            .semantics { contentDescription = "封面图标 $e" },
                            contentAlignment = Alignment.Center) {
                            Text(e, fontSize = 18.sp)
                        }
                    }
                }
                Text("基础风格", fontSize = 11.sp, color = base.muted)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    DiaryNotebooks.forEach { t ->
                        Box(
                            Modifier.size(40.dp).clip(RoundedCornerShape(10.dp))
                                .background(Brush.linearGradient(t.cover))
                                .border(2.dp, if (themeId == t.id) base.accent else Color.Transparent, RoundedCornerShape(10.dp))
                                .clickable { themeId = t.id }
                                .semantics { contentDescription = "基础风格 ${t.name}" },
                            contentAlignment = Alignment.Center
                        ) { Text(t.emoji, fontSize = 17.sp) }
                    }
                }
                error?.let { Text(it, fontSize = 11.sp, color = base.accent) }
            }
        },
        confirmButton = {
            TextButton(enabled = validName, onClick = {
                if (!validName) {
                    error = "请输入 1–12 字且不重复的名称"
                    return@TextButton
                }
                onCreate(
                    CustomNotebookSpec(
                        id = "custom-${UUID.randomUUID()}",
                        name = trimmed, emoji = emoji, themeId = themeId
                    ),
                    themeId
                )
            }) { Text("创建", color = base.accent) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("取消", color = base.muted) } }
    )
}

private data class ActiveFilters(
    val categoryIds: Set<String>,
    val moods: Set<String>,
    val hasTodo: Boolean,
    val sources: Set<String>
)

/** 分类 / 心情 / 有无待办 / 来源 多选筛选（用于当日卡片）。 */
private fun matchesFilters(entry: JournalEntry, f: ActiveFilters, catById: Map<String, JournalCategory>): Boolean {
    if (f.categoryIds.isNotEmpty() &&
        entry.todos.none { it.categoryId in f.categoryIds }) return false
    if (f.moods.isNotEmpty() && moodKey(entry) !in f.moods) return false
    if (f.hasTodo && entry.todos.isEmpty()) return false
    if (f.sources.isNotEmpty()) {
        val src = if (entry.modeUsed in setOf("manual","mock")) "local" else "chat"
        if (src !in f.sources) return false
    }
    return true
}

private fun moodKey(entry: JournalEntry): String = moodOf(entry).second // 晴朗 / 想抱抱 / 平静 / 记一笔

/** 搜索匹配：summary / feelings / 待办标题 / 分类名称。 */
private fun searchHit(entry: JournalEntry, q: String, catById: Map<String, JournalCategory>): Boolean {
    if (q.isBlank()) return false
    if (entry.summary.contains(q, true) || entry.feelings.contains(q, true)) return true
    if (entry.todos.any { it.title.contains(q, true) }) return true
    if (entry.todos.any { catById[it.categoryId]?.name?.contains(q, true) == true }) return true
    return false
}

/** 摘要片段：返回命中的关键词附近的片段。 */
private fun snippetOf(text: String, q: String, max: Int = 60): String {
    if (text.length <= max) return text
    val idx = text.indexOf(q, ignoreCase = true)
    if (idx < 0) return text.take(max) + "…"
    val start = (idx - 20).coerceAtLeast(0)
    val end = (start + max).coerceAtMost(text.length)
    return (if (start > 0) "…" else "") + text.substring(start, end) + (if (end < text.length) "…" else "")
}

@Composable
private fun HighlightedText(text: String, query: String, color: Color) {
    val annotated = buildAnnotatedString {
        if (query.isBlank()) {
            append(text)
        } else {
            var cursor = 0
            while (cursor < text.length) {
                val found = text.indexOf(query, cursor, ignoreCase = true)
                if (found < 0) {
                    append(text.substring(cursor))
                    break
                }
                append(text.substring(cursor, found))
                withStyle(SpanStyle(color = color, fontWeight = FontWeight.Bold)) {
                    append(text.substring(found, found + query.length))
                }
                cursor = found + query.length
            }
        }
    }
    Text(annotated, fontSize = 12.sp, color = color.copy(alpha = 0.9f), maxLines = 2)
}

private fun moodOf(entry: JournalEntry): Pair<String, String> {
    val text = entry.feelings + entry.summary
    return when {
        Regex("开心|愉快|高兴|满足|幸福|不错|很好|喜欢|顺利").containsMatchIn(text) -> "😊" to "晴朗"
        Regex("累|疲惫|焦虑|难过|低落|压力|烦|困|不舒服").containsMatchIn(text) -> "🌧️" to "想抱抱"
        Regex("平静|还行|一般|普通|安稳|静静").containsMatchIn(text) -> "😌" to "平静"
        else -> "📖" to "记一笔"
    }
}

internal fun categoryColor(category: JournalCategory?): Color = category?.color?.removePrefix("#")
    ?.toLongOrNull(16)?.let { Color((it or 0xFF000000).toInt()) } ?: Color(0xFFDDD8CC)

/* ------------------------------ 当月搜索结果 ------------------------------ */

@Composable
private fun SearchResults(
    nb: DiaryNotebook,
    query: String,
    entries: List<JournalEntry>,
    categories: List<JournalCategory>,
    onPick: (JournalEntry) -> Unit
) {
    val catById = categories.associateBy { it.id }
    val hits = entries.filter { searchHit(it, query, catById) }
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp))
            .background(nb.paper).border(1.dp, nb.line, RoundedCornerShape(18.dp))
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        Text("当月找到 ${hits.size} 条与「$query」相关", fontSize = 12.sp,
            fontWeight = FontWeight.SemiBold, color = nb.accent)
        if (hits.isEmpty()) {
            Column(Modifier.fillMaxWidth().padding(vertical = 18.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("🔍", fontSize = 30.sp,
                    modifier = Modifier.semantics { contentDescription = "无搜索结果" })
                Text("这个月还没找到相关记录呢", fontSize = 12.sp, color = nb.muted)
                Text("换个词，或到别的月份看看", fontSize = 11.sp, color = nb.muted)
            }
        } else {
            hits.forEach { entry ->
                val (emoji, _) = moodOf(entry)
                Column(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                        .background(nb.accentSoft.copy(alpha = 0.5f))
                        .clickable { onPick(entry) }
                        .padding(10.dp)
                        .semantics { contentDescription = "跳转到 ${entry.day} 的日记" },
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(emoji, fontSize = 15.sp)
                        Text(entry.day, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = nb.ink)
                        Spacer(Modifier.weight(1f))
                        Text("查看 ›", fontSize = 11.sp, color = nb.accent)
                    }
                    HighlightedText(snippetOf(entry.summary, query), query, nb.ink)
                    if (entry.feelings.contains(query, true)) {
                        HighlightedText("感受：" + snippetOf(entry.feelings, query), query, nb.muted)
                    }
                }
            }
        }
    }
}

/* ------------------------------ 本月心情分布 ------------------------------ */

@Composable
private fun MoodStats(nb: DiaryNotebook, entries: List<JournalEntry>) {
    if (entries.isEmpty()) return
    val groups = entries.groupingBy { moodOf(it).second }.eachCount()
        .toList().sortedByDescending { it.second }
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp))
            .background(nb.accentSoft.copy(alpha = 0.4f))
            .border(1.dp, nb.line, RoundedCornerShape(16.dp))
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        Text("本月心情分布", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = nb.accent)
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            groups.forEach { (label, count) ->
                val emoji = when (label) {
                    "晴朗" -> "😊"; "想抱抱" -> "🌧️"; "平静" -> "😌"; else -> "📖"
                }
                Row(verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(3.dp),
                    modifier = Modifier.semantics { contentDescription = "$emoji $label $count 篇" }) {
                    Text(emoji, fontSize = 14.sp)
                    Text("$label $count", fontSize = 11.sp, color = nb.ink)
                }
            }
        }
    }
}

/* ------------------------------ 筛选面板（多选 chip） ------------------------------ */

@Composable
private fun FilterPanelDialog(
    nb: DiaryNotebook,
    categories: List<JournalCategory>,
    initialCategories: Set<String>,
    initialMoods: Set<String>,
    initialHasTodo: Boolean,
    initialSources: Set<String>,
    onApply: (Set<String>, Set<String>, Boolean, Set<String>) -> Unit,
    onClear: () -> Unit,
    onDismiss: () -> Unit
) {
    var cats by remember { mutableStateOf(initialCategories) }
    var moods by remember { mutableStateOf(initialMoods) }
    var hasTodo by remember { mutableStateOf(initialHasTodo) }
    var sources by remember { mutableStateOf(initialSources) }
    val moodOptions = listOf("晴朗", "想抱抱", "平静", "记一笔")
    val sourceOptions = listOf("chat" to "对话手账", "local" to "本地整理")
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("筛选手账", color = nb.ink) },
        text = {
            Column(Modifier.heightIn(max = 460.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("分类", fontSize = 12.sp, color = nb.accent, fontWeight = FontWeight.SemiBold)
                FilterChips(categories.map { it.id to it.name }, cats, nb) { id ->
                    cats = if (id in cats) cats - id else cats + id
                }
                Text("心情", fontSize = 12.sp, color = nb.accent, fontWeight = FontWeight.SemiBold)
                FilterChips(moodOptions.map { it to it }, moods, nb) { m ->
                    moods = if (m in moods) moods - m else moods + m
                }
                Text("来源与待办", fontSize = 12.sp, color = nb.accent, fontWeight = FontWeight.SemiBold)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = hasTodo, onClick = { hasTodo = !hasTodo },
                        label = { Text("有待办", fontSize = 11.sp) })
                    sourceOptions.forEach { (id, label) ->
                        FilterChip(selected = id in sources, onClick = {
                            sources = if (id in sources) sources - id else sources + id
                        }, label = { Text(label, fontSize = 11.sp) })
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = { onApply(cats, moods, hasTodo, sources) }) {
                Text("应用", color = nb.accent)
            }
        },
        dismissButton = {
            Row {
                TextButton(onClick = onClear) { Text("清空", color = nb.muted) }
                TextButton(onClick = onDismiss) { Text("取消", color = nb.muted) }
            }
        }
    )
}

@Composable
private fun FilterChips(
    options: List<Pair<String, String>>,
    selected: Set<String>,
    nb: DiaryNotebook,
    onToggle: (String) -> Unit
) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { (id, label) ->
            FilterChip(selected = id in selected, onClick = { onToggle(id) },
                label = { Text(label, fontSize = 11.sp) })
        }
    }
}

/* ------------------------------ 图片全屏预览（mock） ------------------------------ */

@Composable
private fun StreakBadgeDialog(nb: DiaryNotebook, key: String, onClaim: () -> Unit) {
    AlertDialog(
        onDismissRequest = onClaim,
        title = { Text("连续记录小贴纸", color = nb.ink) },
        text = {
            Column(horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.fillMaxWidth()) {
                Text(if (key == "30") "🏆" else "🌟", fontSize = 48.sp,
                    modifier = Modifier.semantics { contentDescription = "连续打卡贴纸" })
                Text("你已经连续记录 $key 天啦！", fontSize = 13.sp, color = nb.ink)
                Text("收下这枚贴纸，继续写下去吧", fontSize = 11.sp, color = nb.muted)
            }
        },
        confirmButton = { TextButton(onClick = onClaim) { Text("收下", color = nb.accent) } }
    )
}

/* ------------------------------ 长按日期快捷菜单 ------------------------------ */

@Composable
private fun QuickDayMenu(
    nb: DiaryNotebook,
    day: String,
    isAnniversary: Boolean,
    onWrite: () -> Unit,
    onAddTodo: () -> Unit,
    onToggleAnniversary: () -> Unit,
    onDismiss: () -> Unit
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("$day · 快捷操作", color = nb.ink) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                TextButton(onClick = onWrite) {
                    Text("✏️ 写日记", color = nb.ink, modifier = Modifier.fillMaxWidth())
                }
                TextButton(onClick = onAddTodo) {
                    Text("✅ 添加待办", color = nb.ink, modifier = Modifier.fillMaxWidth())
                }
                TextButton(onClick = onToggleAnniversary) {
                    Text(if (isAnniversary) "🎂 取消纪念日" else "🎂 标为纪念日", color = nb.ink,
                        modifier = Modifier.fillMaxWidth())
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("完成", color = nb.accent) } }
    )
}
