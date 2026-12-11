package com.mori.app.data

import java.util.Calendar
import java.util.TimeZone

/**
 * 统一时间基准：全部按 Asia/Shanghai 计算，避免设备时区把「昨日回顾」算错。
 * 第二轮修复：任务确认日期不再硬编码，改为运行时真实日期。
 */
object Clock {
    private val tz: TimeZone = TimeZone.getTimeZone("Asia/Shanghai")

    fun today(): String {
        val c = Calendar.getInstance(tz)
        return "%04d-%02d-%02d".format(
            c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH)
        )
    }

    fun nowTime(): String {
        val c = Calendar.getInstance(tz)
        return "%02d:%02d".format(c.get(Calendar.HOUR_OF_DAY), c.get(Calendar.MINUTE))
    }

    /** 指定日期的前一天（跨月/跨年由 Calendar 处理） */
    fun previousDay(anchor: String): String {
        val parts = anchor.split("-").mapNotNull { it.toIntOrNull() }
        if (parts.size != 3) return anchor
        val c = Calendar.getInstance(tz)
        c.clear()
        c.set(parts[0], parts[1] - 1, parts[2])
        c.add(Calendar.DAY_OF_MONTH, -1)
        return "%04d-%02d-%02d".format(c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH))
    }

    /** 指定日期的后一天（跨月/跨年由 Calendar 处理） */
    fun nextDay(anchor: String): String {
        val parts = anchor.split("-").mapNotNull { it.toIntOrNull() }
        if (parts.size != 3) return anchor
        val c = Calendar.getInstance(tz)
        c.clear()
        c.set(parts[0], parts[1] - 1, parts[2])
        c.add(Calendar.DAY_OF_MONTH, 1)
        return "%04d-%02d-%02d".format(c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH))
    }

    /** 周期的起止日期：日报=当天；月报=当月 1 日到月末真实天数；年报=当年 */
    fun periodRange(period: String, anchor: String): Pair<String, String> {
        val parts = anchor.split("-").mapNotNull { it.toIntOrNull() }
        val y = parts.getOrNull(0) ?: 2026
        val m = parts.getOrNull(1) ?: 12
        return when (period) {
            "daily" -> anchor to anchor
            "monthly" -> {
                val c = Calendar.getInstance(tz)
                c.clear()
                c.set(y, m - 1, 1)
                val last = c.getActualMaximum(Calendar.DAY_OF_MONTH)
                "%04d-%02d-01".format(y, m) to "%04d-%02d-%02d".format(y, m, last)
            }
            else -> "%04d-01-01".format(y) to "%04d-12-31".format(y)
        }
    }
}
