package com.mori.app

import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Book
import androidx.compose.material.icons.filled.Explore
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Cottage
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.AppContainer
import com.mori.app.data.Clock
import com.mori.app.data.DataSource
import com.mori.app.data.MoriRepository
import com.mori.app.data.ServiceResult
import com.mori.app.ui.screens.ChatScreen
import com.mori.app.ui.screens.DiaryScreen
import com.mori.app.ui.screens.ExploreScreen
import com.mori.app.ui.screens.HomeScreen
import com.mori.app.ui.screens.OnboardingScreen
import com.mori.app.ui.screens.ProfileScreen
import com.mori.app.ui.screens.ReportScreen
import com.mori.app.ui.screens.IslandScreen
import com.mori.app.ui.screens.ChoosePair
import com.mori.app.ui.screens.SessionErrorScreen
import com.mori.app.ui.screens.SessionLoadingScreen
import com.mori.app.ui.theme.Cream
import com.mori.app.ui.theme.CreamCard
import com.mori.app.ui.theme.DeepGreen
import com.mori.app.ui.theme.LineColor
import com.mori.app.ui.theme.MoriTheme
import com.mori.app.ui.theme.MutedInk
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private lateinit var container: AppContainer

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        container = AppContainer(applicationContext)
        setContent {
            MoriTheme { MoriApp(container) }
        }
    }
}

/** 会话门状态：真实模式未拿到账号前，不允许进入主界面 */
private sealed interface SessionUi {
    data object Checking : SessionUi
    data object NeedOnboarding : SessionUi
    data class Working(val message: String, val detail: String?) : SessionUi
    data class Ready(val accountId: String, val name: String) : SessionUi
    data class Failed(val title: String, val message: String, val authFailure: Boolean) : SessionUi
}

private data class OnboardingRequest(
    val name: String,
    val skipped: Boolean,
    val draft: String,
    val answers: com.mori.app.data.OnboardingAnswers
)

