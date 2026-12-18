package com.mori.app.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CalendarToday
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.FilterList
import androidx.compose.material.icons.filled.KeyboardArrowLeft
import androidx.compose.material.icons.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import android.provider.Settings
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.Clock
import com.mori.app.data.CustomNotebookSpec
import com.mori.app.data.JournalCategory
import com.mori.app.data.JournalEntry
import com.mori.app.data.JournalMonth
import com.mori.app.data.JournalTodo
import com.mori.app.data.LocalDiaryPrefs
import com.mori.app.data.MoriRepository
import com.mori.app.data.ServiceResult
import com.mori.app.ui.theme.DiaryNotebook
import com.mori.app.ui.theme.DiaryNotebooks
import com.mori.app.ui.theme.PaperStyle
import com.mori.app.ui.theme.PaperTexture
import com.mori.app.ui.theme.moodHint
import com.mori.app.ui.theme.resolveDiaryNotebook
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.YearMonth
import java.util.UUID
import kotlin.math.abs

/*
 * 「日记」日历页 —— 手账 / 纸质日记本治愈风格。
 *
 * 设计要点：
 * - 多日记本主题为纯 UI 主题层：切换只改视觉（纸张底纹 / 选中色 / 贴纸 / 卡片配色），
 *   不读写服务端契约，不改变 JournalEntry / JournalMonth 结构。
 * - 数据契约里没有 time / mood / image / notebook 字段：
 *   · 时间  → 用 day（当前数据的最小时间粒度），不编造具体时分；
 *   · 心情  → 由 feelings / summary 关键词温和派生（仅展示，不落库）；
 *   · 图片  → 装饰性缩略占位，接入真实图片字段后替换 ImageArea() 即可；
 *   · 标签  → 由分类 + 心情词 + 来源 派生。
 * - 日历压缩到约 1/3 屏高：单元格 36dp、无横线、7 列紧凑、放进纸质卡片。
 * - 标题「手写感」用轻微斜体 + 字距 + 手绘下划线模拟；若要真手写字体，
 *   把 ttf 放进 res/font 并在 Type.kt 注册后替换 DiaryTitle() 的 style 即可。
 */

