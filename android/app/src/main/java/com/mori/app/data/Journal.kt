package com.mori.app.data

import org.json.JSONArray
import org.json.JSONObject

data class JournalCategory(val id: String, val name: String, val color: String)

data class JournalTodo(val id: String, val title: String, val categoryId: String, val done: Boolean = false)

data class JournalEntry(
    val id: String,
    val role: String,
    val day: String,
    val summary: String,
    val feelings: String,
    val todos: List<JournalTodo>,
    val companionMessage: String,
    val modeUsed: String
)

// Old theme IDs describe paper styles, not ownership. Unassigned chat pages follow their own role.
internal fun JournalEntry.notebookId(assigned: Map<String, String>, custom: List<CustomNotebookSpec>): String {
    val book = assigned[id]
    return when {
        book == "physical" || book == "psychological" -> book
        book != null && custom.any { it.id == book } -> book
        else -> role
    }
}

data class JournalMonth(val entries: List<JournalEntry>, val categories: List<JournalCategory>)

/** 手账待办转计划的返回结果：task 为生成的短期任务，created 标识是否为本次新建。 */
data class TodoPlan(val task: Task, val created: Boolean)

/** 待办加入计划的状态查询：joined=true 时按钮显示「已加入」。 */
data class TodoPlanStatus(val entryId: String, val todoId: String, val joined: Boolean, val task: Task? = null)

internal fun JSONObject.toJournalCategory() = JournalCategory(
    getString("id"), getString("name"), getString("color")
)

internal fun JSONObject.toJournalEntry() = JournalEntry(
    getString("id"), getString("role"), getString("day"), getString("summary"), getString("feelings"),
    getJSONArray("todos").objects().map {
        JournalTodo(it.getString("id"), it.getString("title"), it.getString("category_id"), it.getBoolean("done"))
    },
    getString("companion_message"), getString("mode_used")
)

internal fun JSONArray.objects() = (0 until length()).map(::getJSONObject)

internal fun JournalEntry.editJson(): JSONObject = JSONObject()
    .put("summary", summary).put("feelings", feelings)
    .put("todos", JSONArray(todos.map {
        JSONObject().put("id", it.id).put("title", it.title)
            .put("category_id", it.categoryId).put("done", it.done)
    }))

internal fun JournalEntry.localJson() = editJson()
    .put("id", id).put("role", role).put("day", day)
    .put("companion_message", companionMessage).put("mode_used", modeUsed)

private val farewell = Regex(
    "^(今天|那个|嗯|好|好了|那|我|有点|真的|太|现在|暂时)*(拜拜|拜啦|再见|晚安|我累了|不想聊天|不想聊了|先不聊了|下次再聊|今天先聊到这|我先去休息|我先走了|bye|goodbye|goodnight)(呀|啦|了|哈|吧|哦|喽|呢|～|~|先休息.*)?$"
)

internal fun isDiaryFarewell(text: String) = text.split(Regex("[，。！？、；,.!?;\\n]+"))
    .any { farewell.matches(it.filterNot(Char::isWhitespace).lowercase()) }
