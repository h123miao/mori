package com.mori.app.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.Clock
import com.mori.app.data.JournalCategory
import com.mori.app.data.JournalEntry
import com.mori.app.data.JournalMonth
import com.mori.app.data.JournalTodo
import com.mori.app.data.MoriRepository
import com.mori.app.data.ServiceResult
import com.mori.app.ui.theme.Cream
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.Ink
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MutedInk
import com.mori.app.ui.theme.PaleGreen
import com.mori.app.ui.theme.PaleOrange
import com.mori.app.ui.theme.WarmOrange
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.YearMonth
import java.util.UUID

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
    val scope = rememberCoroutineScope()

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
    BackHandler(selectedDay != null || earlier || editing != null) {
        when {
            editing != null -> editing = null
            earlier -> earlier = false
            else -> onDayChange(null)
        }
    }
    if (earlier) {
        EarlierDiaries(repo, onOpenChat, onBack = { earlier = false })
        return
    }
    val categories = calendar?.categories.orEmpty()
    if (manageCategories) {
        JournalCategories(repo, categories, onSaved = { updated ->
            calendar = calendar?.let {
                it.copy(categories = (it.categories + updated).associateBy(JournalCategory::id).values.toList())
            }
        }, onClose = { manageCategories = false })
    }
    editing?.let { entry ->
        JournalEditor(repo, entry, categories, onCancel = { editing = null }, onSaved = { saved ->
            calendar = calendar?.let { loaded ->
                loaded.copy(entries = loaded.entries.map { if (it.id == saved.id) saved else it })
            }
            editing = null
        })
        return
    }
    Column(
        Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        if (selectedDay != null) {
            TextButton(onClick = { onDayChange(null) }) { Text("‹ 返回月历") }
            val date = LocalDate.parse(selectedDay)
            Text(date.monthValue.toString() + "月" + date.dayOfMonth + "日", fontSize = 26.sp,
                fontWeight = FontWeight.Bold, color = Ink)
            val entries = calendar?.entries.orEmpty().filter { it.day == selectedDay }
            if (calendar != null && entries.isEmpty()) Text("这一天还没有日记", color = MutedInk)
            entries.forEach { entry ->
                JournalDetails(
                    entry, categories, enabled = !savingChecklist, onEdit = { editing = entry },
                    joinedTodos = joinedTodos,
                    onPlan = { todo ->
                        if (!savingChecklist && "${entry.id}|${todo.id}" !in joinedTodos) {
                            savingChecklist = true
                            scope.launch {
                                try {
                                    when (val result = repo.planFromTodo(entry.id, todo.id)) {
                                        is ServiceResult.Ok -> {
                                            joinedTodos = joinedTodos + "${entry.id}|${todo.id}"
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
                    onToggle = { todo ->
                        if (!savingChecklist) {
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
                    }
                )
            }
        } else {
            Text("日记", fontSize = 28.sp, fontWeight = FontWeight.Bold, color = Ink)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = { month = month.minusMonths(1) }) { Text("‹ 上月") }
                Text(month.year.toString() + "年" + month.monthValue + "月", fontSize = 20.sp, fontWeight = FontWeight.Bold)
                TextButton(onClick = { month = month.plusMonths(1) }) { Text("下月 ›") }
            }
            JournalCalendar(month, today, calendar?.entries.orEmpty(), categories, onDayChange)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                TextButton(onClick = { month = YearMonth.from(today) }) { Text("今天") }
                TextButton(enabled = calendar != null, onClick = { manageCategories = true }) { Text("任务分类") }
                TextButton(onClick = { earlier = true }) { Text("其他日记") }
            }
            if (categories.isNotEmpty()) {
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    categories.forEach { category ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Box(Modifier.size(9.dp).background(categoryColor(category), CircleShape))
                            Spacer(Modifier.width(5.dp))
                            Text(category.name, color = MutedInk, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
        if (calendar == null && error == null) Text("正在加载日记…", color = MutedInk)
        error?.let {
            Text(it, color = WarmOrange)
            TextButton(onClick = { retry++ }) { Text("重试") }
        }
    }
}

@Composable
private fun JournalCalendar(
    month: YearMonth,
    today: LocalDate,
    entries: List<JournalEntry>,
    categories: List<JournalCategory>,
    onDay: (String) -> Unit
) {
    val categoriesById = categories.associateBy { it.id }
    val entriesByDay = entries.groupBy { it.day }
    val offset = month.atDay(1).dayOfWeek.value - 1
    Row(Modifier.fillMaxWidth()) {
        listOf("一", "二", "三", "四", "五", "六", "日").forEach { label ->
            Box(Modifier.weight(1f), contentAlignment = Alignment.Center) { Text(label, color = MutedInk) }
        }
    }
    val weeks = (offset + month.lengthOfMonth() + 6) / 7
    repeat(weeks) { week ->
        HorizontalDivider(color = LineColor)
        Row(Modifier.fillMaxWidth()) {
            repeat(7) { index ->
                val dayNumber = week * 7 + index - offset + 1
                if (dayNumber !in 1..month.lengthOfMonth()) {
                    Spacer(Modifier.weight(1f))
                } else {
                    val date = month.atDay(dayNumber)
                    val day = date.toString()
                    val dayEntries = entriesByDay[day].orEmpty()
                    val todos = dayEntries.flatMap { it.todos }
                    Column(
                        Modifier.weight(1f).height(72.dp).padding(2.dp)
                            .background(if (date == today) PaleGreen else Cream, RoundedCornerShape(8.dp))
                            .semantics { contentDescription = date.monthValue.toString() + "月" + dayNumber + "日" }
                            .clickable { onDay(day) }.padding(horizontal = 3.dp, vertical = 4.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Text(dayNumber.toString(), color = if (date == today) DeepGreen else Ink)
                        todos.take(3).forEach { task ->
                            Spacer(Modifier.height(3.dp))
                            Box(Modifier.fillMaxWidth().height(4.dp)
                                .background(categoryColor(categoriesById[task.categoryId]), RoundedCornerShape(4.dp)))
                        }
                        if (todos.size > 3) Text("+" + (todos.size - 3), fontSize = 9.sp, color = MutedInk)
                        if (dayEntries.isNotEmpty() && todos.isEmpty()) {
                            Spacer(Modifier.height(5.dp))
                            Box(Modifier.size(5.dp).background(DeepGreen, CircleShape))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun JournalDetails(
    entry: JournalEntry, categories: List<JournalCategory>, enabled: Boolean, onEdit: () -> Unit,
    joinedTodos: Set<String> = emptySet(),
    onPlan: (JournalTodo) -> Unit = {},
    onToggle: (JournalTodo) -> Unit
) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically) {
        val role = if (entry.role == "physical") "生理搭子" else "心理搭子"
        Text(role + if (entry.modeUsed == "mock") " · 本地整理" else " · 对话手账", color = DeepGreen)
        TextButton(enabled = enabled, onClick = onEdit) { Text("编辑") }
    }
    JournalCard("摘要") { Text(entry.summary.ifBlank { "暂无摘要" }, color = Ink) }
    JournalCard("感受") { Text(entry.feelings.ifBlank { "暂无感受记录" }, color = Ink) }
    JournalCard("待办") {
        if (entry.todos.isEmpty()) Text("暂无待办", color = MutedInk)
        entry.todos.forEach { item ->
            val category = categories.find { it.id == item.categoryId }
            val joined = "${entry.id}|${item.id}" in joinedTodos
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Checkbox(item.done, onCheckedChange = { onToggle(item) }, enabled = enabled)
                Box(Modifier.size(9.dp).background(categoryColor(category), CircleShape))
                Spacer(Modifier.width(7.dp))
                Text((category?.name?.plus(" · ") ?: "") + item.title,
                    modifier = Modifier.weight(1f))
                TextButton(enabled = enabled && !joined, onClick = { onPlan(item) }) {
                    Text(if (joined) "已加入" else "加入计划", fontSize = 11.sp)
                }
            }
        }
    }
    JournalCard("搭子留言 · 只读", PaleOrange) { Text(entry.companionMessage, color = Ink) }
}

@Composable
private fun JournalCard(title: String, background: Color = CreamCard, content: @Composable ColumnScope.() -> Unit) {
    val shape = RoundedCornerShape(14.dp)
    Column(Modifier.fillMaxWidth().background(background, shape).border(1.dp, LineColor, shape).padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Text(title, color = DeepGreen, fontWeight = FontWeight.SemiBold)
        content()
    }
}

@Composable
private fun JournalEditor(
    repo: MoriRepository,
    entry: JournalEntry,
    categories: List<JournalCategory>,
    onCancel: () -> Unit,
    onSaved: (JournalEntry) -> Unit
) {
    var draft by remember(entry.id) { mutableStateOf(entry) }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    Column(Modifier.fillMaxSize().background(Cream).padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(
            Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            TextButton(enabled = !saving, onClick = onCancel) { Text("取消编辑") }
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
        error?.let { Text(it, color = WarmOrange) }
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            OutlinedTextField(draft.summary, { draft = draft.copy(summary = it.take(2000)) },
                modifier = Modifier.fillMaxWidth(), label = { Text("摘要") }, minLines = 2, enabled = !saving)
            OutlinedTextField(draft.feelings, { draft = draft.copy(feelings = it.take(2000)) },
                modifier = Modifier.fillMaxWidth(), label = { Text("感受") }, minLines = 2, enabled = !saving)
            JournalCard("待办") {
                draft.todos.forEach { item ->
                    androidx.compose.runtime.key(item.id) {
                        var menu by remember { mutableStateOf(false) }
                        fun update(value: JournalTodo) { draft = draft.copy(todos = draft.todos.map { if (it.id == item.id) value else it }) }
                        OutlinedTextField(item.title, { update(item.copy(title = it.take(160))) },
                            Modifier.fillMaxWidth(), label = { Text("待办名称") }, enabled = !saving)
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(item.done, { update(item.copy(done = it)) }, enabled = !saving)
                            Box(Modifier.weight(1f)) {
                                TextButton(onClick = { menu = true }, enabled = !saving) {
                                    Text(categories.find { it.id == item.categoryId }?.name ?: "选择分类")
                                }
                                DropdownMenu(menu, onDismissRequest = { menu = false }) {
                                    categories.forEach { category ->
                                        DropdownMenuItem(text = { Text(category.name) }, onClick = {
                                            update(item.copy(categoryId = category.id))
                                            menu = false
                                        })
                                    }
                                }
                            }
                            TextButton(enabled = !saving, onClick = {
                                draft = draft.copy(todos = draft.todos.filterNot { it.id == item.id })
                            }) { Text("移除") }
                        }
                    }
                }
                TextButton(enabled = !saving && categories.isNotEmpty() && draft.todos.size < 30, onClick = {
                    draft = draft.copy(todos = draft.todos + JournalTodo(UUID.randomUUID().toString(), "", categories.first().id))
                }) { Text("＋ 添加待办") }
            }
            JournalCard("搭子留言 · 只读", PaleOrange) { Text(entry.companionMessage) }
        }
    }
}

@Composable
private fun JournalCategories(
    repo: MoriRepository, categories: List<JournalCategory>, onSaved: (JournalCategory) -> Unit, onClose: () -> Unit
) {
    var id by remember { mutableStateOf<String?>(null) }
    var name by remember { mutableStateOf("") }
    var color by remember { mutableStateOf("#73B66A") }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!saving) onClose() },
        title = { Text("任务分类") },
        text = {
            Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState())) {
                categories.forEach { category ->
                    TextButton(enabled = !saving, onClick = {
                        id = category.id
                        name = category.name
                        color = category.color
                        error = null
                    }) {
                        Box(Modifier.size(12.dp).background(categoryColor(category), CircleShape))
                        Spacer(Modifier.width(8.dp))
                        Text(category.name)
                    }
                }
                TextButton(enabled = !saving, onClick = { id = null; name = ""; color = "#73B66A"; error = null }) {
                    Text("＋ 新增分类")
                }
                OutlinedTextField(name, { name = it.take(24) }, label = { Text("分类名称") }, singleLine = true, enabled = !saving)
                OutlinedTextField(color, { color = it.take(7) }, label = { Text("颜色（#RRGGBB）") }, singleLine = true,
                    enabled = !saving)
                Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    listOf("#73B66A", "#63A9D6", "#E8AD4C", "#C47BA2", "#8674CC").forEach { preset ->
                        Box(Modifier.size(26.dp).background(categoryColor(JournalCategory("", "", preset)), CircleShape)
                            .semantics { contentDescription = "选择颜色 $preset" }
                            .clickable(enabled = !saving) { color = preset })
                    }
                }
                error?.let { Text(it, color = WarmOrange) }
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
            }) { Text(if (saving) "保存中…" else if (id == null) "添加分类" else "保存分类") }
        },
        dismissButton = { TextButton(enabled = !saving, onClick = onClose) { Text("取消") } }
    )
}

private fun categoryColor(category: JournalCategory?): Color = category?.color?.removePrefix("#")
    ?.toLongOrNull(16)?.let { Color((it or 0xFF000000).toInt()) } ?: LineColor