@Composable
fun DiaryScreen(
    repo: MoriRepository,
    selectedDay: String?,
    onDayChange: (String?) -> Unit,
    onOpenChat: (String) -> Unit
) {
    val today = LocalDate.parse(Clock.today())
    var month by remember { mutableStateOf(YearMonth.from(selectedDay?.let(LocalDate::parse) ?: today)) }
    var calendar by remember { mutableStateOf<JournalMonth?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var retry by remember { mutableStateOf(0) }
    var earlier by remember { mutableStateOf(false) }
    var editing by remember { mutableStateOf<JournalEntry?>(null) }
    var manageCategories by remember { mutableStateOf(false) }
    var savingChecklist by remember { mutableStateOf(false) }
    // 第 08 轮：手账待办「加入计划」状态（key = entryId|todoId），重启后由服务端查询回填。
    var joinedTodos by remember { mutableStateOf(setOf<String>()) }

    // —— 本地持久化（SharedPreferences）：选中本 / 自定义本 / 纪念日 / 贴纸 / 打卡贴纸 ——
    val context = LocalContext.current
    // 尊重系统「减弱动态效果」（动画时长缩放为 0 时关闭动效）。
    val reduceMotion = remember(context) {
        runCatching {
            Settings.Global.getFloat(
                context.contentResolver,
                Settings.Global.ANIMATOR_DURATION_SCALE, 1f
            ) <= 0f
        }.getOrDefault(false)
    }
    val prefs = remember(context) { LocalDiaryPrefs(context) }
    var customSpecs by remember { mutableStateOf(prefs.customNotebooks()) }
    // 预设本 + 持久化恢复的自定义本
    val notebooks = remember(customSpecs) {
        DiaryNotebooks + customSpecs.map {
            resolveDiaryNotebook(it.id, it.name, it.emoji, it.themeId)
        }
    }
    var selectedBookId by remember { mutableStateOf(prefs.selectedNotebookId ?: DiaryNotebooks.first().id) }
    // 若持久化的 id 已不存在（例如删过自定义本），回退到第一本。
    val effectiveBookId = if (notebooks.any { it.id == selectedBookId }) selectedBookId else notebooks.first().id
    val notebookIndex = notebooks.indexOfFirst { it.id == effectiveBookId }.coerceAtLeast(0)
    val nb: DiaryNotebook = notebooks[notebookIndex]

    // —— UI 状态 ——
    var sectionTab by remember { mutableStateOf(0) } // 0 今天 · 1 任务分类
    var searchOpen by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }
    var showNewNotebook by remember { mutableStateOf(false) }
    var showFilterPanel by remember { mutableStateOf(false) }
    var anniversaries by remember { mutableStateOf(prefs.anniversaries) }
    var stickerIndexes by remember { mutableStateOf(prefs.stickerIndexes) }
    var streakBadges by remember { mutableStateOf(prefs.claimedStreakBadges) }
    var pendingStreakBadge by remember { mutableStateOf<String?>(null) }
    var previewImageIndex by remember { mutableStateOf<Int?>(null) }
    var quickMenuDay by remember { mutableStateOf<String?>(null) }
    var monthAnimDir by remember { mutableStateOf(1) } // 1 前进 · -1 后退，供方向过渡动画使用
    // 筛选面板多选状态
    var filterCategoryIds by remember { mutableStateOf(setOf<String>()) }
    var filterMoods by remember { mutableStateOf(setOf<String>()) }
    var filterHasTodo by remember { mutableStateOf(false) }
    var filterSources by remember { mutableStateOf(setOf<String>()) } // chat / local
    val scope = rememberCoroutineScope()
    val haptic = LocalHapticFeedback.current

    // 选中本持久化
    LaunchedEffect(effectiveBookId) { prefs.selectedNotebookId = effectiveBookId }

    // 连续打卡一次性贴纸：连续 7 / 30 天且未领取时提示一次。
    LaunchedEffect(calendar, today) {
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

    LaunchedEffect(repo, selectedDay, calendar) {
        val entries = calendar?.entries.orEmpty().filter { it.day == selectedDay }
        if (entries.isEmpty()) return@LaunchedEffect
        val joined = mutableSetOf<String>()
        entries.forEach { entry ->
            entry.todos.forEach { todo ->
                when (val r = repo.getTodoPlanStatus(entry.id, todo.id)) {
                    is ServiceResult.Ok -> if (r.data.joined) joined += "${entry.id}|${todo.id}"
                    else -> {}
                }
            }
        }
        joinedTodos = joined
    }

    LaunchedEffect(repo, month, retry) {
        calendar = null
        error = null
        when (val result = repo.getJournalMonth(month.toString())) {
            is ServiceResult.Ok -> calendar = result.data
            is ServiceResult.Err -> error = result.message
        }
    }

    // 外部（如首页跳转）改变 selectedDay 时，日历跟随到对应月份。
    LaunchedEffect(selectedDay) {
        if (selectedDay != null) month = YearMonth.from(LocalDate.parse(selectedDay))
    }

    BackHandler(selectedDay != null || earlier || editing != null) {
        when {
            editing != null -> editing = null
            earlier -> { earlier = false; sectionTab = 0 }
            else -> onDayChange(null)
        }
    }

    if (earlier) {
        EarlierDiaries(repo, onOpenChat, onBack = { earlier = false; sectionTab = 0 })
        return
    }

    val categories = calendar?.categories.orEmpty()

    if (manageCategories) {
        JournalCategories(repo, nb, categories, onSaved = { updated ->
            calendar = calendar?.let {
                it.copy(categories = (it.categories + updated).associateBy(JournalCategory::id).values.toList())
            }
        }, onClose = { manageCategories = false })
    }

    editing?.let { entry ->
        JournalEditor(repo, nb, entry, categories, onCancel = { editing = null }, onSaved = { saved ->
            calendar = calendar?.let { loaded ->
                loaded.copy(entries = loaded.entries.map { if (it.id == saved.id) saved else it })
            }
            editing = null
        })
        return
    }

    if (showNewNotebook) {
        NewNotebookDialog(nb, existingNames = notebooks.map { it.name }.toSet(),
            onDismiss = { showNewNotebook = false },
            onCreate = { spec, themeId ->
                val book = resolveDiaryNotebook(spec.id, spec.name, spec.emoji, themeId)
                customSpecs = customSpecs + spec
                prefs.saveCustomNotebooks(customSpecs)
                selectedBookId = book.id // 切到新建的本
                showNewNotebook = false
                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
            })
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

    previewImageIndex?.let { idx ->
        ImagePreviewDialog(nb, idx, onDismiss = { previewImageIndex = null })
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
        QuickDayMenu(
            nb = nb, day = day,
            isAnniversary = day in anniversaries,
            onWrite = { quickMenuDay = null; onOpenChat("physical") },
            onAddTodo = {
                quickMenuDay = null
                onDayChange(day) // 定位到当日，用编辑入口补待办
                editing = calendar?.entries.orEmpty().firstOrNull { it.day == day }
            },
            onToggleAnniversary = {
                prefs.toggleAnniversary(day) // 内部已写入 SharedPreferences
                anniversaries = prefs.anniversaries
                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
            },
            onDismiss = { quickMenuDay = null }
        )
    }

    // 主题切换时背景色平滑过渡。
    val pageBg by animateColorAsState(targetValue = nb.bg, animationSpec = tween(320), label = "pageBg")

    Column(
        Modifier
            .fillMaxSize()
            .background(pageBg)
            .verticalScroll(rememberScrollState())
            // 底部安全内边距：避免内容被底部导航遮挡（Scaffold 已预留一截，这里再加一截呼吸位）。
            .padding(start = 16.dp, end = 16.dp, top = 18.dp, bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        DiaryHeader(nb, searchOpen, query, onQuery = { query = it },
            onToggleSearch = { searchOpen = !searchOpen; if (!searchOpen) query = "" },
            onOpenFilter = { showFilterPanel = true },
            filterActive = filterCategoryIds.isNotEmpty() || filterMoods.isNotEmpty()
                || filterHasTodo || filterSources.isNotEmpty())

        // 切本翻页动效：淡入 + 轻微横向位移/缩放，整体用 AnimatedContent 包裹书签与日历。
        AnimatedContent(
            targetState = effectiveBookId,
            transitionSpec = {
                if (reduceMotion) {
                    fadeIn(tween(0)) togetherWith fadeOut(tween(0))
                } else {
                    (fadeIn(tween(260)) + slideInHorizontally { it / 12 }) togetherWith
                        (fadeOut(tween(180)) + slideOutHorizontally { -it / 12 })
                }
            },
            label = "bookSwitch"
        ) { bookId ->
            val bookIndex = notebooks.indexOfFirst { it.id == bookId }.coerceAtLeast(0)
            val book = notebooks[bookIndex]
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                NotebookStrip(
                    nb = book, notebooks = notebooks, selectedId = effectiveBookId,
                    countFor = { id -> visibleCountFor(calendar?.entries.orEmpty(), id, prefs.entryNotebookMap) },
                    onSelect = { selectedBookId = it; haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove) },
                    onNew = { showNewNotebook = true },
                    onLongPress = { /* 预留：长按本可重命名，当前仅提示 */ }
                )

                PaperCalendarCard(
                    month = month, today = today, nb = book,
                    entries = calendar?.entries.orEmpty(), categories = categories,
                    selectedDay = selectedDay,
                    anniversaries = anniversaries,
                    animDir = monthAnimDir,
                    reduceMotion = reduceMotion,
                    onDay = { day ->
                        month = YearMonth.from(LocalDate.parse(day))
                        onDayChange(day)
                    },
                    onMonth = { next ->
                        monthAnimDir = if (next > month) 1 else -1
                        month = next
                    },
                    onToday = { monthAnimDir = 1; month = YearMonth.from(today); onDayChange(today.toString()) },
                    onLongPressDay = { day -> quickMenuDay = day; haptic.performHapticFeedback(HapticFeedbackType.LongPress) },
                    onDoubleTapToday = { month = YearMonth.from(today); onDayChange(today.toString()) }
                )
            }
        }

        SectionTabs(nb, sectionTab, onSelect = { tab ->
            if (tab == 2) { earlier = true } else sectionTab = tab
        })

        if (query.isNotBlank()) {
            // 当月全局搜索（仅用已加载的当月数据，不做服务端检索）。
            SearchResults(
                nb = nb, query = query, entries = calendar?.entries.orEmpty(),
                categories = categories,
                onPick = { day ->
                    month = YearMonth.from(LocalDate.parse(day))
                    onDayChange(day)
                    query = ""; searchOpen = false
                }
            )
        } else {
            when (sectionTab) {
                0 -> {
                    DayContent(
                        nb = nb,
                        date = selectedDay?.let(LocalDate::parse) ?: today,
                        calendar = calendar, categories = categories,
                        savingChecklist = savingChecklist,
                        joinedTodos = joinedTodos,
                        stickerIndexes = stickerIndexes,
                        bookId = effectiveBookId,
                        entryBookMap = prefs.entryNotebookMap,
                        filters = ActiveFilters(filterCategoryIds, filterMoods, filterHasTodo, filterSources),
                        onWrite = { onOpenChat("physical") },
                        onEdit = { editing = it },
                        onPlan = { entry, todo ->
                            if (!savingChecklist && "${entry.id}|${todo.id}" !in joinedTodos) {
                                savingChecklist = true
                                scope.launch {
                                    try {
                                        when (val result = repo.planFromTodo(entry.id, todo.id)) {
                                            is ServiceResult.Ok -> {
                                                joinedTodos = joinedTodos + "${entry.id}|${todo.id}"; error = null
                                            }
                                            is ServiceResult.Err -> error = result.message
                                        }
                                    } finally {
                                        savingChecklist = false
                                    }
                                }
                            }
                        },
                        onToggle = { entry, todo ->
                            if (!savingChecklist) {
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                savingChecklist = true
                                scope.launch {
                                    try {
                                        val updated = entry.copy(todos = entry.todos.map {
                                            if (it.id == todo.id) it.copy(done = !it.done) else it
                                        })
                                        when (val result = repo.editJournal(updated)) {
                                            is ServiceResult.Ok -> {
                                                calendar = calendar?.let { loaded ->
                                                    loaded.copy(entries = loaded.entries.map { if (it.id == entry.id) result.data else it })
                                                }
                                                error = null
                                            }
                                            is ServiceResult.Err -> error = result.message
                                        }
                                    } finally {
                                        savingChecklist = false
                                    }
                                }
                            }
                        },
                        onCycleSticker = { entry ->
                            val next = prefs.rotateSticker(entry.id, nb.stickers.size)
                            stickerIndexes = prefs.stickerIndexes
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            next
                        },
                        onPreviewImage = { idx -> previewImageIndex = idx },
                        onAssignToBook = { entryId ->
                            prefs.assignEntry(entryId, effectiveBookId)
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                        }
                    )
                    // 本月心情分布统计（跟随已加载当月数据）。
                    MoodStats(nb, calendar?.entries.orEmpty())
                }
                1 -> CategoryBoard(nb, categories, onManage = { manageCategories = true })
            }
        }

        if (calendar == null && error == null) {
            Text("正在铺开手账…", color = nb.muted, fontSize = 12.sp, modifier = Modifier.padding(vertical = 8.dp))
        }
        error?.let {
            Text(it, color = nb.accent, fontSize = 12.sp)
            TextButton(onClick = { retry++ }) { Text("重试", color = nb.accent) }
        }
    }
}

/* ------------------------------ 顶部标题 ------------------------------ */

@Composable
private fun DiaryHeader(
    nb: DiaryNotebook,
    searchOpen: Boolean,
    query: String,
    onQuery: (String) -> Unit,
    onToggleSearch: () -> Unit,
    onOpenFilter: () -> Unit,
    filterActive: Boolean
) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically) {
        Column {
            // 手写感：轻微斜体 + 字距 + 手绘感下划线（真手写字体见文件头注释）。
            Text("日 记", fontSize = 27.sp, fontWeight = FontWeight.SemiBold,
                fontStyle = FontStyle.Italic, color = nb.accent, letterSpacing = 2.sp,
                modifier = Modifier.semantics { contentDescription = "日记页面标题" })
            Box(Modifier.width(64.dp).height(3.dp).clip(RoundedCornerShape(2.dp))
                .background(nb.accentSoft))
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onToggleSearch) {
                Icon(Icons.Default.Search, contentDescription = "搜索当月日记", tint = nb.accent)
            }
            Box {
                IconButton(onClick = onOpenFilter) {
                    Icon(Icons.Default.FilterList,
                        contentDescription = if (filterActive) "筛选（已启用）" else "筛选日记", tint = nb.accent)
                }
                if (filterActive) {
                    Box(
                        Modifier.size(7.dp).clip(CircleShape).background(nb.dotTodo)
                            .align(Alignment.TopEnd)
                    )
                }
            }
        }
    }
    AnimatedVisibility(visible = searchOpen, enter = fadeIn() + expandVertically(),
        exit = fadeOut() + shrinkVertically()) {
        OutlinedTextField(
            value = query, onValueChange = onQuery,
            modifier = Modifier.fillMaxWidth().semantics { contentDescription = "搜索框，搜索当月日记" },
            singleLine = true,
            placeholder = { Text("在当月手账里找一找…", color = nb.muted) },
            leadingIcon = { Icon(Icons.Default.Search, contentDescription = null, tint = nb.muted) },
            trailingIcon = {
                if (query.isNotEmpty()) {
                    IconButton(onClick = { onQuery("") }) {
                        Icon(Icons.Default.Close, contentDescription = "清除搜索", tint = nb.muted)
                    }
                }
            }
        )
    }
}

