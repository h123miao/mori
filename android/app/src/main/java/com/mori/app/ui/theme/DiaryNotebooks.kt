package com.mori.app.ui.theme

import androidx.compose.ui.graphics.Color

/**
 * 手账日记本主题。
 *
 * 这是**纯 UI 主题层**：切换日记本只改变页面视觉（纸张底纹、选中色、贴纸、卡片配色），
 * 不读写服务端数据契约，也不改变 JournalEntry / JournalMonth 的结构。
 * 「本月记录篇数」由调用方根据当月 entries 传入，主题本身不持有用户数据。
 */
enum class PaperStyle { KRAFT, GRID, DOT, DARK, DESSERT }

data class DiaryNotebook(
    val id: String,
    val name: String,
    val emoji: String,
    val subtitle: String,
    val paperStyle: PaperStyle,
    /** 页面背景（柔和奶油/浅燕麦，不用纯白） */
    val bg: Color,
    /** 日历与卡片纸张底色 */
    val paper: Color,
    /** 次级纸张色：周末格、卡片交替色 */
    val paperAlt: Color,
    /** 主点缀色：标题、图标、胶囊选中 */
    val accent: Color,
    /** 柔和点缀：胶囊未选中底、标签底 */
    val accentSoft: Color,
    /** 选中日期实心色 */
    val selected: Color,
    /** 选中日期文字色 */
    val onSelected: Color,
    /** 正文 */
    val ink: Color,
    /** 次要文字 */
    val muted: Color,
    /** 分隔线 / 边框 */
    val line: Color,
    /** 有日记 */
    val dotDiary: Color,
    /** 待办 */
    val dotTodo: Color,
    /** 纪念日 */
    val dotAnniv: Color,
    /** 小贴纸（胶带、角落装饰），按顺序循环使用 */
    val stickers: List<String>,
    /** 封面缩略图渐变（书脊/小封面） */
    val cover: List<Color>
)

/**
 * 五本预设手账。全部为温柔低对比配色，避免冷硬高对比。
 */
