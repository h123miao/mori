package com.mori.app.ui.screens

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.Send
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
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
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.data.Companion
import com.mori.app.data.Message
import com.mori.app.data.MoriRepository
import com.mori.app.data.PhotoDraft
import com.mori.app.data.ChatImage
import com.mori.app.data.ServiceResult
import com.mori.app.data.VoiceState
import com.mori.app.ui.components.BackTopBar
import com.mori.app.ui.components.DemoBadge
import com.mori.app.ui.media.VoiceRecorder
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
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale
import java.io.File

/**
 * 会话界面。
 * P0 隔离：显式传 accountId，消息只来自 repo.getChat(accountId, mode) 的独立桶。
 * 第二轮：录音→转写确认→发送，回复用系统 TTS 播报；失败保留原文与录音以便重试。
 */
@Composable
fun ChatScreen(
    repo: MoriRepository,
    accountId: String,
    mode: String,
    onBack: () -> Unit,
    onConfirmTask: (String) -> Unit,
    onOpenJournal: (com.mori.app.data.JournalEntry) -> Unit = {},
    onStatus: (String) -> Unit
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var messages by remember { mutableStateOf<List<Message>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var sending by remember { mutableStateOf(false) }
    var input by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var voice by remember { mutableStateOf(VoiceState()) }
    var photo by remember { mutableStateOf(PhotoDraft()) }
    var photoBitmap by remember { mutableStateOf<Bitmap?>(null) }
    var shareSummary by remember { mutableStateOf<String?>(null) }
    var shareWearable by remember(accountId, mode) { mutableStateOf(false) }
    var journalAnchor by remember(accountId, mode) { mutableStateOf<String?>(null) }
    var generatingJournal by remember { mutableStateOf(false) }
    var journalError by remember { mutableStateOf<String?>(null) }
    var writingLifeDiary by remember { mutableStateOf(false) }
    // 当前私聊对象的动物档案：对话框标题、气泡名字和顶部档案卡都从这里取
    var cast by remember(accountId,mode){mutableStateOf<List<Companion>>(emptyList())}
    var companion by remember(accountId, mode) { mutableStateOf<Companion?>(null) }
    val listState = rememberLazyListState()

    val isPrivate = mode == "physical" || mode == "psychological"
    val title = when (mode) {
        "physical", "psychological" -> {
            val c = companion
            val roleLabel = if (mode == "physical") "生活搭子" else "心理搭子"
            if (c == null) roleLabel + " · " + (if (mode == "physical") "阿衡" else "小栖")
            else {
                val emoji = c.animalEmoji?.takeIf { it.isNotBlank() }?.let { "$it " } ?: ""
                val en = c.animalEn?.takeIf { it.isNotBlank() }?.let { " $it" } ?: ""
                "$roleLabel · $emoji${c.name}$en"
            }
        }
        "group" -> "三人群聊"
        else -> "看搭子聊天"
    }

    var speechReady by remember { mutableStateOf(false) }
    var utteranceId by remember { mutableStateOf<String?>(null) }
    // 第 06 轮：普通话播报的真实状态码，用于复现/取证第五轮 -7 错误
    var ttsStatus by remember { mutableStateOf("未初始化") }
    val tts = remember {
        TextToSpeech(context) { status ->
            scope.launch {
                speechReady = status == TextToSpeech.SUCCESS
                ttsStatus = if (status == TextToSpeech.SUCCESS) "引擎就绪"
                    else "引擎初始化失败（code=$status）"
            }
        }
    }
    DisposableEffect(tts) {
        fun finish(id: String?, failed: Boolean, code: Int? = null) {
            scope.launch {
                if (id != utteranceId) return@launch
                utteranceId = null
                voice = voice.copy(replyPlaying = false)
                ttsStatus = if (failed) "播报失败（code=$code）" else "播报完成"
                onStatus(if (failed) "普通话播报失败 code=$code（引擎缺中文数据？可换引擎或装语音包）" else "播报完成")
            }
        }
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) {
                scope.launch { if (id == utteranceId) onStatus("正在播报回复") }
            }
            override fun onDone(id: String?) = finish(id, false)
            @Deprecated("Android TTS legacy callback")
            override fun onError(id: String?) = finish(id, true, TextToSpeech.ERROR)
            override fun onError(id: String?, errorCode: Int) = finish(id, true, errorCode)
        })
        onDispose { runCatching { tts.stop() }; runCatching { tts.shutdown() } }
    }

    val recorder = remember { VoiceRecorder(context) }
    DisposableEffect(Unit) { onDispose { recorder.cancel() } }

    // 每次进入用 accountId + mode 重新取独立桶
    LaunchedEffect(accountId, mode, repo) {
        loading = true
        when (val r = repo.getChat(accountId, mode)) {
            is ServiceResult.Ok -> { messages = r.data; error = null }
            is ServiceResult.Err -> error = "会话加载失败：${r.message}"
        }
        if (isPrivate || mode=="group") {
            when (val c = repo.getCompanions()) {
                is ServiceResult.Ok -> { cast=c.data; companion = c.data.firstOrNull { it.role == mode } }
                is ServiceResult.Err -> Unit  // 档案读取失败不挡住对话，标题走兜底名
            }
        }
        loading = false
    }

    suspend fun dispatch(text: String, image: ChatImage? = null): Boolean {
        if (text.isBlank() || sending) return false
        sending = true
        val before = messages
        // 乐观更新：只追加到当前会话的本地视图
        messages = messages + Message(
            "local-${System.currentTimeMillis()}", "user", text, "刚刚",
            conversationKey = "$accountId|$mode"
        )
        val result = repo.sendTurn(accountId, mode, text, null, image, shareWearable = shareWearable)
        when (val r = result) {
            is ServiceResult.Ok -> {
                messages = r.data
                error = null
                shareWearable = false
                r.notice?.let(onStatus)
                if (isPrivate && r.journalAnchorId != null) {
                    journalError = null
                    journalAnchor = r.journalAnchorId
                }
            }
            is ServiceResult.Err -> {
                messages = before           // 失败回滚，不留下未送达的气泡
                if (image == null) input = text
                error = "发送失败：${r.message}"
                onStatus("发送失败：${r.message}")
            }
        }
        sending = false
        return result is ServiceResult.Ok
    }

    suspend fun writeLifeDiary() {
        if (!isPrivate || writingLifeDiary) return
        writingLifeDiary = true
        onStatus("正在写今天的森屿岛日记…")
        when (val r = repo.writeLifeDiary(accountId, mode)) {
            is ServiceResult.Ok -> {
                messages = r.data
                error = null
                when (val c = repo.getCompanions()) {
                    is ServiceResult.Ok -> { cast=c.data; companion = c.data.firstOrNull { it.role == mode } }
                    is ServiceResult.Err -> Unit
                }
                onStatus(r.notice ?: "森屿岛日记已写入对话框")
            }
            is ServiceResult.Err -> {
                error = "森屿岛日记生成失败：${r.message}"
                onStatus(error!!)
            }
        }
        writingLifeDiary = false
    }

    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        voice = if (granted) {
            voice.copy(permissionState = "granted", error = null)
        } else {
            voice.copy(permissionState = "denied", recording = false,
                error = "麦克风权限被拒绝，可在系统设置开启后重试")
        }
    }

    val pickPhoto = rememberLauncherForActivityResult(
        ActivityResultContracts.PickVisualMedia()
    ) { uri: Uri? ->
        if (uri != null) photo = photo.copy(uri = uri.toString(), ready = false, analysis = null, error = null)
    }

    LaunchedEffect(photo.uri) {
        photoBitmap = if (photo.uri.isBlank()) null else withContext(Dispatchers.IO) {
            loadScaledBitmap(context, Uri.parse(photo.uri))
        }
    }

    /** R9-04：选图后先分析食材候选，份量留给用户补充；text 传入已补的份量/食材。 */
    fun analyzePhoto(extraText: String? = null) {
        val bitmap = photoBitmap ?: run {
            photo = photo.copy(error = "无法读取照片，请重新选择")
            return
        }
        scope.launch {
            photo = photo.copy(analyzing = true, error = null)
            val image = withContext(Dispatchers.IO) {
                val bytes = java.io.ByteArrayOutputStream().use { stream ->
                    bitmap.compress(Bitmap.CompressFormat.JPEG, 82, stream)
                    stream.toByteArray()
                }
                bytes.takeIf { it.isNotEmpty() && it.size <= 2 * 1024 * 1024 }?.let {
                    ChatImage(android.util.Base64.encodeToString(it, android.util.Base64.NO_WRAP), "image/jpeg")
                }
            }
            if (image == null) {
                photo = photo.copy(analyzing = false, error = "照片无法压缩，请重新选择")
                return@launch
            }
            when (val r = repo.analyzeMeal(image, extraText, "physical")) {
                is ServiceResult.Ok -> photo = photo.copy(analyzing = false, analysis = r.data, error = null)
                is ServiceResult.Err -> photo = photo.copy(
                    analyzing = false, analysis = null,
                    error = "食材分析失败：${r.message}（可手动填写份量后重试）"
                )
            }
        }
    }

    // 选图并解码后自动请求食材候选（R9-04：先候选、后份量）
    LaunchedEffect(photoBitmap, photo.uri) {
        if (photo.uri.isNotBlank() && photoBitmap != null && photo.analysis == null && !photo.analyzing) {
            analyzePhoto(null)
        }
    }

    fun startRecording() {
        val granted = context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        if (!granted) {
            voice = voice.copy(permissionState = "denied", error = null)
            permissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
            return
        }
        recorder.start()
            .onSuccess {
                voice.lastAudioPath?.let { File(it).delete() }
                voice = voice.copy(recording = true, permissionState = "granted",
                    transcript = "", error = null, transcribing = false, lastAudioPath = null)
                onStatus("开始录音（真实麦克风）")
            }
            .onFailure { e ->
                voice = voice.copy(recording = false, error = "无法开始录音：${e.javaClass.simpleName}")
            }
    }

    fun stopAndTranscribe() {
        val file = recorder.stop()
        if (file == null) {
            voice = voice.copy(recording = false, error = "录音过短或失败，请重试")
            return
        }
        voice = voice.copy(recording = false, transcribing = true, lastAudioPath = file.absolutePath, error = null)
        scope.launch {
            when (val r = repo.transcribeVoice(file.absolutePath)) {
                is ServiceResult.Ok -> {
                    voice = voice.copy(
                        transcribing = false, transcript = r.data.text,
                        transcriptId = r.data.id, error = null
                    )
                    onStatus("转写完成，请编辑确认后发送")
                }
                is ServiceResult.Err -> voice = voice.copy(
                    transcribing = false, transcript = "", transcriptId = null,
                    error = "转写失败：${r.message}（录音已保留，可重试）"
                )
            }
        }
    }

    fun retryTranscribe() {
        val path = voice.lastAudioPath ?: return
        voice = voice.copy(transcribing = true, error = null)
        scope.launch {
            when (val r = repo.transcribeVoice(path)) {
                is ServiceResult.Ok -> voice = voice.copy(
                    transcribing = false, transcript = r.data.text,
                    transcriptId = r.data.id, error = null
                )
                is ServiceResult.Err -> voice = voice.copy(transcribing = false, error = "转写失败：${r.message}")
            }
        }
    }

    fun speakReply() {
        if (voice.replyPlaying) {
            utteranceId = null
            tts.stop()
            voice = voice.copy(replyPlaying = false)
            return
        }
        if (!speechReady) {
            ttsStatus = "引擎未就绪（code 见初始化）"
            onStatus("普通话播报引擎未就绪：$ttsStatus")
            return
        }
        // setLanguage 返回 LANG_MISSING_DATA(-2) 或 LANG_NOT_SUPPORTED(-1) 时，普通话不可用。
        // 记录具体返回码，作为第五轮 -7 类错误的复现证据。
        val langResult = tts.setLanguage(Locale.SIMPLIFIED_CHINESE)
        if (langResult < TextToSpeech.LANG_AVAILABLE) {
            ttsStatus = when (langResult) {
                TextToSpeech.LANG_MISSING_DATA -> "普通话数据缺失（LANG_MISSING_DATA=-2）"
                TextToSpeech.LANG_NOT_SUPPORTED -> "引擎不支持普通话（LANG_NOT_SUPPORTED=-1）"
                else -> "普通话不可用（code=$langResult）"
            }
            onStatus("普通话播报不可用：$ttsStatus · 请在系统设置安装中文语音数据或更换引擎")
            return
        }
        val reply = messages.lastOrNull { it.speaker != "user" } ?: return
        val id = "mori-${System.currentTimeMillis()}"
        utteranceId = id
        val speakResult = tts.speak(reply.text, TextToSpeech.QUEUE_FLUSH, null, id)
        if (speakResult == TextToSpeech.SUCCESS) {
            voice = voice.copy(replyPlaying = true)
            ttsStatus = "播报中（speak=SUCCESS）"
        } else {
            // speak 返回 ERROR(-1) 时通过 onError(id, code) 拿到引擎真实码（如 -7）并显示
            utteranceId = null
            ttsStatus = "播报启动失败（speak=$speakResult，等待引擎错误码）"
            onStatus("回复播报未能启动（speak=$speakResult）：$ttsStatus")
        }
    }

    journalAnchor?.let { anchor ->
        AlertDialog(
            onDismissRequest = { if (!generatingJournal) journalAnchor = null },
            title = { Text("是否一键生成日记？") },
            text = { Text(journalError ?: "把这次私聊整理成摘要、感受、待办和搭子留言，保存到日记。") },
            confirmButton = {
                TextButton(enabled = !generatingJournal, onClick = {
                    generatingJournal = true
                    scope.launch {
                        try {
                            when (val result = repo.generateJournal(accountId, mode, anchor)) {
                                is ServiceResult.Ok -> {
                                    journalAnchor = null
                                    onOpenJournal(result.data)
                                }
                                is ServiceResult.Err -> journalError = result.message
                            }
                        } finally {
                            generatingJournal = false
                        }
                    }
                }) { Text(if (generatingJournal) "正在生成…" else "一键生成") }
            },
            dismissButton = {
                TextButton(enabled = !generatingJournal, onClick = { journalAnchor = null }) { Text("暂不") }
            }
        )
    }

    Scaffold(
        topBar = {
            BackTopBar(
                title,
                "${if (repo.usesDemoData) "演示会话" else "真实服务"} · ${accountId.take(12)} · 角色虚构",
                onBack
            )
        },
        containerColor = Cream
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).imePadding()) {
            if (mode == "watch") WatchControls(repo, accountId, onStatus) { topic, summary ->
                if (!loading && !sending) {
                    sending = true
                    try {
                        when (val result = repo.sendTurn(accountId, "watch", null, topic, shareSummary = summary != null)) {
                            is ServiceResult.Ok -> { messages = result.data; shareSummary = summary; error = null }
                            is ServiceResult.Err -> error = "对话生成失败：${result.message}"
                        }
                    } finally { sending = false }
                }
            }

            error?.let {
                Box(Modifier.fillMaxWidth().background(WarmOrange.copy(alpha = 0.18f)).padding(12.dp)) {
                    Column {
                        Text("服务状态：$it", fontSize = 12.sp, color = WarmOrange)
                        Text("可重试；不会自动改用演示数据顶替。", fontSize = 10.sp, color = MutedInk)
                    }
                }
            }

            LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                item {
                    Spacer(Modifier.height(8.dp))
                    DemoBadge(
                        if (repo.usesDemoData) "示例数据 · 仅本会话可见"
                        else "真实服务 · Bearer 认证 · 仅本会话"
                    )
                }
                if (loading) item {
                    Row(Modifier.fillMaxWidth().padding(20.dp), horizontalArrangement = Arrangement.Center) {
                        CircularProgressIndicator(Modifier.size(22.dp), color = DeepGreen, strokeWidth = 2.dp)
                    }
                }
                if (isPrivate) item { CompanionAnimalCard(companion, mode) }
                items(messages) { msg -> MessageBubble(msg, cast.find{it.role==msg.speaker} ?: companion) }
                if (sending) item {
                    Text("发送中…", fontSize = 11.sp, color = MutedInk, modifier = Modifier.padding(start = 6.dp))
                }
                if (mode == "physical") item { ReminderCard(onConfirmTask) }
                if (mode == "physical") item {
                    PhotoComposer(
                        photo = photo,
                        bitmap = photoBitmap,
                        onPick = {
                            pickPhoto.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                        },
                        onPortionChange = { photo = photo.copy(portion = it, ready = it.isNotBlank()) },
                        onConfirmPortion = { analyzePhoto("份量：${photo.portion.trim()}") },
                        onDelete = {
                            photo = PhotoDraft()
                            photoBitmap = null
                            onStatus("已删除餐照草稿")
                        },
                        onSend = {
                            val bitmap = photoBitmap
                            val portion = photo.portion.trim()
                            if (portion.isEmpty()) {
                                photo = photo.copy(error = "请先补充份量再发送")
                            } else if (bitmap == null) error = "无法读取照片，请重新选择"
                            else scope.launch {
                                val image = withContext(Dispatchers.IO) {
                                    val bytes = java.io.ByteArrayOutputStream().use { stream ->
                                        bitmap.compress(Bitmap.CompressFormat.JPEG, 82, stream)
                                        stream.toByteArray()
                                    }
                                    bytes.takeIf { it.isNotEmpty() && it.size <= 2 * 1024 * 1024 }?.let {
                                        ChatImage(android.util.Base64.encodeToString(it, android.util.Base64.NO_WRAP), "image/jpeg")
                                    }
                                }
                                if (image == null) error = "照片无法压缩，请重新选择"
                                else if (dispatch("请参考饮食照片。份量：$portion", image)) {
                                    photo = PhotoDraft()
                                    photoBitmap = null
                                }
                            }
                        }
                    )
                }
                if (mode == "watch" && shareSummary != null) {
                    item {
                        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(PaleGreen).padding(14.dp)) {
                            Text("授权共享摘要", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = DeepGreen)
                            Spacer(Modifier.height(6.dp))
                            Text(shareSummary!!, fontSize = 13.sp, color = Ink)
                        }
                    }
                }
                item { Spacer(Modifier.height(8.dp)) }
            }

            if (mode != "watch") {
                if (mode == "physical" && !repo.usesDemoData) {
                    androidx.compose.material3.FilterChip(
                        selected = shareWearable, onClick = { shareWearable = !shareWearable },
                        enabled = !sending, label = { Text("本轮引用已同步步数") },
                        modifier = Modifier.padding(horizontal = 12.dp)
                    )
                }
                if(isPrivate) androidx.compose.material3.FilterChip(
                    selected = false,
                    onClick = { scope.launch { writeLifeDiary() } },
                    enabled = !sending && !writingLifeDiary,
                    label = { Text(if (writingLifeDiary) "正在写日记…" else "写今日森屿岛日记") },
                    modifier = Modifier.padding(horizontal = 12.dp)
                )
                VoiceAndInputBar(
                    input = input,
                    onInputChange = { input = it },
                    voice = voice,
                    sending = sending,
                    onMic = {
                        when {
                            voice.recording -> stopAndTranscribe()
                            voice.transcribing -> onStatus("正在转写…")
                            else -> startRecording()
                        }
                    },
                    onRetryTranscribe = { retryTranscribe() },
                    onSend = {
                        val text = input.trim()
                        if (text.isNotEmpty()) {
                            input = ""
                            scope.launch { dispatch(text) }
                        }
                    },
                    onTranscriptConfirm = { text ->
                        scope.launch {
                            // R9-04：提交修订稿到确认接口（幂等 request_id），服务端只落库一次并生成搭子回复。
                            val edited = text.trim()
                            if (edited.isEmpty()) {
                                voice = voice.copy(error = "修订稿为空，请重新输入或取消")
                                return@launch
                            }
                            sending = true
                            val before = messages
                            val result = repo.confirmVoiceTranscript(
                                accountId, mode, voice.transcriptId,
                                java.util.UUID.randomUUID().toString(), edited
                            )
                            when (val r = result) {
                                is ServiceResult.Ok -> {
                                    messages = r.data
                                    error = null
                                    r.notice?.let(onStatus)
                                    voice.lastAudioPath?.let { File(it).delete() }
                                    voice = voice.copy(transcript = "", transcriptId = null, lastAudioPath = null, error = null)
                                }
                                is ServiceResult.Err -> {
                                    // 失败保留原文与录音，可重试；不回滚用户已输入的修订稿
                                    messages = before
                                    error = "确认失败：${r.message}（修订稿已保留，可重试）"
                                    onStatus(error!!)
                                }
                            }
                            sending = false
                        }
                    },
                    onTranscriptChange = { voice = voice.copy(transcript = it) },
                    onDiscardTranscript = {
                        voice.lastAudioPath?.let { File(it).delete() }
                        voice = voice.copy(transcript = "", transcriptId = null, lastAudioPath = null, error = null)
                        startRecording()
                    },
                    onSpeakReply = { speakReply() },
                    hasReply = messages.any { it.speaker != "user" },
                    ttsStatus = ttsStatus
                )
            } else {
                Text("旁观窗口只显示两位搭子的气泡，可暂停或换主题；摘要来自独立授权。",
                    fontSize = 11.sp, color = MutedInk, modifier = Modifier.fillMaxWidth().padding(16.dp))
            }
        }
    }
}

