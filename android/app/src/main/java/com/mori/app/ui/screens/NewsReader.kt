package com.mori.app.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import com.mori.app.R
import com.mori.app.data.*
import com.mori.app.data.Companion as Buddy
import com.mori.app.ui.theme.*
import kotlinx.coroutines.delay


@Composable
fun HomePair(buddies:List<Buddy>,go:()->Unit,chat:(String)->Unit){
    var active by remember { mutableIntStateOf(0) }
    Box(Modifier.fillMaxWidth().height(155.dp).clip(RoundedCornerShape(24.dp)).background(PaleGreen).clickable{go()}){
        Image(painterResource(R.drawable.island_map),null,Modifier.fillMaxSize(),contentScale=ContentScale.Crop,alpha=.48f)
        Row(Modifier.align(Alignment.BottomStart).padding(10.dp),verticalAlignment=Alignment.Bottom){
            buddies.forEachIndexed{i,b->
                val size by animateDpAsState(if(active==i) 96.dp else 68.dp,label="pick")
                val lift by animateDpAsState(if(active==i)0.dp else 4.dp,label="lift")
                Column(Modifier.offset(y=lift).clickable{if(active==i)chat(b.role) else active=i},
                    horizontalAlignment=Alignment.CenterHorizontally){
                    AnimalArt(b.animalId.orEmpty(),Modifier.size(size),b.animalEmoji ?: "✦")
                    Text(b.name,color=Ink,fontWeight=FontWeight.Bold,fontSize=14.sp)
                }
            }
        }
        Box(Modifier.align(Alignment.TopEnd).padding(10.dp)){Tag("去小家  ›"){go()}}
    }
}

@Composable
fun NewsReader(topic:Topic,back:()->Unit){
    BackHandler{back()}
    val link=topic.url.orEmpty()
    fun allowed(url:String):Boolean {
        val uri=android.net.Uri.parse(url)
        return uri.scheme=="https" && !uri.host.isNullOrEmpty() && uri.userInfo==null
    }
    var web by remember { mutableStateOf<android.webkit.WebView?>(null) }
    var failed by remember { mutableStateOf(false) }
    DisposableEffect(Unit){onDispose{web?.stopLoading();web?.destroy()}}
    Column(Modifier.fillMaxSize().background(Cream).statusBarsPadding()){
        Row(Modifier.padding(12.dp),verticalAlignment=Alignment.CenterVertically){
            Tag("‹ 返回"){back()}
            Text("   "+topic.sourceName,Modifier.weight(1f),color=Ink)
        }
        if(topic.demo || !allowed(link) || failed) Column(Modifier.verticalScroll(rememberScrollState()).padding(16.dp)){
            Block(topic.title){
                Text(topic.summary)
                Text(if(topic.demo)"示例文章" else "原文暂不可用 · 以上为来源摘要",color=MutedInk)
            }
        } else androidx.compose.ui.viewinterop.AndroidView(factory={ctx->
            android.webkit.WebView(ctx).apply {
                web=this
                settings.allowFileAccess=false
                settings.allowContentAccess=false
                settings.javaScriptEnabled=false
                settings.mixedContentMode=android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW
                webViewClient=object:android.webkit.WebViewClient(){
                    override fun shouldOverrideUrlLoading(v:android.webkit.WebView,r:android.webkit.WebResourceRequest)=!allowed(r.url.toString())
                    override fun onReceivedError(v:android.webkit.WebView,r:android.webkit.WebResourceRequest,e:android.webkit.WebResourceError){
                        if(r.isForMainFrame)failed=true
                    }
                }
                loadUrl(link)
            }
        },modifier=Modifier.fillMaxSize())
    }
}