@Composable
private fun MoriApp(container: AppContainer) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    // 数据源与 revision 都是 Compose 状态：切源后 repo 一定被重建，不会残留旧源页面
    val revision = container.revision
    val source = container.dataSource
    val repo: MoriRepository = remember(revision, source) { container.repository() }

    var ui by remember(revision, source) { mutableStateOf<SessionUi>(SessionUi.Checking) }
    var pending by remember(revision, source) { mutableStateOf<OnboardingRequest?>(null) }
    var job by remember(revision, source) { mutableStateOf<Job?>(null) }

    var showSourceSwitch by remember { mutableStateOf(false) }
    var residentTarget by remember(revision) { mutableStateOf<String?>(null) }
    var tab by remember(revision) { mutableIntStateOf(0) }
    var chatMode by remember { mutableStateOf<String?>(null) }
    var journalTarget by remember { mutableStateOf<com.mori.app.data.JournalEntry?>(null) }
    var reportPeriod by remember { mutableStateOf<String?>(null) }
    var reportScope by remember { mutableStateOf("physical") }
    var toast by remember { mutableStateOf<String?>(null) }

    suspend fun bootstrap() {
        if (container.dataSource == DataSource.DEMO) {
            ui = if (container.store.demoOnboardingComplete) {
                SessionUi.Ready(container.store.demoUserId, container.store.displayName)
            } else SessionUi.NeedOnboarding
            return
        }
        // 真实模式：没有 token 就必须先建会话，绝不使用 demo 用户身份
        if (container.store.apiToken.isBlank()) {
            ui = SessionUi.NeedOnboarding
            return
        }
        ui = SessionUi.Working("正在连接业务服务…", container.store.apiBaseUrl)
        when (val r = repo.getAccount()) {
            is ServiceResult.Ok -> {
                container.saveApiAccount(r.data.copy(token = container.store.apiToken))
                ui = SessionUi.Ready(r.data.userId, r.data.displayName.ifBlank { container.store.apiDisplayName })
            }
            is ServiceResult.Err -> {
                ui = if (r.kind == ServiceResult.Err.Kind.AUTH) {
                    SessionUi.Failed("会话已失效", r.message, authFailure = true)
                } else {
                    SessionUi.Failed("无法连接业务服务", r.message, authFailure = false)
                }
            }
        }
    }

    suspend fun submitOnboarding(req: OnboardingRequest) {
        pending = req
        if (container.dataSource == DataSource.DEMO) {
            repo.completeOnboarding(req.name, req.skipped, req.draft)
            // 第 06 轮：Demo 也保存结构化答案（未答项留空），与真实模式同一数据形态
            repo.submitOnboardingAnswers(req.answers)
            container.store.saveWelcomeProfile(source, container.store.demoUserId, req.answers)
            container.store.displayName = req.name
            ui = SessionUi.Ready(container.store.demoUserId, req.name)
            return
        }
        ui = SessionUi.Working("正在建立会话…", "POST ${container.store.apiBaseUrl}/v1/session")
        when (val created = repo.createSession(req.name, "Asia/Shanghai")) {
            is ServiceResult.Err -> {
                ui = SessionUi.Failed(
                    title = if (created.kind == ServiceResult.Err.Kind.AUTH) "认证失败" else "会话建立失败",
                    message = created.message,
                    authFailure = created.kind == ServiceResult.Err.Kind.AUTH
                )
                return
            }
            is ServiceResult.Ok -> {
                // token 到手后才继续；失败不写入 store，避免留下"半认证"状态
                ui = SessionUi.Working("正在保存首次设置…", "POST /v1/onboarding")
                // 第 06 轮：按公共合同提交真实选择（兴趣/科研/压力/运动/身高体重），未答留空。
                // ApiRepository 的实现会带 Bearer 并如实返回失败。
                val done = if (repo is com.mori.app.data.ApiRepository) {
                    repo.completeOnboardingWithAnswers(req.answers, req.name, req.draft)
                } else {
                    repo.submitOnboardingAnswers(req.answers)
                }
                when (done) {
                    is ServiceResult.Ok -> {
                        val acc = done.data.copy(token = created.data.token)
                        container.store.saveWelcomeProfile(source, acc.userId, req.answers)
                        container.saveApiAccount(acc)
                        ui = SessionUi.Ready(acc.userId, acc.displayName.ifBlank { req.name })
                    }
                    is ServiceResult.Err -> ui = SessionUi.Failed("首次设置未保存", done.message, false)
                }
            }
        }
    }

    fun start(block: suspend () -> Unit) {
        job?.cancel()
        job = scope.launch {
            try {
                block()
            } catch (_: CancellationException) {
                ui = SessionUi.Failed("已取消", "操作已取消，可用当前数据源重试。", false)
            }
        }
    }

    LaunchedEffect(revision, source) {
        ui = SessionUi.Checking
        bootstrap()
    }

    fun confirmTask(id: String) {
        val today = Clock.today()
        val tomorrow = Clock.nextDay(today)
        scope.launch {
            // event_id = 任务 + 日期，重复点击同一任务同一天只记一次（幂等键）
            val r = repo.confirmTask(id, "evt-$id-$today", "completed", today)
            toast = when (r) {
                is ServiceResult.Ok -> "已记录（$today）· $tomorrow 报告回顾一次"
                is ServiceResult.Err -> "确认失败：${r.message}"
            }
        }
    }

    toast?.let { msg ->
        Toast.makeText(context, msg, Toast.LENGTH_SHORT).show()
        LaunchedEffect(msg) { kotlinx.coroutines.delay(1200); toast = null }
    }

    when (val state = ui) {
        SessionUi.Checking -> SessionLoadingScreen("正在准备…", null) { }
        SessionUi.NeedOnboarding -> OnboardingScreen(
            initialDisplayName = container.store.displayName,
            realMode = source == DataSource.API,
            onFinish = { name, skipped, draft, answers ->
                start { submitOnboarding(OnboardingRequest(name, skipped, draft, answers)) }
            }
        )
        is SessionUi.Working -> SessionLoadingScreen(state.message, state.detail) {
            job?.cancel()
            ui = SessionUi.NeedOnboarding
        }
        is SessionUi.Failed -> SessionErrorScreen(
            title = state.title,
            message = state.message,
            authFailure = state.authFailure,
            onRetry = { start { pending?.let { submitOnboarding(it) } ?: bootstrap() } },
            onReauth = {
                start {
                    container.signOutApi()
                    pending = null
                    ui = SessionUi.NeedOnboarding
                }
            },
            onUseDemo = { start { container.switchDataSource(DataSource.DEMO) } }
        )
        is SessionUi.Ready -> {
            val accountId = state.accountId

            BackHandler(enabled = chatMode != null || reportPeriod != null || tab != 0) {
                when {
                    chatMode != null -> chatMode = null
                    reportPeriod != null -> reportPeriod = null
                    tab != 0 -> tab = 0
                }
            }

            var selected by remember(repo,accountId) { mutableStateOf<Boolean?>(null) }
            var retry by remember(repo) { mutableIntStateOf(0) }
            var error by remember(repo) { mutableStateOf<String?>(null) }
            LaunchedEffect(repo,accountId,retry) {
                error=null
                when(val res=repo.getCompanions()){
                    is ServiceResult.Ok -> selected=res.data.count { !it.animalId.isNullOrBlank() }==2
                    is ServiceResult.Err -> error=res.message
                }
            }
            if(error!=null){
                SessionErrorScreen("搭子信息暂不可用",error.orEmpty(),false,{retry++},{start { container.signOutApi() }},{start { container.switchDataSource(DataSource.DEMO) }})
            } else if(selected==null){
                SessionLoadingScreen("准备登岛…",null){}
            } else if(selected==false){
                ChoosePair(repo) { selected=true }
            } else if (chatMode=="watch") {
                IslandScreen(repo,accountId,true,{chatMode=null},{chatMode=it},{residentTarget=it;chatMode=null; tab=1})
            } else if (chatMode != null) {
                ChatScreen(
                    repo = repo,
                    accountId = accountId,
                    mode = chatMode!!,
                    onBack = { chatMode = null },
                    onConfirmTask = { confirmTask(it) },
                    onOpenJournal = { entry ->
                        journalTarget = entry
                        tab = 2
                        chatMode = null
                    },
                    onStatus = { toast = it }
                )
            } else if (reportPeriod != null) {
                ReportScreen(
                    repo = repo,
                    period = reportPeriod!!,
                    initialScope = reportScope,
                    onBack = { reportPeriod = null },
                    onTaskConfirmed = { confirmTask(it) }
                )
            } else {
                val items = listOf(
                    NavItem("首页", Icons.Default.Home),
                    NavItem("探索", Icons.Default.Explore),
                    NavItem("日记", Icons.Default.Book),
                    NavItem("小家", Icons.Default.Cottage),
                    NavItem("我的", Icons.Default.Person)
                )
                Scaffold(
                    containerColor = Cream,
                    bottomBar = {
                        NavigationBar(containerColor = Cream, contentColor = MutedInk) {
                            items.forEachIndexed { index, item ->
                                NavigationBarItem(
                                    selected = tab == index,
                                    onClick = { tab = index },
                                    icon = { Icon(item.icon, contentDescription = item.label) },
                                    label = { Text(item.label) },
                                    colors = NavigationBarItemDefaults.colors(
                                        selectedIconColor = DeepGreen, selectedTextColor = DeepGreen,
                                        indicatorColor = Cream, unselectedIconColor = MutedInk,
                                        unselectedTextColor = MutedInk
                                    )
                                )
                            }
                        }
                    }
                ) { padding ->
                    Box(Modifier.padding(padding)) {
                        when (tab) {
                            0 -> HomeScreen(
                                repo = repo,
                                accountId = accountId,
                                displayName = state.name,
                                onOpenChat = { chatMode = it },
                                openIsland = { tab = 3 },
                                onConfirmTask = { confirmTask(it) },
                                dataSource = source
                            )
                            1 -> ExploreScreen(repo,"$source-$accountId",residentTarget){residentTarget=null}
                            2 -> DiaryScreen("$source-$accountId",repo, journalTarget, onConsumed = { journalTarget = null }, onOpenChat = { chatMode = it })
                            3 -> IslandScreen(repo, accountId, false, {tab=0}, {chatMode=it}, {residentTarget=it;tab=1})
                            4 -> ProfileScreen(
                                accountName = state.name,
                                localProfile = container.store.welcomeProfile(source, accountId),
                                onOpenReport = { period, scope -> reportPeriod = period; reportScope = scope },
                                onOpenSourceSwitch = { showSourceSwitch = true },
                                dataSource = source,
                                accountId = accountId,
                                repo = repo,
                                onSignOut = { start { container.signOutApi() } },
                                onResetDemo = { start { container.resetDemo() } }
                            )
                        }
                    }
                }
            }
        }
    }

    if (showSourceSwitch) {
        SourceSwitchDialog(
            current = source,
            currentUrl = container.store.apiBaseUrl,
            onDismiss = { showSourceSwitch = false },
            onSwitch = { next, url ->
                scope.launch {
                    if (next == DataSource.API) container.setApiBaseUrl(url)
                    container.switchDataSource(next)
                    showSourceSwitch = false
                    toast = if (next == DataSource.API) "已切到真实服务 $url，需要重新建立会话" else "已切到免后端 Demo"
                }
            }
        )
    }
}