/* ------------------------------ 日记本书签栏 ------------------------------ */

@Composable
private fun NotebookStrip(
    nb: DiaryNotebook,
    notebooks: List<DiaryNotebook>,
    selectedId: String,
    countFor: (String) -> Int,
    onSelect: (String) -> Unit,
    onNew: () -> Unit,
    onLongPress: (String) -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("我的手账", fontSize = 12.sp, color = nb.muted)
            Spacer(Modifier.width(6.dp))
            Text("·", color = nb.muted, fontSize = 12.sp)
            Spacer(Modifier.width(6.dp))
            Text("左右滑动换本 · 长按本可管理",
                fontSize = 11.sp, color = nb.muted, fontStyle = FontStyle.Italic)
        }
        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            notebooks.forEach { book ->
                NotebookTab(
                    book, selected = book.id == selectedId, count = countFor(book.id),
                    onClick = { onSelect(book.id) },
                    onLongClick = { onLongPress(book.id) }
                )
            }
            // 新建日记本入口
            Column(
                Modifier
                    .clip(RoundedCornerShape(14.dp))
                    .background(nb.accentSoft.copy(alpha = 0.5f))
                    .border(1.dp, nb.line, RoundedCornerShape(14.dp))
                    .clickable(onClick = onNew)
                    .padding(horizontal = 12.dp, vertical = 10.dp)
                    .semantics { contentDescription = "新建日记本" },
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center
            ) {
                Icon(Icons.Default.Add, contentDescription = null, tint = nb.accent,
                    modifier = Modifier.size(18.dp))
                Text("新建", fontSize = 11.sp, color = nb.accent)
            }
        }
    }
}

