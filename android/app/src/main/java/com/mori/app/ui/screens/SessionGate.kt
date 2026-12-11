package com.mori.app.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.ui.theme.Cream
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.Ink
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MutedInk
import com.mori.app.ui.theme.PaleGreen
import com.mori.app.ui.theme.WarmOrange

/**
 * 会话建立中的可取消状态。真实模式下没有拿到账号之前，绝不进入主界面，
 * 避免用 demo 用户身份展示页面。
 */
@Composable
fun SessionLoadingScreen(message: String, detail: String?, onCancel: () -> Unit) {
    Column(
        Modifier.fillMaxSize().background(Cream).padding(28.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        CircularProgressIndicator(color = DeepGreen, modifier = Modifier.size(34.dp), strokeWidth = 3.dp)
        Spacer(Modifier.height(18.dp))
        Text(message, fontSize = 15.sp, fontWeight = FontWeight.Medium, color = Ink)
        detail?.let {
            Spacer(Modifier.height(8.dp))
            Text(it, fontSize = 12.sp, color = MutedInk)
        }
        Spacer(Modifier.height(22.dp))
        Box(
            Modifier.clip(RoundedCornerShape(12.dp)).background(CreamCard)
                .border(1.dp, LineColor, RoundedCornerShape(12.dp))
                .clickable { onCancel() }.padding(horizontal = 22.dp, vertical = 10.dp)
        ) { Text("取消", fontSize = 13.sp, color = MutedInk) }
    }
}

/**
 * 会话失败（断网 / 认证失效 / 服务 5xx）的可操作状态。
 * authFailure=true 时额外提供「重新完成设置」，因为 token 已失效，重试同一个请求也不会成功。
 */
@Composable
fun SessionErrorScreen(
    title: String,
    message: String,
    authFailure: Boolean,
    onRetry: () -> Unit,
    onReauth: () -> Unit,
    onUseDemo: () -> Unit
) {
    Column(
        Modifier.fillMaxSize().background(Cream).padding(28.dp),
        verticalArrangement = Arrangement.Center
    ) {
        Box(
            Modifier.size(44.dp).clip(CircleShape).background(WarmOrange.copy(alpha = 0.18f)),
            contentAlignment = Alignment.Center
        ) { Text(if (authFailure) "!" else "↯", fontSize = 20.sp, color = WarmOrange) }

        Spacer(Modifier.height(16.dp))
        Text(title, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = Ink)
        Spacer(Modifier.height(8.dp))
        Text(message, fontSize = 13.sp, color = MutedInk)

        Spacer(Modifier.height(20.dp))
        Box(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(DeepGreen)
                .clickable { onRetry() }.padding(vertical = 13.dp),
            contentAlignment = Alignment.Center
        ) { Text("重试（当前数据源）", fontSize = 13.sp, color = Color.White) }

        if (authFailure) {
            Spacer(Modifier.height(10.dp))
            Box(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(PaleGreen)
                    .clickable { onReauth() }.padding(vertical = 13.dp),
                contentAlignment = Alignment.Center
            ) { Text("会话已失效，重新完成设置", fontSize = 13.sp, color = DeepGreen) }
        }

        Spacer(Modifier.height(10.dp))
        Box(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(CreamCard)
                .border(1.dp, LineColor, RoundedCornerShape(12.dp))
                .clickable { onUseDemo() }.padding(vertical = 13.dp),
            contentAlignment = Alignment.Center
        ) { Text("改用免后端 Demo", fontSize = 13.sp, color = MutedInk) }

        Spacer(Modifier.height(14.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center) {
            Text("重试只会使用当前数据源的结果，不会拿演示数据顶替。", fontSize = 11.sp, color = MutedInk)
        }
    }
}
