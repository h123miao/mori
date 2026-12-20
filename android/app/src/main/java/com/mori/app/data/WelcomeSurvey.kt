package com.mori.app.data

/** One indexed row per visible step. Text fields and permission prompts have no chips. */
internal data class WelcomeQuestion(
    val number: Int,
    val title: String,
    val limit: Int = 1,
    val choices: List<String> = emptyList()
) {
    init { require(choices.size < Long.SIZE_BITS) }

    fun labels(bits: Long) = choices.filterIndexed { i, _ -> bits and (1L shl i) != 0L }

    fun toggle(bits: Long, index: Int): Long {
        val choice = choices[index]
        val bit = 1L shl index
        if (bits and bit != 0L) return bits xor bit
        if (limit == 1 || choice == "没什么特别的") return bit
        val none = choices.indexOf("没什么特别的")
        val prior = if (none < 0) bits else bits and (1L shl none).inv()
        return if (java.lang.Long.bitCount(prior) < limit) prior or bit else prior
    }
}

internal val welcomeSurvey = listOf(
    WelcomeQuestion(1, "嘿！你叫什么名字？"),
    WelcomeQuestion(2, "你的生日是什么时候？"),
    WelcomeQuestion(3, "你的性别是？", 1, listOf(
        "男", "女"
    )),
    WelcomeQuestion(4, "让 MORI 知道你附近有什么"),
    WelcomeQuestion(5, "我喜欢什么", 40, listOf(
        "留意路边每一朵可爱的小花", "甜甜的睡前短信", "制作贴心的礼物", "随性淡然",
        "非常在意 / 热情", "害羞但内心世界丰富", "有点太敏感", "保持饥饿，保持愚蠢",
        "相信我的直觉", "太有竞争心", "感觉很幸运", "A 型人格",
        "总有一天会成为名人", "独自享用早晨咖啡", "熬夜", "长时间散步",
        "长时间洗澡", "不擅长回消息", "刷太多抖音", "无休止刷手机",
        "出门准备太久", "顾家的人", "和我的狗说话", "纠结穿搭",
        "电影迷", "写日记", "旅行", "钻研音乐",
        "制作歌单", "艺术与绘画", "动手做东西", "记录一切",
        "学习语言", "写作", "摄影", "玩游戏",
        "大量阅读", "做饭", "运动", "灵性追求"
    )),
    WelcomeQuestion(6, "现在最占据你心思的是什么？", 3, listOf(
        "一个人", "一个决定", "我的未来", "我的事业",
        "我的健康", "我犯过的一个错误", "我想念的人", "伤害过我的人",
        "把生活理顺", "我是否走在正确的路上", "某种我说不清的东西", "没什么特别的"
    )),
    WelcomeQuestion(7, "你现在正在经历什么困难吗？", 1, listOf(
        "是的，有件大事", "有些事情压在心头", "没什么大事", "我宁愿不说"
    )),
    WelcomeQuestion(8, "你最近的精力怎么样？", 1, listOf(
        "快耗尽了", "时高时低", "还算稳定", "我感觉很好"
    )),
    WelcomeQuestion(9, "你对爱情和感情连接的感觉如何？", 1, listOf(
        "正幸福地恋爱", "在寻找真爱", "希望爱情自己找上门", "爱着一个不知道的人",
        "很复杂", "正在从某件事中疗愈", "已经不确定了", "现在不是优先考虑的事",
        "我宁愿不说"
    )),
    WelcomeQuestion(10, "金钱压力对你的影响有多大？", 1, listOf(
        "一直都是", "比我希望的更多", "有时候", "我过得还行"
    )),
    WelcomeQuestion(11, "有心事时，你会找谁倾诉？", 1, listOf(
        "很多人", "几个亲近的人", "我的伴侣", "我的家人",
        "我和 AI 聊", "真的没有人", "我不主动联系别人"
    )),
    WelcomeQuestion(12, "你有多容易敞开心扉接纳别人？", 1, listOf(
        "不太容易", "需要时间", "和对的人可以", "相当容易",
        "可能太容易了"
    )),
    WelcomeQuestion(13, "你有一面是别人看不到的吗？", 1, listOf(
        "有，我希望他们能看到", "有，我就喜欢这样", "有，但我已经不再试图展示了", "也许吧，我还在摸索",
        "不太有"
    )),
    WelcomeQuestion(14, "你希望有人能理解你身上的什么？", 3, listOf(
        "我要应对多少事情", "我不仅仅是表面那样", "我实际上有多坚强", "我有正在追逐的梦想",
        "我比表现出来的更在乎", "我并不好", "没什么特别的"
    )),
    WelcomeQuestion(15, "你害怕自己做不好什么？", 3, listOf(
        "说出我真正的想法", "少工作，多生活", "经营好我的友谊", "专注于重要的时刻",
        "找到真爱", "快乐", "过我自己想要的生活", "活得有实感",
        "创造美好的东西", "做一个好人"
    )),
    WelcomeQuestion(16, "你最为自己感到骄傲的是什么？", 3, listOf(
        "我从不放弃", "我的思维方式", "我创造的东西", "我对待他人的方式",
        "我的独立性", "我有多少爱可以给予", "无论发生什么我都坚持下去", "我忠于自己",
        "我还在摸索中"
    ))
)

// Only explicitly selected answers enter chapter one. Profile and permission fields stay separate.
internal class WelcomeResponses(private val selected: LongArray) {
    private fun values(number: Int) = welcomeSurvey[number - 1].labels(selected[number - 1])
        .filterNot { it == "我宁愿不说" }

    fun answers(birthday: String) = OnboardingAnswers(
        interests = values(5),
        concerns = values(6).filterNot { it == "没什么特别的" },
        financialPressure = values(10).firstOrNull(),
        localBirthday = birthday,
        localGender = values(3).firstOrNull().orEmpty()
    )

    fun chapter(): String = (5..16).mapNotNull { number ->
        values(number).takeIf { it.isNotEmpty() }?.let {
            welcomeSurvey[number - 1].title + "\n" + it.joinToString("、")
        }
    }.joinToString("\n\n")
}
