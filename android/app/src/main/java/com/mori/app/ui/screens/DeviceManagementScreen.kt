package com.mori.app.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.HealthCapability
import com.mori.app.data.HealthConnection
import com.mori.app.data.HealthObservation
import com.mori.app.data.HealthSyncRun
import com.mori.app.data.MoriRepository
import com.mori.app.data.ServiceResult
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.Ink
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MintText
import com.mori.app.ui.theme.MutedInk
import com.mori.app.ui.theme.PaleGreen
import kotlinx.coroutines.launch

@Composable
fun DeviceManagementScreen(
    repo: MoriRepository,
    onBack: () -> Unit
) {
    val isDemo = repo.usesDemoData
    val scope = rememberCoroutineScope()
    val connection = remember { mutableStateOf<HealthConnection?>(null) }
    val capabilities = remember { mutableStateOf<List<HealthCapability>>(emptyList()) }
    val observations = remember { mutableStateOf<List<HealthObservation>>(emptyList()) }
    val syncRuns = remember { mutableStateOf<List<HealthSyncRun>>(emptyList()) }
    val message = remember { mutableStateOf("") }
    val busy = remember { mutableStateOf(false) }

    fun refresh() {
        scope.launch {
            when (val r = repo.getHealthConnection()) {
                is ServiceResult.Ok -> connection.value = r.data
                is ServiceResult.Err -> message.value = "读取连接状态失败：${r.message}"
            }
            when (val r = repo.getHealthCapabilities()) {
                is ServiceResult.Ok -> capabilities.value = r.data
                else -> {}
            }
            when (val r = repo.getHealthObservations("physical")) {
                is ServiceResult.Ok -> observations.value = r.data
                else -> {}
            }
            when (val r = repo.getHealthSyncRuns()) {
                is ServiceResult.Ok -> syncRuns.value = r.data
                else -> {}
            }
        }
    }

    val context=androidx.compose.ui.platform.LocalContext.current
    suspend fun disconnect(unbind:Boolean) {
        val r=if(unbind) repo.unbindHealth() else repo.revokeHealth()
        val cleared=runCatching { androidx.health.connect.client.HealthConnectClient.getOrCreate(context).permissionController.revokeAllPermissions() }.isSuccess
        message.value=when(r){
            is ServiceResult.Err -> "业务服务撤销失败，请重试 · "+r.message
            is ServiceResult.Ok -> if(cleared)"已撤销服务和系统授权" else "业务服务已撤销，请在系统中检查授权"
        }
        observations.value=emptyList()
        refresh()
    }
    LaunchedEffect(Unit) { refresh() }

    Column(
        Modifier
            .fillMaxWidth()

            .padding(horizontal = 16.dp, vertical = 12.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("‹", fontSize = 24.sp, color = DeepGreen, modifier = Modifier.clickable { onBack() })
            Spacer(Modifier.width(8.dp))
            Text("穿戴设备管理", fontSize = 19.sp, fontWeight = FontWeight.Bold, color = Ink)
        }
        Spacer(Modifier.height(6.dp))

        // 模式横幅：演示/真实严格区分
        val bannerBg = if (isDemo) Color(0xFFF2E7CB) else PaleGreen
        val bannerText = if (isDemo)
            "演示模式 · 所有数据均为示例，不代表真实同步成功"
        else
            "真实服务模式 · 绑定与读数须经用户授权，未授权不读取"
        Box(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(bannerBg).padding(12.dp)
        ) { Text(bannerText, fontSize = 12.sp, color = Ink) }
        Spacer(Modifier.height(12.dp))

        val conn = connection.value
        SectionCard("绑定与授权") {
            val status = conn?.status ?: "unbound"
            Text("连接状态：${statusLabel(status)}", fontSize = 13.sp, color = Ink)
            Text("来源：${conn?.sourceName ?: "未绑定"}（${conn?.provider ?: "none"}）", fontSize = 12.sp, color = MutedInk)
            val scopeText = conn?.authorizedScopes?.let { if (it.isNotEmpty()) it.joinToString("、") else null } ?: "未细分"
            Text("已授权范围：$scopeText", fontSize = 12.sp, color = MutedInk)
            Text("最近同步：${conn?.lastSyncAt ?: "暂无记录"}（${conn?.lastSyncStatus ?: "—"}）", fontSize = 12.sp, color = MutedInk)
            Spacer(Modifier.height(8.dp))

            MiFitnessPanel(repo) { refresh() }
        }

        if(conn?.status=="connected") SectionCard("搭子数据访问权限") {
            val phys = conn?.physicalAccess ?: true
            val psych = conn?.psychologicalAccess ?: true
            ToggleRow("生理搭子可读", phys) { enabled ->
                scope.launch {
                    when (val r = repo.setHealthAccess(physicalAccess = enabled, psychologicalAccess = null)) {
                        is ServiceResult.Ok -> { connection.value = r.data; message.value = "生理搭子权限已更新" }
                        is ServiceResult.Err -> message.value = "更新失败：${r.message}"
                    }
                }
            }
            ToggleRow("心理搭子可读", psych) { enabled ->
                scope.launch {
                    when (val r = repo.setHealthAccess(physicalAccess = null, psychologicalAccess = enabled)) {
                        is ServiceResult.Ok -> { connection.value = r.data; message.value = "心理搭子权限已更新" }
                        is ServiceResult.Err -> message.value = "更新失败：${r.message}"
                    }
                }
            }
            Text("两位搭子的权限彼此独立；关闭任一位不影响另一位。", fontSize = 10.sp, color = MintText)
        }

        SectionCard("可读取的指标") {
            Text("步数、距离、活动热量、运动时长、睡眠、最近心率、静息心率、血氧。以小米实际写入及授权为准。", fontSize=12.sp,color=Ink)
            ActionChip("刷新记录") { refresh() }
        }
        SectionCard("已同步记录（可溯源）") {
            if (observations.value.isEmpty()) {
                Text("暂无已同步记录（未授权或无数据）", fontSize = 12.sp, color = MutedInk)
            } else {
                observations.value.forEach { o ->
                    val valueText = if (o.dataKind == "missing") "暂无记录" else "${o.value ?: "—"}${o.unit}"
                    Text("· ${o.day} · ${o.label}：$valueText · ${o.sourceName ?: o.source} · ${o.collectedAt ?: "本地时间"}",
                        fontSize = 11.sp, color = MutedInk)
                }
            }
        }

        SectionCard("同步历史") {
            if (syncRuns.value.isEmpty()) {
                Text("暂无同步记录", fontSize = 12.sp, color = MutedInk)
            } else {
                syncRuns.value.forEach { run ->
                    Text("· ${run.createdAt} · ${run.status} · 新增${run.accepted}/更新${run.updated}/未变${run.unchanged} · ${run.mode}",
                        fontSize = 11.sp, color = MutedInk)
                }
            }
        }

        SectionCard("删除已同步数据") {
            ActionChip("删除全部已同步数据") {
                scope.launch {
                    when (val r = repo.deleteHealthData(null, null)) {
                        is ServiceResult.Ok -> { message.value = "已删除 ${r.data} 条"; refresh() }
                        is ServiceResult.Err -> message.value = "删除失败：${r.message}"
                    }
                }
            }
            Text("删除仅作用于本账号已同步数据，其他账号不受影响。", fontSize = 10.sp, color = MintText)
        }

        SectionCard("撤销与解绑") {
            ActionChip("撤销授权（立即停止读取）") {
                scope.launch {
                    if(!isDemo) disconnect(false)
                }
            }
            Spacer(Modifier.height(6.dp))
            ActionChip("解除绑定") {
                scope.launch {
                    if(!isDemo) disconnect(true)
                }
            }
        }

        if (message.value.isNotBlank()) {
            Spacer(Modifier.height(10.dp))
            Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(PaleGreen).padding(12.dp)) {
                Text(message.value, fontSize = 12.sp, color = Ink)
            }
        }
        Spacer(Modifier.height(20.dp))
    }
}