@Composable
private fun NotebookTab(
    book: DiaryNotebook, selected: Boolean, count: Int,
    onClick: () -> Unit, onLongClick: () -> Unit
) {
    val border by animateColorAsState(
        if (selected) book.accent else book.line, tween(240), label = "bookBorder"
    )
    val bg by animateColorAsState(
        if (selected) book.accent else book.paper, tween(240), label = "bookBg"
    )
    Column(
        Modifier
            .width(84.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(bg)
            .border(1.5.dp, border, RoundedCornerShape(14.dp))
            .pointerInput(book.id) {
                detectTapGestures(onTap = { onClick() }, onLongPress = { onLongClick() })
            }
            .padding(8.dp)
            .semantics { contentDescription = "${book.name}日记本，本月 $count 篇" },
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(4.dp)
    ) {
        // 小封面缩略图 / 书脊装饰（带纸张纹理）
        Box(
            Modifier
                .size(width = 46.dp, height = 30.dp)
                .clip(RoundedCornerShape(6.dp))
                .background(Brush.linearGradient(book.cover))
                .shadow(2.dp, RoundedCornerShape(6.dp)),
            contentAlignment = Alignment.Center
        ) {
            PaperTexture(book.paperStyle, book.line, book.accent)
            Box(Modifier.width(4.dp).height(30.dp).background(Color.White.copy(alpha = 0.25f)))
            Text(book.emoji, fontSize = 16.sp,
                modifier = Modifier.semantics { contentDescription = book.emoji })
        }
        Text(book.name, fontSize = 11.sp, fontWeight = FontWeight.SemiBold,
            color = if (selected) book.onSelected else book.ink, maxLines = 1)
        Text("本月 $count 篇", fontSize = 9.sp,
            color = if (selected) book.onSelected.copy(alpha = 0.85f) else book.muted)
    }
}

/* ------------------------------ 纸质手账日历 ------------------------------ */

@Composable
private fun PaperCalendarCard(
    month: YearMonth,
    today: LocalDate,
    nb: DiaryNotebook,
    entries: List<JournalEntry>,
    categories: List<JournalCategory>,
    selectedDay: String?,
    anniversaries: Set<String>,
    animDir: Int,
    reduceMotion: Boolean,
    onDay: (String) -> Unit,
    onMonth: (YearMonth) -> Unit,
    onToday: () -> Unit,
    onLongPressDay: (String) -> Unit,
    onDoubleTapToday: () -> Unit
) {
    val entriesByDay = entries.groupBy { it.day }
    val firstDow = month.atDay(1).dayOfWeek.value // 1 = 周一 … 7 = 周日
    val daysInMonth = month.lengthOfMonth()
    val totalCells = ((firstDow - 1 + daysInMonth + 6) / 7) * 7
    val writtenDays = entries.mapNotNull { runCatching { LocalDate.parse(it.day) }.getOrNull() }.toSet()
    val streak = run {
        var d = today; var n = 0
        while (d in writtenDays && n < 60) { n++; d = d.minusDays(1) }
        n
    }

    Box(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(20.dp))
            .border(1.dp, nb.line, RoundedCornerShape(20.dp))
            .shadow(4.dp, RoundedCornerShape(20.dp), ambientColor = nb.accent.copy(alpha = 0.06f))
    ) {
        // 纸张底色 + 真实纹理层
        Box(Modifier.fillMaxWidth().background(Brush.linearGradient(listOf(nb.paper, nb.paperAlt))))
        PaperTexture(nb.paperStyle, nb.line, nb.accent)

        Column(
            Modifier
                .fillMaxWidth()
                .pointerInput(month) {
                    // 手势内局部累积：每次触摸序列独立计算，避免读到重组外的旧 state。
                    var totalDrag = 0f
                    detectHorizontalDragGestures(
                        onDragEnd = { totalDrag = 0f },
                        onDragCancel = { totalDrag = 0f },
                        onHorizontalDrag = { _, amount ->
                            totalDrag += amount
                            if (abs(totalDrag) > 56f) {
                                onMonth(if (totalDrag > 0) month.minusMonths(1) else month.plusMonths(1))
                                totalDrag = 0f
                            }
                        }
                    )
                }
                .padding(horizontal = 14.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            // 月份吊牌（居中）+ 回到今天（带方向过渡动画）
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.weight(1f), contentAlignment = Alignment.CenterStart) {
                    Text("${nb.emoji} ${nb.paperStyle.label()}", fontSize = 11.sp, color = nb.muted,
                        modifier = Modifier.semantics { contentDescription = "${nb.name}，${nb.paperStyle.label()}" })
                }
                AnimatedContent(
                    targetState = month,
                    transitionSpec = {
                        if (reduceMotion) {
                            fadeIn(tween(0)) togetherWith fadeOut(tween(0))
                        } else if (animDir > 0) {
                            (slideInHorizontally(tween(240)) { it / 4 } + fadeIn(tween(240))) togetherWith
                                (slideOutHorizontally(tween(200)) { -it / 4 } + fadeOut(tween(200)))
                        } else {
                            (slideInHorizontally(tween(240)) { -it / 4 } + fadeIn(tween(240))) togetherWith
                                (slideOutHorizontally(tween(200)) { it / 4 } + fadeOut(tween(200)))
                        }
                    },
                    label = "monthTag"
                ) { m ->
                    Row(verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                        IconButton(onClick = { onMonth(m.minusMonths(1)) }, modifier = Modifier.size(28.dp)) {
                            Icon(Icons.Default.KeyboardArrowLeft, contentDescription = "上个月", tint = nb.accent)
                        }
                        Box(
                            Modifier
                                .clip(RoundedCornerShape(12.dp))
                                .background(nb.accent)
                                .padding(horizontal = 12.dp, vertical = 4.dp)
                        ) {
                            Text("${m.year}年${m.monthValue}月", fontSize = 13.sp,
                                fontWeight = FontWeight.SemiBold, color = nb.onSelected)
                        }
                        IconButton(onClick = { onMonth(m.plusMonths(1)) }, modifier = Modifier.size(28.dp)) {
                            Icon(Icons.Default.KeyboardArrowRight, contentDescription = "下个月", tint = nb.accent)
                        }
                    }
                }
                Box(Modifier.weight(1f), contentAlignment = Alignment.CenterEnd) {
                    Row(
                        Modifier
                            .clip(RoundedCornerShape(12.dp))
                            .background(nb.accentSoft)
                            .clickable(onClick = onToday)
                            .padding(horizontal = 8.dp, vertical = 4.dp)
                            .semantics { contentDescription = "回到今天" },
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(2.dp)
                    ) {
                        Icon(Icons.Default.CalendarToday, contentDescription = null,
                            tint = nb.accent, modifier = Modifier.size(12.dp))
                        Text("今天", fontSize = 10.sp, color = nb.accent)
                    }
                }
            }

            // 星期行（周末暖色）
            Row(Modifier.fillMaxWidth()) {
                listOf("一", "二", "三", "四", "五", "六", "日").forEachIndexed { idx, label ->
                    Box(Modifier.weight(1f), contentAlignment = Alignment.Center) {
                        Text(label, fontSize = 11.sp,
                            color = if (idx >= 5) nb.accent else nb.muted,
                            fontWeight = if (idx >= 5) FontWeight.SemiBold else FontWeight.Normal)
                    }
                }
            }

            // 7 列紧凑日期格（约 6 行 × 36dp = 216dp，是整页约 1/3 高度）
            repeat(totalCells / 7) { week ->
                Row(Modifier.fillMaxWidth()) {
                    repeat(7) { col ->
                        val idx = week * 7 + col
                        val dayNum = idx - (firstDow - 1) + 1
                        val (date, inMonth) = when {
                            dayNum < 1 -> {
                                val prev = month.minusMonths(1)
                                prev.atDay(prev.lengthOfMonth() + dayNum) to false
                            }
                            dayNum > daysInMonth -> {
                                val next = month.plusMonths(1)
                                next.atDay(dayNum - daysInMonth) to false
                            }
                            else -> month.atDay(dayNum) to true
                        }
                        val dayKey = date.toString()
                        CalendarCell(
                            date = date, inMonth = inMonth, isWeekend = col >= 5,
                            isToday = date == today,
                            selected = selectedDay == dayKey,
                            marks = marksFor(entriesByDay[dayKey].orEmpty()).copy(
                                anniv = dayKey in anniversaries
                            ),
                            nb = nb,
                            onClick = {
                                if (inMonth) onDay(dayKey)
                                else onMonth(YearMonth.from(date))
                            },
                            onLongClick = { if (inMonth) onLongPressDay(dayKey) },
                            onDoubleClickToday = if (date == today) onDoubleTapToday else null
                        )
                    }
                }
            }

            // 图例 + 温柔文案
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                LegendDot(nb, nb.dotDiary, "有日记"); Spacer(Modifier.width(8.dp))
                LegendDot(nb, nb.dotTodo, "待办"); Spacer(Modifier.width(8.dp))
                LegendDot(nb, nb.dotAnniv, "纪念日")
                Spacer(Modifier.weight(1f))
                Text("本月已写 ${entries.size} 篇 · 连续 $streak 天", fontSize = 10.sp, color = nb.accent)
            }
            Text("${nb.paperStyle.moodHint()} · 长按日期可快捷操作",
                fontSize = 10.sp, color = nb.muted, fontStyle = FontStyle.Italic)
        }
    }
}

