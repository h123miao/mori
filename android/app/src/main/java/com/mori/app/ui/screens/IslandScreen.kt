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
fun AnimalArt(id:String, modifier:Modifier=Modifier, emoji:String="✦"){
    val index="01 04 09 12 02 05 10 13 06 08 14 15 03 07 11 16".split(" ").indexOf(id)
    if(index<0){
        Box(modifier,contentAlignment=Alignment.Center){Text(emoji,fontSize=28.sp)}
        return
    }
    val sprites=ImageBitmap.imageResource(R.drawable.residents)
    Canvas(modifier) {
        val side=sprites.width/4
        drawImage(sprites,IntOffset(index%4*side,index/4*side),IntSize(side,side),
            dstSize=IntSize(size.width.toInt(),size.height.toInt()),filterQuality=FilterQuality.Medium)
    }
}

@Composable
fun ChoosePair(repo:MoriRepository,done:()->Unit){
    Column(Modifier.fillMaxSize().background(Cream).safeDrawingPadding().verticalScroll(rememberScrollState()).padding(20.dp)){
        Text("森屿岛    /    MORI ISLAND",color=MintText,fontSize=13.sp)
        Spacer(Modifier.height(12.dp))
        AnimalCompanionSection(repo,done)
    }
}

@Composable
internal fun Tag(text:String,active:Boolean=false, tap:()->Unit){
    Text(text,color=if(active)Color.White else DeepGreen,fontSize=13.sp,fontWeight=FontWeight.SemiBold,
        modifier=Modifier.clip(CircleShape).background(if(active)DeepGreen else CreamCard)
            .border(1.dp,LineColor,CircleShape).clickable(onClick=tap).padding(horizontal=13.dp,vertical=9.dp))
}

