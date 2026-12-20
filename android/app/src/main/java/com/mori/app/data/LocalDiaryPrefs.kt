package com.mori.app.data

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/**
 * 日记页的本地偏好存储（SharedPreferences，Android 平台自带，零新增依赖）。
 *
 * 只保存「UI 侧」状态，不触碰服务端数据契约：
 * - 当前选中的日记本 id
 * - 用户新建的日记本（用 themeId 引用预设配色，避免序列化 Color）
 * - 纪念日标记（yyyy-MM-dd）
 * - entryId -> notebookId 归属映射（未绑定真实 notebookId 前的本地方案）
 * - 贴纸循环序号、一次性连续打卡贴纸领取记录
 */
class LocalDiaryPrefs(context: Context, accountKey: String) {
    private val sp = context.applicationContext
        .getSharedPreferences(PREFS_NAME + "_" + android.net.Uri.encode(accountKey), Context.MODE_PRIVATE)

    fun weather(book: String, day: String): Set<String> =
        sp.getStringSet("weather/$book/$day", emptySet()).orEmpty().toSet()

    fun setWeather(book: String, day: String, labels: Set<String>) {
        val key = "weather/$book/$day"
        if (labels.isEmpty()) sp.edit().remove(key).apply()
        else sp.edit().putStringSet(key, labels.toSet()).apply()
    }

    var selectedNotebookId: String?
        get() = sp.getString(KEY_SELECTED_BOOK, null)
        set(value) {
            if (value == null) sp.edit().remove(KEY_SELECTED_BOOK).apply()
            else sp.edit().putString(KEY_SELECTED_BOOK, value).apply()
        }

    /** 自定义本只存主题引用，配色由 DiaryNotebooks.resolve() 还原。 */
    fun customNotebooks(): List<CustomNotebookSpec> {
        val raw = sp.getString(KEY_CUSTOM_BOOKS, null) ?: return emptyList()
        return runCatching {
            val arr = JSONArray(raw)
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                CustomNotebookSpec(
                    id = o.getString("id"),
                    name = o.getString("name"),
                    emoji = o.getString("emoji"),
                    themeId = o.getString("themeId")
                )
            }
        }.getOrDefault(emptyList())
    }

    fun saveCustomNotebooks(list: List<CustomNotebookSpec>) {
        val arr = JSONArray()
        list.forEach { book ->
            arr.put(JSONObject()
                .put("id", book.id)
                .put("name", book.name)
                .put("emoji", book.emoji)
                .put("themeId", book.themeId))
        }
        sp.edit().putString(KEY_CUSTOM_BOOKS, arr.toString()).apply()
    }

    var anniversaries: Set<String>
        get() = sp.getStringSet(KEY_ANNIVERSARIES, emptySet())?.toSet() ?: emptySet()
        set(value) = sp.edit().putStringSet(KEY_ANNIVERSARIES, value).apply()

    fun isAnniversary(day: String): Boolean = day in anniversaries

    fun toggleAnniversary(day: String): Boolean {
        val next = anniversaries.toMutableSet()
        val nowMarked = if (day in next) { next.remove(day); false } else { next.add(day); true }
        anniversaries = next
        return nowMarked
    }

    var entryNotebookMap: Map<String, String>
        get() {
            val raw = sp.getString(KEY_ENTRY_BOOK_MAP, null) ?: return emptyMap()
            return runCatching {
                val o = JSONObject(raw)
                o.keys().asSequence().associate { key -> key to o.getString(key) }
            }.getOrDefault(emptyMap())
        }
        set(value) {
            val o = JSONObject()
            value.forEach { (k, v) -> o.put(k, v) }
            sp.edit().putString(KEY_ENTRY_BOOK_MAP, o.toString()).apply()
        }

    /** 把某条日记归入当前本（用于本地篇数独立统计）。 */
    fun assignEntry(entryId: String, notebookId: String) {
        entryNotebookMap = entryNotebookMap + (entryId to notebookId)
    }

    /** 取消归属，回到默认本。 */
    fun unassignEntry(entryId: String) {
        entryNotebookMap = entryNotebookMap - entryId
    }

    var stickerIndexes: Map<String, Int>
        get() {
            val raw = sp.getString(KEY_STICKER_INDEX, null) ?: return emptyMap()
            return runCatching {
                val o = JSONObject(raw)
                o.keys().asSequence().associate { key -> key to o.optInt(key, 0) }
            }.getOrDefault(emptyMap())
        }
        set(value) {
            val o = JSONObject()
            value.forEach { (k, v) -> o.put(k, v) }
            sp.edit().putString(KEY_STICKER_INDEX, o.toString()).apply()
        }

    /** 点击贴纸循环到下一个，返回新的序号（按 stickers.size 取模）。 */
    fun rotateSticker(entryId: String, size: Int): Int {
        if (size <= 0) return 0
        val next = ((stickerIndexes[entryId] ?: 0) + 1) % size
        stickerIndexes = stickerIndexes + (entryId to next)
        return next
    }

    var claimedStreakBadges: Set<String>
        get() = sp.getStringSet(KEY_STREAK_BADGES, emptySet())?.toSet() ?: emptySet()
        set(value) = sp.edit().putStringSet(KEY_STREAK_BADGES, value).apply()

    fun claimStreakBadge(key: String): Boolean {
        if (key in claimedStreakBadges) return false
        claimedStreakBadges = claimedStreakBadges + key
        return true
    }

    companion object {
        private const val PREFS_NAME = "mori_diary_prefs"
        private const val KEY_SELECTED_BOOK = "selected_notebook_id"
        private const val KEY_CUSTOM_BOOKS = "custom_notebooks"
        private const val KEY_ANNIVERSARIES = "anniversaries"
        private const val KEY_ENTRY_BOOK_MAP = "entry_notebook_map"
        private const val KEY_STICKER_INDEX = "sticker_indexes"
        private const val KEY_STREAK_BADGES = "claimed_streak_badges"
    }
}

data class CustomNotebookSpec(
    val id: String,
    val name: String,
    val emoji: String,
    val themeId: String
)