@Composable
private fun CalendarCell(
    date: LocalDate, inMonth: Boolean, isWeekend: Boolean, isToday: Boolean,
    selected: Boolean, marks: DayMarks, nb: DiaryNotebook,
    onClick: () -> Unit, onLongClick: () -> Unit, onDoubleClickToday: (() -> Unit)?
) {
    val cellBg by animateColorAsState(
        when {
            selected -> nb.selected
            isToday -> nb.accentSoft
            isWeekend && inMonth -> nb.accentSoft.copy(alpha = 0.45f)
            else -> Color.Transparent
        }, tween(200), label = "cellBg"
    )
    val contentAlpha = if (inMonth) 1f else 0.35f
    val desc = buildString {
        append("${date.monthValue}月${date.dayOfMonth}日")
        if (marks.diary) append("，有日记")
        if (marks.todo) append("，有待办")
        if (marks.anniv) append("，纪念日")
        if (isToday) append("，今天")
    }
    Box(
        Modifier
            .weight(1f)
            .height(36.dp)
            .clip(RoundedCornerShape(10.dp))
            .background(cellBg)
            .semantics { contentDescription = desc }
            .pointerInput(date, onDoubleClickToday) {
                detectTapGestures(
                    onTap = { onClick() },
                    onLongPress = { onLongClick() },
                    onDoubleTap = { onDoubleClickToday?.invoke() }
                )
            }
            .padding(bottom = 2.dp),
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center) {
            Box(contentAlignment = Alignment.Center) {
                Text(date.dayOfMonth.toString(),
                    fontSize = 12.sp,
                    fontWeight = if (isToday || selected) FontWeight.Bold else FontWeight.Normal,
                    color = when {
                        selected -> nb.onSelected
                        isToday -> nb.accent
                        !inMonth -> nb.muted
                        else -> nb.ink
                    }.copy(alpha = contentAlpha))
                if (isToday && !selected) {
                    Text("⭐", fontSize = 8.sp, modifier = Modifier
                        .align(Alignment.TopEnd)
                        .graphicsLayer { translationX = 6f; translationY = -6f }
                        .semantics { contentDescription = "今天，双击回到今天" })
                }
                if (marks.anniv) {
                    Text("🎂", fontSize = 8.sp, modifier = Modifier
                        .align(Alignment.TopStart)
                        .graphicsLayer { translationX = -5f; translationY = -6f }
                        .semantics { contentDescription = "纪念日" })
                }
            }
            // 状态：优先心情 emoji（有日记时），否则圆点。
            Row(horizontalArrangement = Arrangement.spacedBy(2.dp),
                modifier = Modifier.height(5.dp),
                verticalAlignment = Alignment.CenterVertically) {
                if (marks.diary) {
                    Text(marks.moodEmoji, fontSize = 8.sp,
                        modifier = Modifier.semantics { contentDescription = "心情 ${marks.moodLabel}" })
                } else if (marks.todo) {
                    Dot(nb.dotTodo, selected)
                } else if (marks.anniv) {
                    Dot(nb.dotAnniv, selected)
                } else {
                    Spacer(Modifier.size(3.dp))
                }
                if (marks.diary && marks.todo) Dot(nb.dotTodo, selected)
                if (marks.diary && marks.anniv) Dot(nb.dotAnniv, selected)
            }
        }
    }
}