@Composable
private fun WatchControls(repo: MoriRepository, accountId: String, onStatus: (String) -> Unit,
                          onTurn: suspend (String, String?) -> Unit) {
    val coroutineScope = rememberCoroutineScope()
    var paused by remember { mutableStateOf(false) }
    var topic by remember { mutableStateOf("wellbeing") }
    var working by remember { mutableStateOf(false) }
    LaunchedEffect(accountId, repo) {
        paused = repo.isWatchPaused(accountId)
        topic = repo.getWatchTopic(accountId)
    }
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.clip(RoundedCornerShape(10.dp)).background(if (paused) WarmOrange else DeepGreen)
            .clickable(enabled = !working) {
                coroutineScope.launch {
                    working = true
                    try {
                        when (val result = repo.setWatchPaused(accountId, !paused)) {
                            is ServiceResult.Ok -> { paused = result.data; if (!paused) onTurn(topic, null) }
                            is ServiceResult.Err -> onStatus(result.message)
                        }
                    } finally { working = false }
                }
            }.padding(horizontal = 14.dp, vertical = 8.dp)) {
            Text(if (paused) "继续" else "暂停", fontSize = 12.sp, color = Color.White)
        }
        Box(Modifier.clip(RoundedCornerShape(10.dp)).background(PaleGreen)
            .clickable(enabled = !working && !paused) {
                coroutineScope.launch {
                    val next = when (topic) { "wellbeing" -> "news"; "news" -> "fiction"; else -> "wellbeing" }
                    working = true
                    try {
                        repo.setWatchTopic(accountId, next); topic = next
                        onTurn(next, null)
                    } finally { working = false }
                }
            }.padding(horizontal = 14.dp, vertical = 8.dp)) {
            Text("换主题：$topic", fontSize = 12.sp, color = DeepGreen)
        }
        Box(Modifier.clip(RoundedCornerShape(10.dp)).background(CreamCard)
            .border(1.dp, LineColor, RoundedCornerShape(10.dp))
            .clickable(enabled = !working && !paused) {
                coroutineScope.launch {
                    when (val r = repo.shareWatchSummary(accountId)) {
                        is ServiceResult.Ok -> if (r.data.isBlank()) onStatus("暂无授权给旁观会话的摘要")
                            else onTurn(topic, r.data)
                        is ServiceResult.Err -> onStatus("摘要失败：${r.message}")
                    }
                }
            }.padding(horizontal = 14.dp, vertical = 8.dp)) {
            Text("分享摘要", fontSize = 12.sp, color = MutedInk)
        }
    }
    Text("生成一轮对话", fontSize = 12.sp, color = DeepGreen,
        modifier = Modifier.padding(start = 16.dp).clickable(enabled = !working && !paused) {
            working = true
            coroutineScope.launch {
                try { onTurn(topic, null) } finally { working = false }
            }
        }.padding(horizontal = 8.dp, vertical = 7.dp))
}