@Composable
internal fun Block(title:String,body:@Composable ColumnScope.()->Unit){
    Column(Modifier.fillMaxWidth().padding(vertical=5.dp).clip(RoundedCornerShape(20.dp)).background(CreamCard)
        .padding(16.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
        Text(title,fontSize=17.sp,color=DeepGreen,fontWeight=FontWeight.Bold)
        body()
    }
}

@Composable
fun IslandScreen(repo:MoriRepository, accountId:String, watch:Boolean, exit:()->Unit,
                 chat:(String)->Unit, explore:(String)->Unit){
    var day by remember { mutableStateOf(Clock.today()) }
    var live by remember { mutableStateOf(true) }
    var time by remember { mutableStateOf(Clock.nowTime()) }
    var snapshot by remember { mutableStateOf<Island?>(null) }
    var members by remember { mutableStateOf<Map<String,AnimalOption>>(emptyMap()) }
    var buddies by remember { mutableStateOf<List<Buddy>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var region by remember { mutableStateOf<Int?>(null) }
    var profile by remember { mutableStateOf<String?>(null) }
    var focus by remember { mutableStateOf<Visit?>(null) }
    var enlarged by remember { mutableStateOf(false) }
    var filter by remember { mutableStateOf("全部") }
    var who by remember { mutableStateOf<String?>(null) }
    var progress by remember { mutableFloatStateOf(1f) }
    var replayKey by remember { mutableIntStateOf(0) }
    var replayTime by remember { mutableStateOf<String?>(null) }
    var reading by remember { mutableStateOf<String?>(null) }
    val rootScroll=rememberScrollState()
    val ctx=LocalContext.current
    val prefs=remember(accountId){ctx.getSharedPreferences("island-${repo.javaClass.simpleName}-$accountId",0)}
    LaunchedEffect(repo,reload,day) {
        error=null
        val animals=repo.listAnimals()
        val pair=repo.getCompanions()
        if(animals is ServiceResult.Err || pair is ServiceResult.Err){
            error="岛民信息获取失败，请检查服务连接"
            return@LaunchedEffect
        }
        buddies=pair.getOrNull().orEmpty().sortedBy{it.role}
        val ids=buddies.mapNotNull{it.animalId}
        if(ids.size!=2){error="请先在「我的」选择两位搭子";return@LaunchedEffect}
        members=(animals.getOrNull().orEmpty()+buddies.map{it.asResident()}).associateBy{it.id}
        while(true){
            time=Clock.nowTime()
            if(live && day!=Clock.today()){day=Clock.today();return@LaunchedEffect}
            if(repo is ApiRepository){
                when(val data=repo.island(day)){
                    is ServiceResult.Ok->{
                        val fresh=data.data
                        val extra=fresh.names.filterKeys{it !in members}.mapValues{(id,n)->
                            AnimalOption(id,"✦","自定义居民",n,"","曾在这里留下足迹",districts[fresh.locations[id] ?: 4],"","","","")
                        }
                        members=members+extra
                        snapshot=fresh
                        replayTime?.let{at ->
                            fresh.events.firstOrNull{it.time==at && it.lines.isNotEmpty()}?.let{v->focus=v;region=v.region}
                            replayTime=null
                        }
                        error=null
                    }
                    is ServiceResult.Err->error="小家同步失败 · ${data.message}"
                }
            } else {
                snapshot=previewIsland(day,if(live) time else "23:59",ids,members,
                    repo.getTasks().getOrNull().orEmpty(),repo.getJournalMonth(day.take(7)).getOrNull()?.entries.orEmpty())
            }
            delay(15000)
        }
    }
    fun back(){
        when {
            reading!=null -> reading=null
            profile!=null -> profile=null
            region!=null -> {region=null; focus=null}
            enlarged -> enlarged=false
            else -> exit()
        }
    }
    BackHandler { back() }
    val data=snapshot?.takeIf { it.date==day }
    val ids=data?.pair?.takeIf{it.size==2} ?: buddies.mapNotNull{it.animalId}
    val names=ids.map{data?.names?.get(it) ?: members[it]?.nameCn.orEmpty()}
    fun locate(id:String){profile=null;focus=null;region=data?.locations?.get(id) ?: (islandIds.indexOf(id).coerceAtLeast(0)/4)}
    fun open(v:Visit){profile=null;reading=null;region=v.region;focus=v;replayKey++}
    fun changeDate(d:String){
        if(d<=Clock.today()){who=null;day=d; live=d==Clock.today();progress=1f;focus=null;region=null;profile=null}
    }
    Column(Modifier.fillMaxSize().background(Cream).then(if(watch) Modifier.safeDrawingPadding() else Modifier)){
        error?.let {
            Text(it,color=WarmOrange,modifier=Modifier.padding(12.dp))
            Row {Tag("返回"){exit()};Tag("重新连接"){reload++}}
        }
        if(data==null||ids.size!=2){
            if(error==null) LinearProgressIndicator(Modifier.fillMaxWidth())
            return@Column
        }
        val playback=rememberReplySpeech()
        val list=data.events.filter { (who==null || who in it.actors) && (!watch || it.lines.isNotEmpty() &&
            (filter=="全部" || filter==it.category)) }
        val resident=members[profile]
        if(resident!=null){
            val id=resident.id
            val buddy=buddies.find { it.animalId==id }
            Column(Modifier.verticalScroll(rememberScrollState()).padding(18.dp)){
                Tag("‹  返回"){back()}
                AnimalArt(id,Modifier.align(Alignment.CenterHorizontally).size(128.dp),resident.emoji)
                Block("${resident.nameCn}   ${resident.nameEn}"){
                    val n=islandIds.indexOf(id)
                    Text("${resident.species}   ·   ${resident.identity ?: occupations.getOrNull(n) ?: "新岛民"}")
                    Text(resident.personality)
                    listOfNotNull(resident.traits,resident.props,resident.appearance).filter{it.isNotBlank()}.forEach{Text(it)}
                    Text("住在 ${resident.region} · ${addresses.getOrNull(n) ?: "林间客舍"}")
                    Tag("去找我  ·  ${districts[data.locations[id] ?: 4]}  ›"){locate(id)}
                }
                if(id in islandIds) Tag("居民手册 · 人生之书"){explore(id)}
                if(buddy!=null){
                    Block(if(buddy.role=="physical")"我的生理搭子" else "我的心理搭子"){
                        Row(horizontalArrangement=Arrangement.spacedBy(6.dp)){
                            Tag("聊天",true){chat(buddy.role)}

                            Tag("日记"){reading=data.diaries[id]?.ifBlank{null} ?: "今天还没有写下故事。"}
                            Tag("轨迹"){profile=null;reading=null;region=null;focus=null;who=id;enlarged=true}
                        }
                        reading?.let {Text(it);Tag("收起日记"){reading=null}}
                    }
                }
                val memories=data.events.filter{id in it.actors && it.lines.isNotEmpty()}
                Block("好友与共同回忆  ·  $day"){
                    if(memories.isEmpty()) Text("这一天还没有共同的故事。")
                    memories.flatMap{it.actors}.filter{it!=id}.groupingBy{it}.eachCount().forEach{(other,count)->
                        Tag("${members[other]?.nameCn ?: other}  ·  一起度过 $count 段时光"){profile=other;reading=null}
                    }
                    memories.reversed().forEach { e -> EventRow(e,members){open(e)} }
                }
                val previous=data.memories.filter{id in it.actors}
                if(previous.isNotEmpty()) Block("之前的相遇"){
                    previous.groupingBy{it.actors.first{actor->actor!=id}}.eachCount().forEach{(other,n)->
                        val friend=members[other]?.nameCn ?: "旧友"
                        val stage=when(n){1->"初识"; in 2..4->"渐渐熟悉";else->"老朋友"}
                        Text("$friend · $stage · $n 次相遇",color=MintText)
                    }
                    previous.take(12).forEach { m ->
                        Text("${m.day}  ${m.time}  ${m.title}  ›",Modifier.fillMaxWidth().clickable{
                            reading=null;replayTime=m.time;changeDate(m.day)
                        }.padding(vertical=8.dp),color=Ink)
                    }
                }
            }
        } else if(region!=null){
            val r=region!!
            key(r,focus?.id,replayKey){
                DistrictScene(r,data,members,time,focus,prefs, {back()}, {profile=it}, {open(it)})
            }
        } else {
            val scroll=if(enlarged) rememberScrollState() else rootScroll
            Column(Modifier.verticalScroll(scroll).padding(bottom=20.dp)){
                Row(Modifier.fillMaxWidth().padding(12.dp),verticalAlignment=Alignment.CenterVertically){
                    if(watch||enlarged) Tag("‹"){back()}
                    Text(if(enlarged)"森屿岛" else if(watch)"搭子闲聊" else names.joinToString("和")+"的小家",
                        Modifier.weight(1f),textAlign=androidx.compose.ui.text.style.TextAlign.Center,
                        fontSize=21.sp,color=DeepGreen,fontWeight=FontWeight.Bold)
                    Text(if(live)time else "回看",fontSize=12.sp,color=MutedInk)
                }
                val seen=list.take((progress*list.size).toInt())
                if(!watch||enlarged){
                    IslandMap(data,ids,members,enlarged,seen,progress,{region=it},{enlarged=!enlarged})
                    if(!enlarged){
                        Row(Modifier.padding(horizontal=10.dp),horizontalArrangement=Arrangement.spacedBy(8.dp)){
                            ids.forEachIndexed { i,id ->
                                val bubble=data.events.asReversed().flatMap{it.lines}.firstOrNull{it.actor==id}?.text ?: "来岛上走走吧"
                                Column(Modifier.weight(1f).clickable {locate(id)},horizontalAlignment=Alignment.CenterHorizontally){
                                    Text(bubble,Modifier.clip(RoundedCornerShape(14.dp)).background(CreamCard).padding(9.dp),
                                        fontSize=12.sp,lineHeight=17.sp,maxLines=2,color=Ink)
                                    AnimalArt(id,Modifier.size(88.dp),members[id]?.emoji.orEmpty())
                                    Text(names[i],color=DeepGreen,fontWeight=FontWeight.Bold,fontSize=17.sp)
                                    Text("⌖  "+districts[data.locations[id] ?: 4],fontSize=13.sp,color=MutedInk)
                                }
                            }
                        }
                    } else {
                        Text("拖动回看路线  ·  ${seen.lastOrNull()?.time ?: "起点"}",Modifier.padding(horizontal=16.dp),color=Ink)
                        Slider(value=progress,onValueChange={progress=it},modifier=Modifier.padding(horizontal=18.dp))
                        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceEvenly){
                            ids.forEachIndexed{i,id -> Tag("找${names[i]}"){locate(id)}}
                        }
                        seen.lastOrNull()?.let{EventRow(it,members){open(it)}}
                    }
                }
                Column(Modifier.padding(horizontal=14.dp),verticalArrangement=Arrangement.spacedBy(8.dp)){
                    Row(Modifier.fillMaxWidth().padding(top=12.dp),verticalAlignment=Alignment.CenterVertically){
                        Text(if(watch)"岛上的对话" else "全岛足迹",Modifier.weight(1f),fontSize=19.sp,fontWeight=FontWeight.Bold,color=DeepGreen)
                        if(!enlarged) Tag("▷  轨迹回放"){enlarged=true}
                    }
                    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalAlignment=Alignment.CenterVertically){
                        Tag("‹ 前一天"){changeDate(Clock.previousDay(day))}
                        Text(day,color=Ink)
                        if(!live) Tag("后一天 ›"){changeDate(Clock.nextDay(day))}
                        Tag("今天",live){changeDate(Clock.today())}
                    }
                    if(!watch) IslandEncounters(data,members){open(it)}
                    if(!watch) Text("搭子行程",fontWeight=FontWeight.Bold,color=DeepGreen)
                    if(watch) SpeechControls(playback,false){playback.queue(list.flatMap{it.lines}.map{it.actor to it.text})}
                    if(watch)Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(6.dp)){
                        listOf("全部","关于我","岛上生活","好友来访").forEach { f -> Tag(f,filter==f){filter=f} }
                    }
                    Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(6.dp)){
                        Tag("两位搭子",who==null){who=null}
                        ids.forEachIndexed{i,id->Tag(names[i],who==id){who=id}}
                    }
                    if(!watch && data.celebrations.isNotEmpty())Text(data.celebrations.joinToString("  ·  "),color=DeepGreen,fontSize=13.sp)
                    if(list.isEmpty()) Text(if(filter=="关于我")"只展示你授权分享的内容，私聊不会出现在这里。" else "这段时间还没有足迹。",color=MutedInk)
                    list.asReversed().forEach { v ->
                        EventRow(v,members){open(v)}
                        if(watch && v.lines.isNotEmpty()) Text("朗读这段",color=DeepGreen,modifier=Modifier.clickable {playback.queue(v.lines.map{it.actor to it.text})})
                        if(watch) v.lines.forEach { Text("${members[it.actor]?.nameCn ?: it.actor}  ${it.text}",fontSize=14.sp,color=Ink) }
                    }
                    Text(if(repo is ApiRepository)"岛上故事均为虚构 · 北京时间" else "离线示例 · 北京时间",color=MutedInk,fontSize=12.sp)
                }
            }
        }
    }
}

