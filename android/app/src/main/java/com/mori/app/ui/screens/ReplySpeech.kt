package com.mori.app.ui.screens

import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import java.util.Locale
import kotlinx.coroutines.launch

internal class ReplySpeech {
    var engine:TextToSpeech?=null
    var ready by mutableStateOf(false)
    var status by mutableStateOf("")
    var playing by mutableStateOf(false)
    var paused by mutableStateOf(false)
    var auto by mutableStateOf(false)
    private val pending=ArrayDeque<Pair<String,String>>()
    private var token=0
    fun queue(lines:List<Pair<String,String>>,replace:Boolean=true) {
        if(replace) stop()
        for((role,text) in lines) {
            text.split(Regex("(?<=[。！？!?\\n])")).filter { it.isNotBlank() }.forEach { sentence->
                sentence.chunked(1000).forEach {pending.add(role to it)}
            }
        }
        if(!playing && !paused) next()
    }
    fun stop() {
        token++;engine?.stop();pending.clear();playing=false;paused=false;status=""
    }
    fun pause() {
        token++;engine?.stop();playing=false;paused=true;status="继续时从当前句开始"
    }
    fun finish(id:String?,failed:Boolean) {
        if(id!=token.toString() || !playing) return
        if(failed) { stop();status="播报失败，请检查普通话语音包";return }
        pending.removeFirstOrNull()
        next()
    }
    fun next() {
        paused=false
        val line=pending.firstOrNull()
        if(line==null) {playing=false;status="";return}
        val t=engine
        if(!ready || t==null || t.setLanguage(Locale.SIMPLIFIED_CHINESE)<0) {
            stop();status="请启用系统普通话语音引擎";return
        }
        val low=line.first=="physical" || line.first=="06"
        t.setPitch(if(low) .9f else 1.08f)
        t.setSpeechRate(if(low) .97f else .92f)
        playing=true;status=""
        if(t.speak(line.second,TextToSpeech.QUEUE_FLUSH,null,(++token).toString())==TextToSpeech.ERROR) {
            stop();status="播报失败，请检查语音引擎"
        }
    }
}

@Composable
internal fun rememberReplySpeech():ReplySpeech {
    val ctx=LocalContext.current
    val scope=rememberCoroutineScope()
    val player=remember {ReplySpeech()}
    DisposableEffect(ctx) {
        val t=TextToSpeech(ctx.applicationContext){ code-> scope.launch {player.ready=code==TextToSpeech.SUCCESS} }
        player.engine=t
        t.setOnUtteranceProgressListener(object:UtteranceProgressListener(){
            override fun onStart(id:String?) {}
            override fun onDone(id:String?) {scope.launch {player.finish(id,false)}}
            @Deprecated("Android callback")
            override fun onError(id:String?) {scope.launch {player.finish(id,true)}}
        })
        onDispose {player.stop();player.engine=null;t.shutdown()}
    }
    return player
}

@Composable
internal fun SpeechControls(player:ReplySpeech, auto:Boolean=true, play:()->Unit) {
    Row {
        TextButton(onClick={when {player.playing->player.pause();player.paused->player.next();else->play()}}){
            Text(if(player.playing)"暂停" else if(player.paused)"继续" else "播放")
        }
        if(player.playing || player.paused) TextButton(onClick={player.stop()}){Text("停止")}
        if(auto) TextButton(onClick={player.auto=!player.auto}){Text(if(player.auto)"自动播报开" else "自动播报关")}
    }
    if(player.status.isNotEmpty()) Text(player.status)
}
