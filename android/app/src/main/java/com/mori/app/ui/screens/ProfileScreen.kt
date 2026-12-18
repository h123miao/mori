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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedButton
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.platform.LocalContext
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.PermissionController
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.SleepSessionRecord
import androidx.health.connect.client.records.HeartRateRecord
import androidx.health.connect.client.records.OxygenSaturationRecord
import androidx.health.connect.client.request.AggregateRequest
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.mori.app.data.AnimalOption
import com.mori.app.data.CustomAnimal
import com.mori.app.data.ApiRepository
import com.mori.app.data.Clock
import com.mori.app.data.DataSource
import com.mori.app.data.MemoryItem
import com.mori.app.data.MoriRepository
import com.mori.app.data.ServiceResult
import com.mori.app.data.WearableState
import com.mori.app.ui.components.DemoBadge
import com.mori.app.ui.components.SectionTitle
import com.mori.app.ui.theme.Cream
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.Ink
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MintText
import com.mori.app.ui.theme.MutedInk
import com.mori.app.ui.theme.PaleGreen
import com.mori.app.ui.theme.PaleOrange
import com.mori.app.ui.theme.WarmOrange
import kotlinx.coroutines.launch

@Composable
fun ProfileScreen(
    accountName: String,
    accountId: String,
    repo: MoriRepository,
    dataSource: DataSource,
    onOpenReport: (String, String) -> Unit,
    onOpenSourceSwitch: () -> Unit,
    onSignOut: () -> Unit,
    onResetDemo: () -> Unit
) {
    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(20.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("我的", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Ink)
        Spacer(Modifier.height(18.dp))

        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(16.dp)).padding(18.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(52.dp).clip(CircleShape).background(PaleGreen), contentAlignment = Alignment.Center) {
                    Text("M", fontSize = 24.sp, color = DeepGreen)
                }
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text(accountName, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = Ink)
                    Text("account_id: $accountId", fontSize = 11.sp, color = MutedInk)
                }
            }
            Spacer(Modifier.height(10.dp))
            Box(Modifier.clip(RoundedCornerShape(10.dp))
                .background(if (dataSource == DataSource.API) PaleOrange else PaleGreen)
                .clickable { onOpenSourceSwitch() }
                .padding(horizontal = 12.dp, vertical = 8.dp)) {
                Text("数据源：${if (dataSource == DataSource.API) "真实服务" else "免后端 Demo"} · 点击切换",
                    fontSize = 12.sp, color = if (dataSource == DataSource.API) WarmOrange else DeepGreen)
            }
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Box(Modifier.clip(RoundedCornerShape(9.dp)).background(CreamCard)
                    .border(1.dp, LineColor, RoundedCornerShape(9.dp))
                    .clickable {
                        if (dataSource == DataSource.API) onSignOut() else onResetDemo()
                    }.padding(horizontal = 12.dp, vertical = 7.dp)) {
                    Text(
                        if (dataSource == DataSource.API) "退出认证（仅清真实会话）" else "重置演示进度",
                        fontSize = 11.sp, color = MutedInk
                    )
                }
            }
        }
        Spacer(Modifier.height(24.dp))

        AnimalCompanionSection(repo)
        Spacer(Modifier.height(18.dp))

        DeepSeekConnection(repo, onOpenSourceSwitch)
        Spacer(Modifier.height(18.dp))
        ServiceStatusCard(repo, dataSource)
        Spacer(Modifier.height(18.dp))

        val today=com.mori.app.data.Clock.today()
        SectionTitle("我的报告")
        Spacer(Modifier.height(12.dp))
        ReportEntry("本日报告", today, onOpenReport)
        ReportEntry("本月报告", today.take(7), onOpenReport)
        ReportEntry("年度报告", today.take(4), onOpenReport)
        Spacer(Modifier.height(18.dp))

        WearableSection(repo, accountId)
        Spacer(Modifier.height(18.dp))

        MemorySection(repo, accountId)
        Spacer(Modifier.height(18.dp))

        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(14.dp)).clickable { }.padding(16.dp)) {
            Text("数据与隐私", fontSize = 15.sp, fontWeight = FontWeight.Medium, color = Ink)
            Spacer(Modifier.height(4.dp))
            Text("来源标注 · 独立授权摘要 · 密钥不落地 · 私聊不可转发", fontSize = 11.sp, color = MutedInk)
        }
        Spacer(Modifier.height(16.dp))
        Text("正式登录按已确认安排留到软件通过测试后。", fontSize = 11.sp, color = MutedInk)
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
fun AnimalCompanionSection(repo: MoriRepository, onSaved: () -> Unit = {}) {
    var options by remember { mutableStateOf<List<AnimalOption>>(emptyList()) }
    var physicalId by remember { mutableStateOf("06") }
    var psychologicalId by remember { mutableStateOf("14") }
    var physicalCustom by remember { mutableStateOf<CustomAnimal?>(null) }
    var psychologicalCustom by remember { mutableStateOf<CustomAnimal?>(null) }
    var editing by remember { mutableStateOf<String?>(null) } // "physical" | "psychological"
    var status by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    var ready by remember(repo){mutableStateOf(false)}
    var savingPair by remember{mutableStateOf(false)}
    var attempt by remember{mutableStateOf(0)}
    LaunchedEffect(repo,attempt) {
        status=null
        when (val r = repo.listAnimals()) {
            is ServiceResult.Ok -> options = r.data
            is ServiceResult.Err -> status = "动物目录读取失败：${r.message}"
        }
    }

    val current = remember { mutableStateOf(0) }
    LaunchedEffect(repo,attempt) {
        val existing=repo.getCompanions()
        if(existing is ServiceResult.Err){status=existing.message;return@LaunchedEffect}
        existing.getOrNull()?.forEach { a ->
            a.animalId?.let { if (a.role=="physical") physicalId=it else psychologicalId=it }
            if (a.animalCustom) {
                val c = CustomAnimal(a.animalSpecies.orEmpty(),a.name,a.animalEn,a.animalPersonality,a.animalIdentity,
                    a.animalTraits,a.animalProps,a.animalAppearance,a.animalEmoji,a.animalColor,a.islandRegion)
                if (a.role=="physical") physicalCustom=c else psychologicalCustom=c
            }
        }
        ready=true
    }
    if(!ready || options.isEmpty()){
        Text(status ?: "正在准备登岛名册…",color=MutedInk)
        if(status!=null)TextButton(onClick={attempt++}){Text("重新读取")}
        return
    }
    SectionTitle("选两位登岛搭子")
    Row {
        listOf("生理搭子","心理搭子").forEachIndexed { i,role ->
            TextButton(onClick={ current.value=i }) {
                Text((if(current.value==i) "● " else "○ ") + role + " · " +
                    (if(i==0) physicalCustom?.name ?: options.find { it.id==physicalId }?.nameCn.orEmpty()
                    else psychologicalCustom?.name ?: options.find { it.id==psychologicalId }?.nameCn.orEmpty()))
            }
        }
    }
    com.mori.app.data.islandIds.chunked(4).forEach { group ->
        Row(Modifier.fillMaxWidth()) {
            group.forEach { id ->
                val picked=(id==physicalId && physicalCustom==null)||(id==psychologicalId && psychologicalCustom==null)
                Column(Modifier.weight(1f).clip(RoundedCornerShape(14.dp))
                    .background(if(picked) com.mori.app.ui.theme.PaleGreen else androidx.compose.ui.graphics.Color.Transparent)
                    .clickable {
                        if (current.value==0) {
                            if(id==psychologicalId && psychologicalCustom==null) { psychologicalId=physicalId; psychologicalCustom=physicalCustom }
                            physicalId=id; physicalCustom=null
                        } else {
                            if(id==physicalId && physicalCustom==null) { physicalId=psychologicalId; physicalCustom=psychologicalCustom }
                            psychologicalId=id; psychologicalCustom=null
                        }
                        current.value=1-current.value
                    }.padding(3.dp), horizontalAlignment=Alignment.CenterHorizontally) {
                    AnimalArt(id,Modifier.size(55.dp))
                    Text(options.find{it.id==id}?.nameCn.orEmpty(),fontSize=13.sp,color=Ink)
                }
            }
        }
    }
    Spacer(Modifier.height(8.dp))
    Text("可从 16 只预设里挑，也完全自定义物种、性格与世界观；两只搭子须不同，选择当天是第 1 天。", fontSize = 12.sp, color = MutedInk)
    Spacer(Modifier.height(10.dp))

    fun label(id: String, custom: CustomAnimal?): String {
        if (custom != null) return "${custom.emoji ?: "✦"} ${custom.name} ${custom.species} · 自定义"
        val a = options.firstOrNull { it.id == id }
        return if (a == null) id else "${a.emoji} ${a.nameCn} ${a.nameEn} · ${a.region}"
    }

    fun nextId(current: String): String {
        if (options.isEmpty()) return current
        val i = options.indexOfFirst { it.id == current }
        return options[(i + 1) % options.size].id
    }

    Column {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("生活搭子", fontSize = 12.sp, color = MutedInk)
                Text(label(physicalId, physicalCustom), fontSize = 14.sp, color = Ink)
            }
        }
        Row {
            OutlinedButton(onClick = {
                physicalCustom = null
                if (options.isNotEmpty()) {
                    val i = options.indexOfFirst { it.id == physicalId }
                    physicalId = options[(i + 1) % options.size].id
                }
            }) { Text("换一只") }
            Spacer(Modifier.width(8.dp))
            OutlinedButton(onClick = { editing = "physical" }) {
                Text(if (physicalCustom == null) "自定义" else "编辑自定义")
            }
        }
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("心理搭子", fontSize = 12.sp, color = MutedInk)
                Text(label(psychologicalId, psychologicalCustom), fontSize = 14.sp, color = Ink)
            }
        }
        Row {
            OutlinedButton(onClick = {
                psychologicalCustom = null
                if (options.isEmpty()) return@OutlinedButton
                val i = options.indexOfFirst { it.id == psychologicalId }
                psychologicalId = options[(i + 1) % options.size].id
            }) { Text("换一只") }
            Spacer(Modifier.width(8.dp))
            OutlinedButton(onClick = { editing = "psychological" }) {
                Text(if (psychologicalCustom == null) "自定义" else "编辑自定义")
            }
        }
    }

    editing?.let { target ->
        Spacer(Modifier.height(10.dp))
        Text("自定义${if (target == "physical") "生活" else "心理"}搭子", fontSize = 13.sp, color = Ink)
        CustomAnimalEditor(
            initial = if (target == "physical") physicalCustom else psychologicalCustom
        ) { custom ->
            if (target == "physical") physicalCustom = custom else psychologicalCustom = custom
            editing = null
        }
    }

    Spacer(Modifier.height(10.dp))
    Button(
        onClick = {
            status = null
            savingPair=true
            scope.launch {
                val r = repo.selectCompanions(
                    physical = if (physicalCustom == null) physicalId else null,
                    psychological = if (psychologicalCustom == null) psychologicalId else null,
                    physicalCustom = physicalCustom,
                    psychologicalCustom = psychologicalCustom
                )
                savingPair=false
                status = when (r) {
                    is ServiceResult.Ok -> { onSaved(); r.notice ?: "两只搭子已确认，今天开始成长" }
                    is ServiceResult.Err -> "选择失败：${r.message}"
                }
            }
        },
        enabled = !savingPair && editing==null && (physicalId != psychologicalId || physicalCustom != null || psychologicalCustom != null)
    ) { Text("确认选择两只搭子") }
    status?.let { Text(it, fontSize = 12.sp, color = MutedInk) }
}