@Composable
private fun SectionCard(title: String, content: @Composable () -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(14.dp))
            .padding(14.dp)
    ) {
        Text(title, fontSize = 14.sp, fontWeight = FontWeight.Bold, color = DeepGreen)
        Spacer(Modifier.height(8.dp))
        content()
    }
    Spacer(Modifier.height(12.dp))
}

@Composable
private fun ActionChip(label: String, onClick: () -> Unit) {
    Box(
        Modifier
            .clip(RoundedCornerShape(8.dp))
            .background(PaleGreen)
            .clickable { onClick() }
            .padding(horizontal = 12.dp, vertical = 8.dp)
    ) { Text(label, fontSize = 12.sp, color = DeepGreen) }
}

@Composable
private fun ToggleRow(label: String, checked: Boolean, onToggle: (Boolean) -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clickable { onToggle(!checked) }
            .padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        Text(label, fontSize = 13.sp, color = Ink)
        Box(
            Modifier
                .clip(RoundedCornerShape(12.dp))
                .background(if (checked) DeepGreen else LineColor)
                .padding(horizontal = 10.dp, vertical = 3.dp)
        ) {
            Text(if (checked) "已开启" else "已关闭", fontSize = 11.sp, color = if (checked) Color.White else MutedInk)
        }
    }
}

private fun statusLabel(status: String): String = when (status) {
    "connected" -> "已连接"
    "revoked" -> "已撤销"
    "unbound" -> "未绑定"
    else -> status
}
