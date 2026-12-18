package com.mori.app.data

import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

internal class DemoJournal(private val store: DemoPersistence?) {
    private val entries = linkedMapOf<String, JournalEntry>()
    private val categories = listOf(
        JournalCategory("study", "学习", "#73B66A"),
        JournalCategory("health", "健康", "#63A9D6"),
        JournalCategory("life", "生活", "#E8AD4C")
    ).associateByTo(linkedMapOf()) { it.id }

    init {
        runCatching {
            val data = JSONObject(store?.journalJson ?: "{}")
            data.optJSONArray("entries")?.objects()?.map { it.toJournalEntry() }?.forEach { entries[it.id] = it }
            data.optJSONArray("categories")?.objects()?.map { it.toJournalCategory() }?.forEach { categories[it.id] = it }
        }
    }

    private fun save() {
        store?.journalJson = JSONObject()
            .put("entries", JSONArray(entries.values.map { it.localJson() }))
            .put("categories", JSONArray(categories.values.map {
                JSONObject().put("id", it.id).put("name", it.name).put("color", it.color)
            })).toString()
    }

    fun month(month: String) = JournalMonth(entries.values.filter { it.day.startsWith(month) }, categories.values.toList())

    /** 已保存的全部手账条目，供「待办加入计划」按 id 取标题与归属。 */
    fun entries(): List<JournalEntry> = entries.values.toList()

    fun generate(role: String, anchorId: String, messages: List<Message>): ServiceResult<JournalEntry> {
        val anchorIndex = messages.indexOfFirst { it.id == anchorId && it.speaker == "user" && isDiaryFarewell(it.text) }
        if (anchorIndex < 0 || role !in listOf("physical", "psychological")) return error("找不到这次聊天")
        entries[anchorId]?.let { return ServiceResult.Ok(it) }
        val notes = messages.take(anchorIndex).asReversed().filter { it.speaker == "user" }
            .takeWhile { !isDiaryFarewell(it.text) }.take(40).asReversed()
        val entry = JournalEntry(
            anchorId, role, Clock.today(), notes.joinToString("\\n") { it.text }.take(2000),
            "", emptyList(), "谢谢你愿意告诉我这些。下次想聊的时候再来吧。", "mock"
        )
        entries[entry.id] = entry
        save()
        return ServiceResult.Ok(entry)
    }

    fun edit(entry: JournalEntry): ServiceResult<JournalEntry> {
        if(entry.id.startsWith("new-") && entry.summary.isBlank() && entry.feelings.isBlank() && entry.todos.isEmpty())
            return error("先写一点内容吧")
        val current = entries[entry.id] ?: if(entry.id.startsWith("new-"))
            entry.copy(id=entry.id.replaceFirst("new-","local-"),companionMessage="",modeUsed="manual")
        else return error("日记不存在")
        if (entry.todos.any { it.categoryId !in categories }) return error("请使用已有的任务分类")
        val updated = current.copy(summary = entry.summary, feelings = entry.feelings, todos = entry.todos)
        entries[updated.id] = updated
        save()
        return ServiceResult.Ok(updated)
    }

    fun category(id: String?, name: String, color: String): ServiceResult<JournalCategory> {
        if (name.isBlank() || !Regex("#[0-9A-Fa-f]{6}").matches(color)) return error("请填写分类名和有效颜色")
        if (id != null && id !in categories) return error("任务分类不存在")
        val category = JournalCategory(id ?: UUID.randomUUID().toString(), name.trim(), color.uppercase())
        categories[category.id] = category
        save()
        return ServiceResult.Ok(category)
    }

    private fun error(message: String) = ServiceResult.Err(ServiceResult.Err.Kind.HTTP, message)
}