@Composable
private fun MessageBubble(msg: Message, companion: Companion? = null) {
    val isUser = msg.speaker == "user"
    val bubbleColor = when (msg.speaker) { "user" -> DeepGreen; "physical" -> PaleGreen; else -> PaleOrange }
    val textColor = if (isUser) Color.White else Ink
    val speaker = if (isUser) "我" else companion?.takeIf { it.role == msg.speaker }?.let { c ->
        val emoji = c.animalEmoji?.takeIf { it.isNotBlank() }?.let { "$it " } ?: ""
        val en = c.animalEn?.takeIf { it.isNotBlank() }?.let { " · $it" } ?: ""
        "$emoji${c.name}$en"
    } ?: if (msg.speaker == "physical") "阿衡" else "小栖"
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start) {
        Column {
            Text(speaker,
                fontSize = 11.sp, color = MutedInk, modifier = Modifier.padding(start = 4.dp, bottom = 3.dp))
            Box(Modifier.widthIn(max = 280.dp).clip(RoundedCornerShape(14.dp))
                .background(bubbleColor).padding(12.dp)) {
                Text(msg.text, fontSize = 14.sp, color = textColor)
            }
            // 私聊不提供转发入口；只有旁观摘要走独立授权
        }
    }
}

/**
 * 对话框顶部的动物档案卡：把「选择两只动物 + 森屿岛四区」的结果直接摆在对话里。
 * 未选择动物时给出明确入口提示；选择后展示物种、性格、地区、生长日和当前年龄。
 */