@Composable
private fun Dot(color: Color, onDark: Boolean) {
    Box(Modifier.size(4.dp).clip(CircleShape)
        .background(if (onDark) color.copy(alpha = 0.95f) else color))
}

@Composable
private fun LegendDot(nb: DiaryNotebook, color: Color, label: String) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        Box(Modifier.size(6.dp).clip(CircleShape).background(color))
        Text(label, fontSize = 10.sp, color = nb.muted)
    }
}

/* ------------------------------ 胶囊分段 Tab ------------------------------ */

@Composable
private fun SectionTabs(nb: DiaryNotebook, selected: Int, onSelect: (Int) -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(nb.accentSoft.copy(alpha = 0.45f))
            .border(1.dp, nb.line, RoundedCornerShape(16.dp))
            .padding(4.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp)
    ) {
        listOf("今天", "任务分类", "其他日记").forEachIndexed { index, label ->
            val active = selected == index
            Box(
                Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(12.dp))
                    .background(if (active) nb.selected else Color.Transparent)
                    .clickable { onSelect(index) }
                    .padding(vertical = 8.dp),
                contentAlignment = Alignment.Center
            ) {
                Text(label, fontSize = 12.sp, fontWeight = FontWeight.Medium,
                    color = if (active) nb.onSelected else nb.muted)
            }
        }
    }
}

/* ------------------------------ 下方内容区 ------------------------------ */

@Composable
private fun DayContent(
    nb: DiaryNotebook,
    date: LocalDate,
    calendar: JournalMonth?,
    categories: List<JournalCategory>,
    savingChecklist: Boolean,
    joinedTodos: Set<String>,
    stickerIndexes: Map<String, Int>,
    bookId: String,
    entryBookMap: Map<String, String>,
    filters: ActiveFilters,
    onWrite: () -> Unit,
    onEdit: (JournalEntry) -> Unit,
    onPlan: (JournalEntry, JournalTodo) -> Unit,
    onToggle: (JournalEntry, JournalTodo) -> Unit,
    onCycleSticker: (JournalEntry) -> Int,
    onPreviewImage: (Int) -> Unit,
    onAssignToBook: (String) -> Unit
) {
    val catById = categories.associateBy { it.id }
    val entries = calendar?.entries.orEmpty()
        .filter { it.day == date.toString() }
        .filter { e -> entryBookMap[e.id] == null || entryBookMap[e.id] == bookId }
        .filter { e -> matchesFilters(e, filters, catById) }

    AnimatedVisibility(visible = entries.isEmpty(), enter = fadeIn(), exit = fadeOut()) {
        EmptyDiaryState(nb, date, onWrite)
    }
    entries.forEach { entry ->
        key(entry.id) {
            AnimatedVisibility(visible = true, enter = fadeIn() + expandVertically(),
                exit = fadeOut() + shrinkVertically()) {
                DiaryEntryCard(
                    nb = nb, entry = entry, categories = categories,
                    enabled = !savingChecklist, joinedTodos = joinedTodos,
                    stickerIndex = stickerIndexes[entry.id] ?: 0,
                    onEdit = { onEdit(entry) },
                    onPlan = { todo -> onPlan(entry, todo) },
                    onToggle = { todo -> onToggle(entry, todo) },
                    onCycleSticker = { onCycleSticker(entry) },
                    onPreviewImage = onPreviewImage,
                    onAssignToBook = { onAssignToBook(entry.id) }
                )
                Spacer(Modifier.height(10.dp))
            }
        }
    }
}

@Composable
private fun EmptyDiaryState(nb: DiaryNotebook, date: LocalDate, onWrite: () -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(nb.paper)
            .border(1.dp, nb.line, RoundedCornerShape(18.dp))
            .padding(vertical = 26.dp, horizontal = 16.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        Text("📖 ✏️", fontSize = 34.sp,
            modifier = Modifier.semantics { contentDescription = "空白日记插画" })
        Text("${date.monthValue}月${date.dayOfMonth}日，还是空白的一页",
            fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = nb.ink)
        Text("和搭子聊几句，把它轻轻写下来吧", fontSize = 12.sp, color = nb.muted)
        Text("小提示：顶部的日记本书签可以左右滑动哦",
            fontSize = 10.sp, color = nb.accent, fontStyle = FontStyle.Italic)
        Spacer(Modifier.height(4.dp))
        Button(onClick = onWrite, shape = RoundedCornerShape(12.dp)) {
            Text("写下今天", color = Color.White)
        }
    }
}