@Composable
private fun SourceSwitchDialog(
    current: DataSource,
    currentUrl: String,
    onDismiss: () -> Unit,
    onSwitch: (DataSource, String) -> Unit
) {
    var url by remember { mutableStateOf(currentUrl) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("数据源与服务地址") },
        text = {
            Column {
                Text("当前：${if (current == DataSource.API) currentUrl else "免后端 Demo"}",
                    fontSize = 13.sp, color = MutedInk)
                Spacer(Modifier.height(8.dp))
                Text("切换到真实服务会清空该源的认证态并要求重新建立会话；Demo 的本地进度与真实服务数据互不覆盖。",
                    fontSize = 12.sp, color = MutedInk)
                Spacer(Modifier.height(12.dp))
                OutlinedTextField(value = url, onValueChange = { url = it },
                    label = { Text("业务服务地址（模拟器 10.0.2.2:8000）") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                Spacer(Modifier.height(6.dp))
                Text("USB 真机调试使用 adb reverse 和 http://127.0.0.1:8000。", fontSize = 11.sp, color = MutedInk)
            }
        },
        confirmButton = {
            TextButton(onClick = { onSwitch(DataSource.API, url) }) { Text("切到真实服务") }
        },
        dismissButton = {
            Row {
                TextButton(onClick = { onSwitch(DataSource.DEMO, url) }) { Text("切到 Demo") }
                TextButton(onClick = onDismiss) { Text("取消") }
            }
        }
    )
}

private data class NavItem(val label: String, val icon: ImageVector)
