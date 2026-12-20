package com.mori.app

import com.mori.app.data.*
import org.junit.Assert.*
import org.junit.Test

class WelcomeSurveyTest {
    @Test fun stepsAndResidents() {
        assertEquals((1..16).toList(), welcomeSurvey.map { it.number })
        assertEquals(listOf(0,0,2,0,40,12,4,4,9,4,7,5,5,7,10,9), welcomeSurvey.map { it.choices.size })
        assertEquals("你的性别是？", welcomeSurvey[2].title)
        assertEquals(listOf("男", "女"), welcomeSurvey[2].choices)
        assertTrue(welcomeSurvey[3].title.contains("MORI"))
        assertTrue(welcomeSurvey[4].choices.contains("刷太多抖音"))
        assertFalse(Regex("replika|youtube", RegexOption.IGNORE_CASE).containsMatchIn(welcomeSurvey.toString()))
        assertEquals((1..16).map { it.toString().padStart(2, '0') }.toSet(), islandIds.toSet())
        assertEquals(16, islandIds.size)
    }

    @Test fun allFortyInterestsAndSingleChoice() {
        val q = welcomeSurvey[4]
        val all = q.choices.indices.fold(0L, q::toggle)
        assertEquals(q.choices, q.labels(all))
        assertEquals(q.choices.dropLast(1), q.labels(q.toggle(all, 39)))
        val gender = welcomeSurvey[2]
        assertEquals(2L, gender.toggle(1L, 1))
        assertEquals(0L, gender.toggle(2L, 1))
    }

    @Test fun limitsAndExclusiveNone() {
        for (number in listOf(6,14,15,16)) {
            val q = welcomeSurvey[number - 1]
            assertEquals(7L, (0..3).fold(0L, q::toggle))
            assertEquals(14L, q.toggle(q.toggle(7L, 0), 3))
            val none = q.choices.indexOf("没什么特别的")
            if (none >= 0) {
                val cleared = q.toggle(7L, none)
                assertEquals(listOf("没什么特别的"), q.labels(cleared))
                assertEquals(1L, q.toggle(cleared, 0))
            }
        }
    }

    @Test fun profileAndDeclinedAnswersStayOutOfDiary() {
        val bits = LongArray(16)
        bits[2] = 2
        bits[6] = 8
        bits[8] = 1L shl 8
        assertEquals("", WelcomeResponses(bits).chapter())
        bits[4] = 1L shl 18
        bits[9] = 4
        bits[15] = 1
        val result = WelcomeResponses(bits)
        val answers = result.answers("2000-01-01")
        assertEquals("女", answers.localGender)
        assertEquals("2000-01-01", answers.localBirthday)
        assertEquals("有时候", answers.financialPressure)
        assertEquals(listOf("刷太多抖音"), answers.interests)
        assertEquals("我喜欢什么\n刷太多抖音\n\n金钱压力对你的影响有多大？\n有时候\n\n你最为自己感到骄傲的是什么？\n我从不放弃", result.chapter())
    }
}