@Composable
private fun DiaryEntryCard(
    nb: DiaryNotebook,
    entry: JournalEntry,
    categories: List<JournalCategory>,
    enabled: Boolean,
    joinedTodos: Set<String>,
    stickerIndex: Int,
    onEdit: () -> Unit,
    onPlan: (JournalTodo) -> Unit,
    onToggle: (JournalTodo) -> Unit,
    onCycleSticker: () -> Int,
    onPreviewImage: (Int) -> Unit,
    onAssignToBook: () -> Unit
) {
    val (moodEmoji, moodLabel) = moodOf(entry)
    var sticker by remember(entry.id) { mutableStateOf(stickerIndex) }
    var expanded by remember(entry.id) { mutableStateOf(false) }
    val summaryText = entry.summary.ifBlank { "这一页还没有写下摘要" }
    val canFold = summaryText.length > 90
    val shownSummary = if (canFold && !expanded) summaryText.take(90) + "…" else summaryText
    val stickerChar = nb.stickers[sticker.coerceIn(nb.stickers.indices)]
    val roleLabel = if (entry.role == "physical") "生理搭子" else "心理搭子"

    Box(Modifier.fillMaxWidth()) {
        Column(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(18.dp))
                .background(nb.paper)
                .border(1.dp, nb.line, RoundedCornerShape(18.dp))
                .shadow(3.dp, RoundedCornerShape(18.dp), ambientColor = nb.accent.copy(alpha = 0.05f))
                .padding(horizontal = 14.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(9.dp)
        ) {
            // 时间 + 心情 + 来源
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(Modifier.size(38.dp).clip(RoundedCornerShape(12.dp))
                        .background(nb.accentSoft), contentAlignment = Alignment.Center) {
                        Text(moodEmoji, fontSize = 20.sp,
                            modifier = Modifier.semantics { contentDescription = "心情 $moodLabel" })
                    }
                    Column {
                        Text(entry.day, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = nb.ink)
                        Text("$roleLabel · $moodLabel", fontSize = 11.sp, color = nb.muted)
                    }
                }
                TextButton(enabled = enabled, onClick = onEdit) {
                    Text("编辑", color = nb.accent, fontSize = 12.sp)
                }
            }

            // 摘要（超长折叠）
            Text("摘 要", fontSize = 10.sp, color = nb.accent, fontWeight = FontWeight.SemiBold)
            Text(shownSummary, fontSize = 13.sp, color = nb.ink, maxLines = if (canFold && !expanded) 3 else Int.MAX_VALUE)
            if (canFold) {
                Text(if (expanded) "收起" else "展开全文", fontSize = 11.sp, color = nb.accent,
                    modifier = Modifier.clickable { expanded = !expanded }
                        .semantics { contentDescription = if (expanded) "收起摘要" else "展开摘要全文" })
            }

            // 图片缩略图（装饰占位，可点开全屏预览；接入真实图片字段后替换这里）
            ImageArea(nb, onPreviewImage)

            // 标签：分类 + 来源
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                entry.todos.mapNotNull { t -> categories.find { c -> c.id == t.categoryId }?.name }
                    .distinct().take(3).forEach { tag -> Tag(nb, "#$tag") }
                Tag(nb, if (entry.modeUsed == "mock") "#本地整理" else "#对话手账")
            }

            // 待办（保留第 08 轮勾选 / 加入计划逻辑；完成态删除线 + 颜色过渡）
            if (entry.todos.isNotEmpty()) {
                Text("小 待 办", fontSize = 10.sp, color = nb.accent, fontWeight = FontWeight.SemiBold)
                entry.todos.forEach { item ->
                    val category = categories.find { it.id == item.categoryId }
                    val joined = "${entry.id}|${item.id}" in joinedTodos
                    val todoTextColor by animateColorAsState(
                        if (item.done) nb.muted else nb.ink, tween(220), label = "todoColor"
                    )
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                        Checkbox(item.done, onCheckedChange = { onToggle(item) }, enabled = enabled)
                        Text(
                            (category?.name?.plus(" · ") ?: "") + item.title,
                            fontSize = 12.sp, color = todoTextColor,
                            textDecoration = if (item.done) androidx.compose.ui.text.style.TextDecoration.LineThrough else null,
                            modifier = Modifier.weight(1f)
                        )
                        TextButton(enabled = enabled && !joined, onClick = { onPlan(item) }) {
                            Text(if (joined) "已加入" else "加入计划", fontSize = 11.sp, color = nb.accent)
                        }
                    }
                }
            }

            // 搭子留言 · 只读
            Column(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(nb.accentSoft.copy(alpha = 0.5f))
                    .padding(10.dp),
                verticalArrangement = Arrangement.spacedBy(3.dp)
            ) {
                Text("搭子留言 · 只读", fontSize = 10.sp, color = nb.accent, fontWeight = FontWeight.SemiBold)
                Text(entry.companionMessage, fontSize = 12.sp, color = nb.ink)
            }

            // 归入当前本（本地篇数独立统计的手动归属入口）
            TextButton(onClick = onAssignToBook) {
                Text("归入「${nb.name}」", fontSize = 11.sp, color = nb.accent)
            }
        }

        // 胶带 / 贴纸装饰（点击循环切换，轻微旋转/弹跳反馈）
        Box(
            Modifier
                .align(Alignment.TopEnd)
                .padding(top = -2.dp, end = 12.dp)
                .graphicsLayer { rotationZ = if (sticker % 2 == 0) 8f else -8f }
                .clip(RoundedCornerShape(3.dp))
                .background(nb.accentSoft.copy(alpha = 0.85f))
                .clickable {
                    sticker = onCycleSticker()
                }
                .padding(horizontal = 8.dp, vertical = 2.dp)
                .semantics { contentDescription = "贴纸 $stickerChar，点击切换" }
        ) { Text(stickerChar, fontSize = 13.sp) }
    }
}

@Composable
private fun ImageArea(nb: DiaryNotebook, onPreview: (Int) -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        repeat(3) { i ->
            Box(
                Modifier
                    .size(width = 56.dp, height = 44.dp)
                    .clip(RoundedCornerShape(8.dp))
                    .background(Brush.linearGradient(listOf(nb.accentSoft, nb.paperAlt)))
                    .border(1.dp, nb.line, RoundedCornerShape(8.dp))
                    .clickable { onPreview(i) }
                    .semantics { contentDescription = "查看第 ${i + 1} 张图片预览" },
                contentAlignment = Alignment.Center
            ) {
                Text(listOf("🌤️", "🌿", "📷")[i], fontSize = 16.sp)
            }
        }
    }
}

@Composable
private fun Tag(nb: DiaryNotebook, text: String) {
    Box(Modifier.clip(RoundedCornerShape(8.dp)).background(nb.accentSoft)
        .padding(horizontal = 8.dp, vertical = 3.dp)) {
        Text(text, fontSize = 10.sp, color = nb.accent)
    }
}