@Composable
internal fun EventRow(v:Visit,members:Map<String,AnimalOption>,tap:()->Unit){
    // 第 14 轮：两位小动物在某地交流过的足迹，明确标出「碰面」，和单人散步区分开。
    val met=v.actors.size>=2 && v.lines.isNotEmpty()
    Row(Modifier.fillMaxWidth().clickable(onClick=tap).padding(vertical=8.dp,horizontal=6.dp),verticalAlignment=Alignment.CenterVertically){
        Text(v.time,color=MutedInk,fontSize=13.sp)
        AnimalArt(v.actors.firstOrNull().orEmpty(),Modifier.size(40.dp))
        Column(Modifier.weight(1f)){
            Text(v.title,fontWeight=FontWeight.Medium,color=Ink,fontSize=15.sp)
            Text(districts[v.region]+" · "+v.actors.joinToString("、"){members[it]?.nameCn ?: it},color=MutedInk,fontSize=12.sp)
            if(met)Text("✦ 和${members[v.actors[1]]?.nameCn ?: "小伙伴"}碰面了 · ${v.lines.size} 句对话",
                fontSize=11.sp,color=DeepGreen,fontWeight=FontWeight.Bold)
        }
        if(met)Text("✨",fontSize=15.sp,color=WarmOrange)
        Text("›",color=DeepGreen,fontSize=22.sp)
    }
    HorizontalDivider(color=LineColor)
}