val DiaryNotebooks: List<DiaryNotebook> = listOf(
    DiaryNotebook(
        id = "forest", name = "森语日记", emoji = "🌿", subtitle = "墨绿 · 牛皮纸",
        paperStyle = PaperStyle.KRAFT,
        bg = Color(0xFFF4EFE3), paper = Color(0xFFFBF6E9), paperAlt = Color(0xFFF1E8D2),
        accent = Color(0xFF4E6E55), accentSoft = Color(0xFFDDE7D9),
        selected = Color(0xFF4E6E55), onSelected = Color(0xFFFFFDF6),
        ink = Color(0xFF343A30), muted = Color(0xFF8B8879), line = Color(0xFFDED5BF),
        dotDiary = Color(0xFF6E9B72), dotTodo = Color(0xFFD4A15E), dotAnniv = Color(0xFF7E9DBB),
        stickers = listOf("🌿", "🍃", "🌱"),
        cover = listOf(Color(0xFF6E8C6A), Color(0xFF415C45))
    ),
    DiaryNotebook(
        id = "sakura", name = "樱色手账", emoji = "🌸", subtitle = "浅粉 · 细格纸",
        paperStyle = PaperStyle.GRID,
        bg = Color(0xFFFCEFF1), paper = Color(0xFFFFF7F8), paperAlt = Color(0xFFF8E4E9),
        accent = Color(0xFFC1758A), accentSoft = Color(0xFFF6DDE5),
        selected = Color(0xFFC1758A), onSelected = Color(0xFFFFFDFD),
        ink = Color(0xFF4C3A40), muted = Color(0xFFA98D95), line = Color(0xFFF0D9DF),
        dotDiary = Color(0xFFCF8298), dotTodo = Color(0xFFE0AE6B), dotAnniv = Color(0xFF8FB0C6),
        stickers = listOf("🌸", "🎀", "🌷"),
        cover = listOf(Color(0xFFF3BFCB), Color(0xFFD68DA1))
    ),
    DiaryNotebook(
        id = "cloud", name = "云朵随笔", emoji = "☁️", subtitle = "奶蓝 · 圆点纸",
        paperStyle = PaperStyle.DOT,
        bg = Color(0xFFEDF4F9), paper = Color(0xFFF8FCFF), paperAlt = Color(0xFFE4EFF7),
        accent = Color(0xFF6E93AE), accentSoft = Color(0xFFDDEBF4),
        selected = Color(0xFF6E93AE), onSelected = Color(0xFFFFFDFD),
        ink = Color(0xFF354651), muted = Color(0xFF8A9BA8), line = Color(0xFFD6E5EF),
        dotDiary = Color(0xFF7FA9C4), dotTodo = Color(0xFFE0B173), dotAnniv = Color(0xFF7E93C6),
        stickers = listOf("☁️", "🕊️", "⭐"),
        cover = listOf(Color(0xFFBBD8EA), Color(0xFF7FA7C4))
    ),
    DiaryNotebook(
        id = "night", name = "夜灯心事", emoji = "🌙", subtitle = "暖褐 · 暗纹",
        paperStyle = PaperStyle.DARK,
        bg = Color(0xFFEFE7DA), paper = Color(0xFFF7F0E4), paperAlt = Color(0xFFE8DCC9),
        accent = Color(0xFF7B6247), accentSoft = Color(0xFFE6D8C3),
        selected = Color(0xFF7B6247), onSelected = Color(0xFFFFF9EE),
        ink = Color(0xFF40372E), muted = Color(0xFF9B8C79), line = Color(0xFFDCCDB6),
        dotDiary = Color(0xFFA5845E), dotTodo = Color(0xFFD0A165), dotAnniv = Color(0xFF8A8FB0),
        stickers = listOf("🌙", "✨", "🕯️"),
        cover = listOf(Color(0xFFA98A66), Color(0xFF6B533B))
    ),
    DiaryNotebook(
        id = "strawberry", name = "草莓奶油", emoji = "🍓", subtitle = "红白 · 甜点贴纸",
        paperStyle = PaperStyle.DESSERT,
        bg = Color(0xFFFDEFF0), paper = Color(0xFFFFF9F8), paperAlt = Color(0xFFFBE3E4),
        accent = Color(0xFFC76260), accentSoft = Color(0xFFF8DFE0),
        selected = Color(0xFFC76260), onSelected = Color(0xFFFFFDFD),
        ink = Color(0xFF4D3638), muted = Color(0xFFAD8E91), line = Color(0xFFF1DADC),
        dotDiary = Color(0xFFD4706E), dotTodo = Color(0xFFE5AB6A), dotAnniv = Color(0xFF8BB0BE),
        stickers = listOf("🍓", "🍰", "🎀"),
        cover = listOf(Color(0xFFF4B8B8), Color(0xFFD87879))
    )
)

/** 根据手账风格返回一句温柔的月份文案前缀（示例，实际篇数由调用方拼装）。 */
fun PaperStyle.moodHint(): String = when (this) {
    PaperStyle.KRAFT -> "慢慢写，日子会发光"
    PaperStyle.GRID -> "把心事一格格收好"
    PaperStyle.DOT -> "像云一样轻轻记下"
    PaperStyle.DARK -> "夜灯下，悄悄说给你听"
    PaperStyle.DESSERT -> "今天也要甜甜地记录"
}

/**
 * 用 themeId 从预设主题还原一本自定义日记本的完整配色。
 * 自定义本只持久化 id / name / emoji / themeId，配色不落库，避免序列化 Color。
 */
fun resolveDiaryNotebook(
    id: String,
    name: String,
    emoji: String,
    themeId: String
): DiaryNotebook {
    val base = DiaryNotebooks.firstOrNull { it.id == themeId } ?: DiaryNotebooks.first()
    return base.copy(
        id = id,
        name = name,
        emoji = emoji,
        subtitle = "我的手账 · ${base.subtitle}"
    )
}
