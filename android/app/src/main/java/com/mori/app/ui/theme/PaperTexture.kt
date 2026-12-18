package com.mori.app.ui.theme

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect

/**
 * 手账纸张纹理层。
 *
 * 用 Canvas 按 PaperStyle 真正绘制底纹，而不是靠 CSS/图片：
 * - KRAFT   细纤维 + 噪点牛皮纸质感
 * - GRID    浅色细方格线
 * - DOT     等距圆点阵
 * - DARK    柔和斜向暗纹
 * - DESSERT 小甜点圆点装饰
 *
 * 所有纹理颜色都从 paper/paperAlt/line/accent 派生，低对比、不干扰日期阅读。
 * 该层应作为卡片背景之上的装饰层绘制（放在 Box 内、内容之下），不拦截点击。
 */
@Composable
fun PaperTexture(
    style: PaperStyle,
    lineColor: Color,
    accentColor: Color,
    modifier: Modifier = Modifier
) {
    Canvas(modifier = modifier.fillMaxSize()) {
        val w = size.width
        val h = size.height
        val faint = lineColor.copy(alpha = 0.34f)
        val softer = lineColor.copy(alpha = 0.20f)
        val sweet = accentColor.copy(alpha = 0.14f)

        when (style) {
            PaperStyle.KRAFT -> {
                // 牛皮纸：横向细纤维短线 + 稀疏噪点，颜色极淡。
                val stepY = 18f
                var y = stepY
                while (y < h) {
                    drawLine(
                        color = softer,
                        start = Offset(0f, y),
                        end = Offset(w, y),
                        strokeWidth = 1f,
                        pathEffect = PathEffect.dashPathEffect(floatArrayOf(6f, 12f))
                    )
                    y += stepY
                }
                val stepX = 14f
                var x = stepX
                while (x < w) {
                    var fy = 9f
                    while (fy < h) {
                        drawCircle(color = faint, radius = 0.7f, center = Offset(x, fy))
                        fy += 26f
                    }
                    x += stepX
                }
            }
            PaperStyle.GRID -> {
                // 细格纸：等距细方格。
                val step = 22f
                var x = step
                while (x < w) {
                    drawLine(faint, Offset(x, 0f), Offset(x, h), strokeWidth = 0.8f)
                    x += step
                }
                var y = step
                while (y < h) {
                    drawLine(faint, Offset(0f, y), Offset(w, y), strokeWidth = 0.8f)
                    y += step
                }
            }
            PaperStyle.DOT -> {
                // 圆点纸：等距圆点阵。
                val step = 20f
                var x = step / 2
                while (x < w) {
                    var y = step / 2
                    while (y < h) {
                        drawCircle(color = faint, radius = 1.4f, center = Offset(x, y))
                        y += step
                    }
                    x += step
                }
            }
            PaperStyle.DARK -> {
                // 暖纹/暗纹：柔和斜向条纹。
                val gap = 24f
                var offset = -h
                while (offset < w) {
                    drawLine(
                        color = softer,
                        start = Offset(offset, 0f),
                        end = Offset(offset + h, h),
                        strokeWidth = 6f
                    )
                    offset += gap
                }
            }
            PaperStyle.DESSERT -> {
                // 甜点纸：小圆点 + 间隔的小方块（像糖粒/奶油点）。
                val step = 26f
                var x = step / 2
                var row = 0
                while (x < w) {
                    var y = step / 2
                    var col = 0
                    while (y < h) {
                        if ((row + col) % 2 == 0) {
                            drawCircle(color = sweet, radius = 2.2f, center = Offset(x, y))
                        } else {
                            drawRoundRect(
                                color = faint,
                                topLeft = Offset(x - 1.6f, y - 1.6f),
                                size = androidx.compose.ui.geometry.Size(3.2f, 3.2f)
                            )
                        }
                        col++
                        y += step
                    }
                    row++
                    x += step
                }
            }
        }
    }
}