@Composable
private fun CompanionAnimalCard(companion: Companion?, mode: String) {
    val roleLabel = if (mode == "physical") "生活搭子" else "心理搭子"
    val c = companion ?: return
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(14.dp)) {
        if (c.animalId == null) {
            Text("$roleLabel · ${c.name}", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = Ink)
            Spacer(Modifier.height(4.dp))
            Text("还没有选择森屿岛动物搭子。到「我的 → 选择你的动物搭子 · 森屿岛」选两只后，这里会显示动物身份、所在地区和按天长大的日记。",
                fontSize = 11.sp, color = MutedInk)
            return@Column
        }
        val emoji = c.animalEmoji?.takeIf { it.isNotBlank() } ?: "🐾"
        val en = c.animalEn?.takeIf { it.isNotBlank() }?.let { "（$it）" } ?: ""
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(emoji, fontSize = 24.sp)
            Spacer(Modifier.width(10.dp))
            Column {
                Text("$roleLabel · ${c.name}$en", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Ink)
                val trait = listOfNotNull(
                    c.animalSpecies?.takeIf { it.isNotBlank() },
                    c.animalPersonality?.takeIf { it.isNotBlank() }
                ).joinToString(" · ")
                if (trait.isNotBlank()) Text(trait, fontSize = 11.sp, color = MutedInk)
            }
        }
        Spacer(Modifier.height(8.dp))
        val region = c.islandRegion?.takeIf { it.isNotBlank() } ?: "森屿岛"
        val fn = c.islandRegionFunction?.takeIf { it.isNotBlank() } ?: "陪伴"
        Text("森屿岛 $region · $fn", fontSize = 12.sp, color = DeepGreen)
        Spacer(Modifier.height(4.dp))
        val born = c.bornOn?.takeIf { it.isNotBlank() }?.let { "自 $it 起" } ?: "自选择日起"
        Text("第 ${c.lifeDay} 天 · ${c.age} 岁 · ${born}按天长大", fontSize = 11.sp, color = MutedInk)
        Spacer(Modifier.height(4.dp))
        Text("点下方「写今日森屿岛日记」，当天的小事会写进这个对话框。", fontSize = 11.sp, color = MintText)
    }
}