@Composable
private fun CategoryBoard(nb: DiaryNotebook, categories: List<JournalCategory>, onManage: () -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(nb.paper)
            .border(1.dp, nb.line, RoundedCornerShape(18.dp))
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        Text("任务分类索引贴纸", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = nb.ink)
        if (categories.isEmpty()) {
            Text("还没有分类，先建一个吧", fontSize = 12.sp, color = nb.muted)
        } else {
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                categories.forEach { c ->
                    Row(verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                        modifier = Modifier.clip(RoundedCornerShape(10.dp))
                            .background(nb.accentSoft).padding(horizontal = 10.dp, vertical = 6.dp)) {
                        Box(Modifier.size(9.dp).clip(CircleShape).background(categoryColor(c)))
                        Text(c.name, fontSize = 11.sp, color = nb.ink)
                    }
                }
            }
        }
        TextButton(onClick = onManage) { Text("管理分类", color = nb.accent, fontSize = 12.sp) }
    }
}

/* ------------------------------ 编辑 / 分类 / 新建 ------------------------------ */

@Composable
private fun JournalEditor(
    repo: MoriRepository,
    nb: DiaryNotebook,
    entry: JournalEntry,
    categories: List<JournalCategory>,
    onCancel: () -> Unit,
    onSaved: (JournalEntry) -> Unit
) {
    var draft by remember(entry.id) { mutableStateOf(entry) }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    Column(Modifier.fillMaxSize().background(nb.bg).padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically) {
            TextButton(enabled = !saving, onClick = onCancel) { Text("取消编辑", color = nb.accent) }
            Button(enabled = !saving && draft.todos.none { it.title.isBlank() }, onClick = {
                saving = true
                scope.launch {
                    try {
                        when (val result = repo.editJournal(draft)) {
                            is ServiceResult.Ok -> onSaved(result.data)
                            is ServiceResult.Err -> error = result.message
                        }
                    } finally {
                        saving = false
                    }
                }
            }) { Text(if (saving) "保存中…" else "保存日记") }
        }
        error?.let { Text(it, color = nb.accent, fontSize = 12.sp) }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            OutlinedTextField(draft.summary, { draft = draft.copy(summary = it.take(2000)) },
                modifier = Modifier.fillMaxWidth(), label = { Text("摘要") }, minLines = 2, enabled = !saving)
            OutlinedTextField(draft.feelings, { draft = draft.copy(feelings = it.take(2000)) },
                modifier = Modifier.fillMaxWidth(), label = { Text("感受") }, minLines = 2, enabled = !saving)
            ThemedCard(nb, "待办") {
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
                    }
                }
                TextButton(enabled = !saving && categories.isNotEmpty() && draft.todos.size < 30, onClick = {
                    draft = draft.copy(todos = draft.todos + JournalTodo(
                        UUID.randomUUID().toString(), "", categories.first().id))
                }) { Text("＋ 添加待办", color = nb.accent) }
            }
            ThemedCard(nb, "搭子留言 · 只读") { Text(entry.companionMessage, color = nb.ink) }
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
    var themeId by remember { mutableStateOf(base.id) }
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

@Composable
private fun ThemedCard(nb: DiaryNotebook, title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp))
            .background(nb.paper).border(1.dp, nb.line, RoundedCornerShape(14.dp)).padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp)
    ) {
        Text(title, color = nb.accent, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
        content()
    }
}

/* ------------------------------ 辅助 ------------------------------ */

private data class DayMarks(
    val diary: Boolean, val todo: Boolean, val anniv: Boolean,
    val moodEmoji: String = "📖", val moodLabel: String = "记一笔"
)

private fun marksFor(dayEntries: List<JournalEntry>): DayMarks {
    val (emoji, label) = dayEntries.firstOrNull()?.let { moodOf(it) } ?: ("📖" to "记一笔")
    return DayMarks(
        diary = dayEntries.isNotEmpty(),
        todo = dayEntries.any { it.todos.isNotEmpty() },
        anniv = dayEntries.any {
            Regex("纪念日|周年|生日|anniversary").containsMatchIn(it.feelings + it.summary)
        },
        moodEmoji = emoji, moodLabel = label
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
        val src = if (entry.modeUsed == "mock") "local" else "chat"
        if (src !in f.sources) return false
    }
    return true
}

private fun moodKey(entry: JournalEntry): String = moodOf(entry).second // 晴朗 / 想抱抱 / 平静 / 记一笔

/** 每本日记本独立篇数：未归属的条目算在所有本（默认本视图），已归属的只算对应本。 */
private fun visibleCountFor(entries: List<JournalEntry>, bookId: String, map: Map<String, String>): Int =
    entries.count { e -> map[e.id] == null || map[e.id] == bookId }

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

private fun PaperStyle.label(): String = when (this) {
    PaperStyle.KRAFT -> "牛皮纸"
    PaperStyle.GRID -> "细格纸"
    PaperStyle.DOT -> "圆点纸"
    PaperStyle.DARK -> "暖纹纸"
    PaperStyle.DESSERT -> "甜点纸"
}

private fun categoryColor(category: JournalCategory?): Color = category?.color?.removePrefix("#")
    ?.toLongOrNull(16)?.let { Color((it or 0xFF000000).toInt()) } ?: Color(0xFFDDD8CC)

/* ------------------------------ 当月搜索结果 ------------------------------ */

@Composable
private fun SearchResults(
    nb: DiaryNotebook,
    query: String,
    entries: List<JournalEntry>,
    categories: List<JournalCategory>,
    onPick: (String) -> Unit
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
                        .clickable { onPick(entry.day) }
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
private fun ImagePreviewDialog(nb: DiaryNotebook, index: Int, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("图片预览 · ${index + 1}/3", color = nb.ink) },
        text = {
            Box(
                Modifier.fillMaxWidth().height(260.dp).clip(RoundedCornerShape(16.dp))
                    .background(Brush.linearGradient(listOf(nb.accentSoft, nb.cover.first(), nb.cover.last()))),
                contentAlignment = Alignment.Center
            ) {
                PaperTexture(nb.paperStyle, nb.line, nb.accent)
                Text(listOf("🌤️", "🌿", "📷")[index.coerceIn(0, 2)], fontSize = 72.sp,
                    modifier = Modifier.semantics { contentDescription = "图片 mock 预览" })
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("关闭", color = nb.accent) } }
    )
}

/* ------------------------------ 连续打卡贴纸提示 ------------------------------ */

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