@Composable
private fun CustomAnimalEditor(initial: CustomAnimal?, onSave: (CustomAnimal) -> Unit) {
    var species by remember { mutableStateOf(initial?.species ?: "") }
    var name by remember { mutableStateOf(initial?.name ?: "") }
    var nameEn by remember { mutableStateOf(initial?.nameEn ?: "") }
    var personality by remember { mutableStateOf(initial?.personality ?: "") }
    var identity by remember { mutableStateOf(initial?.identity ?: "") }
    var traits by remember { mutableStateOf(initial?.traits ?: "") }
    var props by remember { mutableStateOf(initial?.props ?: "") }
    var appearance by remember { mutableStateOf(initial?.appearance ?: "") }
    var emoji by remember { mutableStateOf(initial?.emoji ?: "") }
    var region by remember { mutableStateOf(initial?.region ?: "晴芽原野") }

    OutlinedTextField(value = species, onValueChange = { species = it }, label = { Text("物种 *（如：云朵鲸 / 会发光的狐狸）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("名字 *") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(value = nameEn, onValueChange = { nameEn = it }, label = { Text("英文名（选填）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(value = personality, onValueChange = { personality = it }, label = { Text("性格定位（选填）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(value = identity, onValueChange = { identity = it }, label = { Text("职业 / 社会身份（选填）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(value = traits, onValueChange = { traits = it }, label = { Text("习性 / 世界观（选填）") }, modifier = Modifier.fillMaxWidth(), minLines = 2)
    OutlinedTextField(value = props, onValueChange = { props = it }, label = { Text("随身道具与服饰（选填）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(value = appearance, onValueChange = { appearance = it }, label = { Text("外形与动作画面（选填）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(value = emoji, onValueChange = { emoji = it }, label = { Text(" Emoji（选填，如 🦊）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(value = region, onValueChange = { region = it }, label = { Text("归属地区：晴芽原野 / 松果森林 / 泡泡水湾 / 星眠山谷") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    Spacer(Modifier.height(8.dp))
    Button(
        onClick = { onSave(CustomAnimal(species.trim(), name.trim(), nameEn.trim().ifBlank { null }, personality.trim().ifBlank { null }, identity.trim().ifBlank { null }, traits.trim().ifBlank { null }, props.trim().ifBlank { null }, appearance.trim().ifBlank { null }, emoji.trim().ifBlank { null }, region = region.trim().ifBlank { null })) },
        enabled = species.isNotBlank() && name.isNotBlank()
    ) { Text("保存设定") }
}

@Composable
private fun DeepSeekConnection(repo: MoriRepository, onSwitch: () -> Unit) {
    var key by remember { mutableStateOf("") }
    var status by remember { mutableStateOf<String?>(null) }
    var connecting by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    SectionTitle("搭子的 DeepSeek 连接")
    Spacer(Modifier.height(8.dp))
    if (repo !is ApiRepository) {
        OutlinedButton(onClick = onSwitch) { Text("切换到联网模式") }
        return
    }
    Text("同一把密钥用于生理和心理搭子，服务重启后需重新连接。", fontSize = 12.sp, color = MutedInk)
    OutlinedTextField(
        value = key, onValueChange = { key = it.take(512) }, singleLine = true,
        label = { Text("DeepSeek API 密钥") }, visualTransformation = PasswordVisualTransformation(),
        modifier = Modifier.fillMaxWidth(), enabled = !connecting
    )
    Button(enabled = key.isNotBlank() && !connecting, onClick = {
        connecting = true
        scope.launch {
            try {
                status = when (val result = repo.connectDeepSeek(key)) {
                    is ServiceResult.Ok -> {
                        key = ""
                        "生理和心理搭子已连接 · ${result.data}"
                    }
                    is ServiceResult.Err -> result.message
                }
            } finally {
                connecting = false
            }
        }
    }) { Text(if (connecting) "连接中…" else "连接两位搭子") }
    status?.let { Text(it, fontSize = 12.sp, color = Ink) }
}

@Composable
private fun ServiceStatusCard(repo: MoriRepository, dataSource: DataSource) {
    var status by remember { mutableStateOf<String?>(null) }
    var checking by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    fun probe() {
        checking = true
        scope.launch {
            status = when (val r = repo.ping()) {
                is ServiceResult.Ok -> "可达 · ${if (dataSource == DataSource.API) "GET /health 200" else "本地 Demo"}"
                is ServiceResult.Err -> "不可达 · ${r.message}"
            }
            checking = false
        }
    }

    SectionTitle("服务连接 · 只测当前数据源")
    Spacer(Modifier.height(10.dp))
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
        Text(status ?: "尚未探测", fontSize = 12.sp,
            color = if (status?.startsWith("不可达") == true) WarmOrange else Ink)
        Spacer(Modifier.height(8.dp))
        Box(Modifier.clip(RoundedCornerShape(9.dp)).background(PaleGreen)
            .clickable { probe() }.padding(horizontal = 14.dp, vertical = 8.dp)) {
            Text(if (checking) "探测中…" else "探测连接", fontSize = 11.sp, color = DeepGreen)
        }
        Spacer(Modifier.height(6.dp))
        Text("网络请求在 I/O 线程执行；失败不自动改用演示数据。", fontSize = 10.sp, color = MutedInk)
    }
}

@Composable
private fun ReportEntry(title: String, sub: String, onOpen: (String, String) -> Unit) {
    val period = when (title) { "本日报告" -> "daily"; "本月报告" -> "monthly"; else -> "yearly" }
    Column {
        // 修复：每条周期分别提供生理、心理两个可点入口
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            ReportChip(title, sub, "生理", DeepGreen, PaleGreen, Modifier.weight(1f)) { onOpen(period, "physical") }
            ReportChip(title, sub, "心理", WarmOrange, PaleOrange, Modifier.weight(1f)) { onOpen(period, "psychological") }
        }
        Spacer(Modifier.height(10.dp))
    }
}

@Composable
private fun ReportChip(title: String, sub: String, scopeLabel: String, color: Color, bg: Color,
                       modifier: Modifier, onClick: () -> Unit) {
    Column(modifier.clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).clickable { onClick() }.padding(14.dp)) {
        Text("$title · $scopeLabel", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = color)
        Spacer(Modifier.height(4.dp))
        Text(sub, fontSize = 11.sp, color = MutedInk)
        Spacer(Modifier.height(8.dp))
        Box(Modifier.clip(RoundedCornerShape(8.dp)).background(bg).padding(horizontal = 8.dp, vertical = 3.dp)) {
            Text("进入$scopeLabel", fontSize = 11.sp, color = color)
        }
    }
}

@Composable
private fun WearableSection(repo: MoriRepository, accountId: String) {
    if (repo is ApiRepository) {
        HealthConnectSteps(repo, accountId)
        return
    }
    var state by remember { mutableStateOf(WearableState()) }
    val coroutineScope = rememberCoroutineScope()
    LaunchedEffect(accountId, repo) {
        when (val r = repo.getWearableState(accountId)) { is ServiceResult.Ok -> state = r.data; else -> {} }
    }
    SectionTitle("穿戴数据 · 可追溯")
    Spacer(Modifier.height(10.dp))
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
        Text("免后端演示 · 使用标注为示例的多指标数据",
            fontSize = 13.sp, color = Ink)
        Spacer(Modifier.height(4.dp))
        Text("授权状态：${wearableLabel(state.permissionState)}", fontSize = 12.sp, color = MutedInk)
        Spacer(Modifier.height(4.dp))
        Text("来源：${state.sourceName}（${state.source}）· 步数：${state.steps}", fontSize = 12.sp, color = MutedInk)
        Spacer(Modifier.height(4.dp))
        Text("最后同步：${state.lastSyncAt ?: "暂无记录"}", fontSize = 12.sp, color = MutedInk)
        Spacer(Modifier.height(8.dp))
        // 逐条展示：日期 / 指标 / 数值+单位 / 来源；压力/情绪/元气仅列有来源者
        if (state.records.isEmpty()) {
            Text("暂无穿戴记录（未授权或无数据）", fontSize = 12.sp, color = MutedInk)
        } else {
            Text("逐条记录（示例）", fontSize = 12.sp, fontWeight = FontWeight.Medium, color = DeepGreen)
            state.records.forEach { rec ->
                val unitPart = if (rec.unit.isBlank()) "" else " ${rec.unit}"
                Text("· ${rec.day} · ${metricLabel(rec.metricKey)}：${rec.value}$unitPart · ${rec.sourceName}",
                    fontSize = 11.sp, color = MutedInk)
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(state.note, fontSize = 11.sp, color = MintText)
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            listOf("granted", "denied", "revoked").forEach { s ->
                Box(Modifier.clip(RoundedCornerShape(8.dp)).background(PaleGreen)
                    .clickable {
                        coroutineScope.launch {
                            when (val r = repo.setWearablePermission(accountId, s)) { is ServiceResult.Ok -> state = r.data; else -> {} }
                        }
                    }.padding(horizontal = 10.dp, vertical = 7.dp)) {
                    Text(s, fontSize = 11.sp, color = DeepGreen)
                }
            }
        }
        Spacer(Modifier.height(6.dp))
        Text("可模拟：权限拒绝 / 撤回 / 重开 / 无数据。真机读步数由项目组最后实测。",
            fontSize = 10.sp, color = MutedInk)
    }
}

@Composable
private fun HealthConnectSteps(repo: ApiRepository, accountId: String) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    // 第 06 轮：步数 + 睡眠 + 心率 + 血氧 四种读取权限
    val permissions = remember {
        setOf(
            HealthPermission.getReadPermission(StepsRecord::class),
            HealthPermission.getReadPermission(SleepSessionRecord::class),
            HealthPermission.getReadPermission(HeartRateRecord::class),
            HealthPermission.getReadPermission(OxygenSaturationRecord::class)
        )
    }
    var availability by remember { mutableStateOf(HealthConnectClient.getSdkStatus(context)) }
    var permitted by remember(accountId) { mutableStateOf(false) }
    var message by remember(accountId) { mutableStateOf("") }
    var records by remember(accountId) { mutableStateOf<List<com.mori.app.data.WearableRecord>>(emptyList()) }
    var synchronizing by remember(accountId) { mutableStateOf(false) }
    val launcher = rememberLauncherForActivityResult(PermissionController.createRequestPermissionResultContract()) { granted ->
        permitted = permissions.all { it in granted }
        message = if (permitted) "四项穿戴权限已开启" else "部分权限未授予，未授予的指标不会读取"
    }
    androidx.compose.runtime.DisposableEffect(lifecycle, accountId) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) scope.launch {
                availability = HealthConnectClient.getSdkStatus(context)
                permitted = availability == HealthConnectClient.SDK_AVAILABLE && runCatching {
                    val granted = HealthConnectClient.getOrCreate(context).permissionController.getGrantedPermissions()
                    permissions.all { it in granted }
                }.getOrDefault(false)
                if (!permitted) records = emptyList()
            }
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer) }
    }
    SectionTitle("穿戴数据 · 可追溯")
    Spacer(Modifier.height(10.dp))
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
        Text(when (availability) {
            HealthConnectClient.SDK_AVAILABLE -> if (permitted) "Health Connect 四项权限已授予" else "需要授权步数/睡眠/心率/血氧读取"
            HealthConnectClient.SDK_UNAVAILABLE_PROVIDER_UPDATE_REQUIRED -> "请安装或更新 Health Connect"
            else -> "此设备当前无法使用 Health Connect（模拟器常用示例数据验收）"
        }, fontSize = 13.sp, color = Ink)
        if (availability == HealthConnectClient.SDK_AVAILABLE) {
            Spacer(Modifier.height(8.dp))
            if (!permitted) androidx.compose.material3.TextButton(onClick = { launcher.launch(permissions) }) {
                Text("授权读取四项指标")
            } else androidx.compose.material3.TextButton(enabled = !synchronizing, onClick = {
                synchronizing = true
                scope.launch {
                    try {
                        val client = HealthConnectClient.getOrCreate(context)
                        val granted = client.permissionController.getGrantedPermissions()
                        if (!permissions.all { it in granted }) {
                            permitted = false; records = emptyList(); message = "部分权限已撤回，请重新授权"
                            return@launch
                        }
                        val day = java.time.LocalDate.parse(Clock.today())
                        val zone = java.time.ZoneId.of("Asia/Shanghai")
                        val start = day.atStartOfDay(zone).toInstant()
                        val end = java.time.Instant.now()
                        val range = TimeRangeFilter.between(start, end)
                        val collected = mutableListOf<com.mori.app.data.WearableRecord>()
                        fun sourceName(origins: Collection<androidx.health.connect.client.records.metadata.DataOrigin>): String {
                            val packages = origins.map { it.packageName }.distinct().sorted().joinToString("、")
                            return if (packages.isBlank()) "Health Connect" else "Health Connect（$packages）".take(160)
                        }
                        // 步数
                        val stepsAgg = client.aggregate(AggregateRequest(setOf(StepsRecord.COUNT_TOTAL), range))
                        stepsAgg[StepsRecord.COUNT_TOTAL]?.let { count ->
                            collected += com.mori.app.data.WearableRecord(day.toString(), "steps", count.toString(),
                                "步", "wearable", sourceName(stepsAgg.dataOrigins), "hc-steps-$day")
                        }
                        // 心率（最近一条）：来源取该条记录自身的 dataOrigin
                        val hr = client.readRecords(ReadRecordsRequest(HeartRateRecord::class, range))
                        hr.records.lastOrNull()?.let { record ->
                            record.samples.lastOrNull()?.let { sample ->
                                collected += com.mori.app.data.WearableRecord(day.toString(), "heart_rate",
                                    sample.beatsPerMinute.toString(), "次/分", "wearable",
                                    sourceName(listOf(record.metadata.dataOrigin)), "hc-hr-$day")
                            }
                        }
                        // 血氧（最近一条）
                        val oxygen = client.readRecords(ReadRecordsRequest(OxygenSaturationRecord::class, range))
                        oxygen.records.lastOrNull()?.let { rec ->
                            collected += com.mori.app.data.WearableRecord(day.toString(), "spo2_percent",
                                rec.percentage.value.toInt().toString(), "%", "wearable",
                                sourceName(listOf(rec.metadata.dataOrigin)), "hc-o2-$day")
                        }
                        // 睡眠（最近一段，用时长分钟）
                        val sleeps = client.readRecords(ReadRecordsRequest(SleepSessionRecord::class, range))
                        sleeps.records.lastOrNull()?.let { rec ->
                            val minutes = java.time.Duration.between(rec.startTime, rec.endTime).toMinutes()
                            collected += com.mori.app.data.WearableRecord(day.toString(), "sleep_minutes", minutes.toString(),
                                "分钟", "wearable", sourceName(listOf(rec.metadata.dataOrigin)), "hc-sleep-$day")
                        }
                        records = collected
                        if (collected.isEmpty()) {
                            message = "Health Connect 当天暂无可用数据（拒绝/无数据状态）"
                        } else {
                            message = when (val saved = repo.importWearableRecords(collected)) {
                                is ServiceResult.Ok -> "已同步 ${saved.data.accepted} 条，更新 ${saved.data.updated} 条，未变 ${saved.data.unchanged} 条"
                                is ServiceResult.Err -> "读取成功，同步失败：${saved.message}"
                            }
                        }
                    } catch (cancelled: kotlinx.coroutines.CancellationException) { throw cancelled }
                    catch (_: SecurityException) { permitted = false; records = emptyList(); message = "穿戴权限不可用（可能已撤回）" }
                    catch (_: Exception) { message = "读取穿戴数据失败，请打开 Health Connect 后重试" }
                    finally { synchronizing = false }
                }
            }) { Text(if (synchronizing) "正在读取和同步" else "读取并同步四项指标") }
        }
        // 逐条显示：日期 / 指标 / 数值+单位 / 来源
        records.forEach { rec ->
            val unitPart = if (rec.unit.isBlank()) "" else " ${rec.unit}"
            Spacer(Modifier.height(4.dp))
            Text("· ${rec.day} · ${metricLabel(rec.metricKey)}：${rec.value}$unitPart · ${rec.sourceName}",
                fontSize = 11.sp, color = MutedInk)
        }
        if (message.isNotBlank()) { Spacer(Modifier.height(6.dp)); Text(message, fontSize = 12.sp, color = MutedInk) }
    }
}

@Composable
private fun MemorySection(repo: MoriRepository, accountId: String) {
    var items by remember { mutableStateOf<List<MemoryItem>>(emptyList()) }
    var showTrash by remember { mutableStateOf(false) }
    var text by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val coroutineScope = rememberCoroutineScope()

    fun applyMemoryResult(result: ServiceResult<List<MemoryItem>>) {
        when (result) {
            is ServiceResult.Ok -> { items = result.data; error = null }
            is ServiceResult.Err -> error = result.message
        }
    }

    suspend fun refresh() {
        applyMemoryResult(repo.getMemories(accountId))
    }
    LaunchedEffect(accountId, repo) { items = emptyList(); refresh() }

    SectionTitle("个人记忆 · 来源 / 删除 / 30 天回收站")
    Spacer(Modifier.height(10.dp))
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
        val active = items.filter { it.deletedAt == null }
        error?.let { Text(it, fontSize = 12.sp, color = WarmOrange) }
        active.forEach { m ->
            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(m.content, fontSize = 13.sp, color = Ink)
                    val sourceLabel = listOf(m.source, m.createdAt.take(10)).filter { it.isNotBlank() }
                    Text("来源：${sourceLabel.joinToString(" · ")}", fontSize = 10.sp, color = MutedInk)
                }
                Text("删除", fontSize = 11.sp, color = WarmOrange, modifier = Modifier.clickable(enabled = !busy) {
                    busy = true
                    coroutineScope.launch {
                        try { applyMemoryResult(repo.deleteMemory(accountId, m.id, m.kind, m.content)) }
                        finally { busy = false }
                    }
                })
            }
        }
        if (active.isEmpty() && error == null) Text("暂无记忆", fontSize = 12.sp, color = MutedInk)
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(value = text, onValueChange = { text = it },
            label = { Text("添加一条记忆") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
        Spacer(Modifier.height(6.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(Modifier.clip(RoundedCornerShape(8.dp)).background(DeepGreen)
                .clickable(enabled = !busy && text.isNotBlank()) {
                    busy = true
                    coroutineScope.launch {
                        try {
                            val result = repo.addMemory(accountId, text, "self_report")
                            applyMemoryResult(result)
                            if (result is ServiceResult.Ok) text = ""
                        } finally { busy = false }
                    }
                }.padding(horizontal = 14.dp, vertical = 8.dp)) { Text("保存（来源 self_report）", fontSize = 11.sp, color = Color.White) }
            Box(Modifier.clip(RoundedCornerShape(8.dp)).background(PaleGreen)
                .clickable { showTrash = !showTrash }.padding(horizontal = 14.dp, vertical = 8.dp)) {
                Text("回收站（${items.count { it.deletedAt != null }}）", fontSize = 11.sp, color = DeepGreen)
            }
        }
        if (showTrash) {
            Spacer(Modifier.height(10.dp))
            Text("30 天内可恢复：", fontSize = 11.sp, color = MintText)
            items.filter { it.deletedAt != null }.forEach { m ->
                Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(m.content, fontSize = 12.sp, color = MutedInk, modifier = Modifier.weight(1f))
                    Text("恢复", fontSize = 11.sp, color = DeepGreen, modifier = Modifier.clickable(enabled = !busy) {
                        busy = true
                        coroutineScope.launch {
                            try { applyMemoryResult(repo.restoreMemory(accountId, m.id)) }
                            finally { busy = false }
                        }
                    })
                }
            }
        }
        Spacer(Modifier.height(6.dp))
        Text("删除后从下一轮对话立即消失；共享仅来自独立授权的摘要。", fontSize = 10.sp, color = MutedInk)
    }
}

private fun wearableLabel(state: String): String = when (state) {
    "granted" -> "已授权（granted）"
    "denied" -> "已拒绝（denied），可再次申请"
    "revoked" -> "已撤回（revoked），需重新申请"
    else -> "未申请（not_requested）"
}

/** 穿戴指标中文标签；压力/情绪/元气仅显示确实有来源的字段（由数据层保证）。 */
private fun metricLabel(key: String): String = when (key) {
    "steps" -> "步数"
    "sleep" -> "睡眠"
    "heart_rate" -> "心率"
    "blood_oxygen", "spo2_percent" -> "血氧"
    "sleep_minutes" -> "睡眠"
    "stress" -> "压力"
    "mood" -> "情绪"
    "vitality" -> "元气"
    else -> key
}