@Composable
private fun ReminderCard(onConfirmTask: (String) -> Unit) {
    var showBasis by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(32.dp).clip(CircleShape).background(PaleGreen), contentAlignment = Alignment.Center) {
                Text("↩", color = DeepGreen, fontSize = 16.sp)
            }
            Spacer(Modifier.width(10.dp))
            Text("晚饭后的散步完成了吗？", fontSize = 14.sp, fontWeight = FontWeight.Medium, color = Ink)
        }
        Spacer(Modifier.height(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(Modifier.clip(RoundedCornerShape(10.dp)).background(DeepGreen)
                .clickable { onConfirmTask("t-walk-01") }.padding(horizontal = 18.dp, vertical = 9.dp)) {
                Text("✓ 已完成", fontSize = 12.sp, color = Color.White)
            }
            Box(Modifier.clip(RoundedCornerShape(10.dp)).background(CreamCard)
                .border(1.dp, LineColor, RoundedCornerShape(10.dp))
                .clickable { }.padding(horizontal = 18.dp, vertical = 9.dp)) {
                Text("今天没做", fontSize = 12.sp, color = MutedInk)
            }
        }
        Spacer(Modifier.height(10.dp))
        Text("点看依据", fontSize = 11.sp, color = MintText,
            modifier = Modifier.clickable { showBasis = !showBasis })
        if (showBasis) {
            Spacer(Modifier.height(6.dp))
            Text("来源：手表记录 24 分钟步行 + 与生理搭子的聊天；任务 ID t-walk-01。确认只记一次，次日回顾出现一次。",
                fontSize = 11.sp, color = MutedInk)
        }
    }
}

@Composable
private fun PhotoComposer(
    photo: PhotoDraft,
    bitmap: Bitmap?,
    onPick: () -> Unit,
    onPortionChange: (String) -> Unit,
    onConfirmPortion: () -> Unit,
    onDelete: () -> Unit,
    onSend: () -> Unit
) {
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(14.dp)).padding(16.dp)) {
        Text("饮食照片", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = Ink)
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(if (photo.uri.isBlank()) "📷 从相册选择照片" else "重新选择照片", fontSize = 12.sp, color = DeepGreen,
                modifier = Modifier.clickable { onPick() })
            if (photo.uri.isNotBlank()) {
                Text("删图", fontSize = 12.sp, color = WarmOrange, modifier = Modifier.clickable { onDelete() })
            }
        }
        if (photo.uri.isNotBlank()) {
            Spacer(Modifier.height(8.dp))
            if (bitmap != null) {
                Image(bitmap = bitmap.asImageBitmap(), contentDescription = "饮食照片预览",
                    modifier = Modifier.fillMaxWidth().height(150.dp).clip(RoundedCornerShape(10.dp)),
                    contentScale = ContentScale.Crop)
            } else {
                Box(Modifier.fillMaxWidth().height(90.dp).clip(RoundedCornerShape(10.dp)).background(PaleGreen),
                    contentAlignment = Alignment.Center) { Text("正在读取照片…", fontSize = 12.sp, color = DeepGreen) }
            }
            Spacer(Modifier.height(8.dp))
            // R9-04：先显示食材候选（标注来源/示例）
            val a = photo.analysis
            if (photo.analyzing) {
                Text("正在识别食材候选…", fontSize = 11.sp, color = MutedInk)
            } else if (a != null) {
                Text("食材候选${if (a.example) "（示例）" else "（${a.modeUsed} 识别）"}：",
                    fontSize = 12.sp, fontWeight = FontWeight.Medium, color = DeepGreen)
                Spacer(Modifier.height(4.dp))
                Text(if (a.ingredients.isEmpty()) "未识别到食材，请手动填写" else a.ingredients.joinToString("、"),
                    fontSize = 11.sp, color = Ink)
                Spacer(Modifier.height(4.dp))
                Text(a.note, fontSize = 10.sp, color = MutedInk)
                // 补份量后才给可解释范围
                if (a.portionKnown && !a.estimateRangeKcal.isNullOrBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Text("估算范围：${a.estimateRangeKcal} · 依据：${a.note}", fontSize = 11.sp, color = DeepGreen)
                }
            }
            photo.error?.let {
                Spacer(Modifier.height(4.dp))
                Text(it, fontSize = 11.sp, color = WarmOrange)
            }
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(value = photo.portion, onValueChange = onPortionChange,
                label = { Text("补份量（如：一碗米饭 / 200g）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Box(Modifier.clip(RoundedCornerShape(10.dp)).background(PaleGreen)
                    .border(1.dp, LineColor, RoundedCornerShape(10.dp))
                    .clickable(enabled = photo.portion.isNotBlank()) { onConfirmPortion() }
                    .padding(horizontal = 12.dp, vertical = 8.dp)) {
                    Text("确认份量看范围", fontSize = 11.sp, color = DeepGreen)
                }
                Box(Modifier.clip(RoundedCornerShape(10.dp))
                    .background(if (photo.ready) DeepGreen else LineColor)
                    .clickable(enabled = photo.ready) { onSend() }
                    .padding(horizontal = 16.dp, vertical = 8.dp)) {
                    Text("确认份量后发送", fontSize = 11.sp, color = Color.White)
                }
            }
        }
    }
}

@Composable
private fun VoiceAndInputBar(
    input: String,
    onInputChange: (String) -> Unit,
    voice: VoiceState,
    sending: Boolean,
    onMic: () -> Unit,
    onRetryTranscribe: () -> Unit,
    onSend: () -> Unit,
    onTranscriptConfirm: (String) -> Unit,
    onTranscriptChange: (String) -> Unit,
    onDiscardTranscript: () -> Unit,
    onSpeakReply: () -> Unit,
    hasReply: Boolean,
    ttsStatus: String = ""
) {
    Column(Modifier.fillMaxWidth().background(CreamCard)
        .border(1.dp, LineColor, RoundedCornerShape(topStart = 16.dp, topEnd = 16.dp))
        .padding(horizontal = 12.dp, vertical = 10.dp)) {

        val hasDraft = voice.lastAudioPath != null && voice.error == null &&
            !voice.recording && !voice.transcribing
        if (voice.recording || voice.transcribing || hasDraft || voice.error != null) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    when {
                        voice.recording -> "● 录制中…点击停止"
                        voice.transcribing -> "转写中…"
                        else -> "听写结果："
                    },
                    fontSize = 12.sp, color = WarmOrange
                )
            }
            if (hasDraft) {
                OutlinedTextField(
                    value = voice.transcript, onValueChange = onTranscriptChange,
                    label = { Text("转写草稿") }, modifier = Modifier.fillMaxWidth(),
                    enabled = !sending, maxLines = 3,
                )
                Spacer(Modifier.height(6.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Box(Modifier.clip(RoundedCornerShape(9.dp)).background(DeepGreen)
                        .clickable(enabled = !sending && voice.transcript.isNotBlank()) {
                            onTranscriptConfirm(voice.transcript)
                        }
                        .padding(horizontal = 14.dp, vertical = 7.dp)) {
                        Text("确认发送", fontSize = 12.sp, color = Color.White)
                    }
                    Box(Modifier.clip(RoundedCornerShape(9.dp)).background(PaleGreen)
                        .clickable(enabled = !sending) { onDiscardTranscript() }
                        .padding(horizontal = 14.dp, vertical = 7.dp)) {
                        Text("重新录制", fontSize = 12.sp, color = DeepGreen)
                    }
                }
            }
            voice.error?.let {
                Spacer(Modifier.height(6.dp))
                Text(it, fontSize = 11.sp, color = WarmOrange)
                if (voice.lastAudioPath != null) {
                    Spacer(Modifier.height(4.dp))
                    Text("重试转写", fontSize = 11.sp, color = DeepGreen,
                        modifier = Modifier.clickable { onRetryTranscribe() })
                }
            }
            Spacer(Modifier.height(8.dp))
        }

        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onMic) {
                if (voice.transcribing) {
                    CircularProgressIndicator(Modifier.size(20.dp), color = DeepGreen, strokeWidth = 2.dp)
                } else {
                    Icon(Icons.Default.Mic, contentDescription = "语音",
                        tint = if (voice.recording) WarmOrange else MutedInk)
                }
            }
            OutlinedTextField(
                value = input, onValueChange = onInputChange,
                modifier = Modifier.weight(1f).height(52.dp),
                placeholder = { Text("说点什么…", fontSize = 13.sp) },
                shape = RoundedCornerShape(14.dp)
            )
            Spacer(Modifier.width(8.dp))
            IconButton(onClick = onSend, enabled = !sending) {
                Icon(Icons.Default.Send, contentDescription = "发送",
                    tint = if (sending) MutedInk else DeepGreen)
            }
        }
        Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("语音先转写供你确认；失败保留录音与原文，可重试。", fontSize = 10.sp, color = MutedInk)
            if (hasReply) {
                Text(if (voice.replyPlaying) "停止播报" else "▶ 播放回复", fontSize = 10.sp, color = DeepGreen,
                    modifier = Modifier.clickable { onSpeakReply() })
            }
        }
        // 第 06 轮：普通话播报状态码取证（复现第五轮 -7）
        if (ttsStatus.isNotBlank() && ttsStatus != "引擎就绪") {
            Spacer(Modifier.height(2.dp))
            Text("播报状态：$ttsStatus", fontSize = 10.sp,
                color = if (ttsStatus.contains("失败") || ttsStatus.contains("不可用") || ttsStatus.contains("缺失")) WarmOrange else MutedInk)
        }
    }
}

/** 从 content:// 读取并按需降采样，避免大图 OOM；在 I/O 线程调用。 */
private fun loadScaledBitmap(context: android.content.Context, uri: Uri): Bitmap? = try {
    val resolver = context.contentResolver
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
    val longestSide = maxOf(bounds.outWidth, bounds.outHeight)
    if (longestSide <= 0) {
        null
    } else {
        var sample = 1
        while (longestSide / sample > 768) sample *= 2
        val options = BitmapFactory.Options().apply { inSampleSize = sample }
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, options) }
    }
} catch (_: Exception) {
    null
}
