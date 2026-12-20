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
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import com.mori.app.R
import com.mori.app.data.*
import com.mori.app.data.Companion as Buddy
import com.mori.app.ui.theme.*
import kotlinx.coroutines.delay


private val centers=listOf(.21f to .22f,.79f to .22f,.19f to .73f,.8f to .73f,.5f to .48f)
private val backgrounds=listOf(R.drawable.meadow,R.drawable.forest,R.drawable.bay,R.drawable.valley)
private val floors=listOf(
    listOf(.24f to .39f,.77f to .48f,.225f to .715f,.76f to .82f),
    listOf(.265f to .34f,.75f to .45f,.23f to .68f,.76f to .795f),
    listOf(.25f to .43f,.785f to .47f,.23f to .735f,.75f to .81f),
    listOf(.26f to .355f,.74f to .525f,.24f to .71f,.755f to .79f))
private val blooms=listOf("🌻","🍄","🪷","⭐","🌳")
private val growthTitles=listOf("运动 · 向日葵","心情 · 蘑菇","喝水 · 荷花","睡眠 · 星光","森愿树")

// 第 14 轮：轨迹里的「碰面」——一只小动物到达某个地方，并和另一只小动物交流（有对话）。
private data class Encounter(val a:String,val b:String,val region:Int,val visit:Visit){
    /** 两只小动物当时是否都在这个地点：positions 为空（旧数据）时按事件区域判定。 */
    fun atSamePlace():Boolean{
        val p=visit.positions
        if(p.isEmpty())return true
        return (p[a] ?: region)==region && (p[b] ?: region)==region
    }
}

/** 从已揭示的轨迹中找出「到某地 + 和另一只小动物交流」的时刻。
 *  单人散步（actors==1）或没有对话（lines 为空）不算互动，不伪造相遇。 */
private fun encountersOf(route:List<Visit>):List<Encounter> =
    route.filter{it.actors.size>=2 && it.lines.isNotEmpty()}
        .map{v->Encounter(v.actors[0],v.actors[1],v.region,v)}
        .filter{it.atSamePlace()}

/** 两只头像相向靠近、轻碰一下再弹回，让用户一眼看出「他们互动了」。
 *  纯前端动画：只读取真实 Visit，不改数据、不生成虚构相遇。 */
@Composable
private fun EncounterBump(enc:Encounter,members:Map<String,AnimalOption>,size:Dp,label:Boolean=true){
    var touching by remember(enc.visit.id){mutableStateOf(false)}
    LaunchedEffect(enc.visit.id){
        delay(200)
        repeat(2){touching=true;delay(430);touching=false;delay(560)}
    }
    val bump by animateFloatAsState(if(touching)1f else 0f,
        spring(dampingRatio=Spring.DampingRatioMediumBouncy,stiffness=Spring.StiffnessMediumLow),label="bump")
    val gap=size*.62f*(1f-bump)          // 碰上时两只头像贴到一起
    val tilt=9f*bump
    val pop=1f+.1f*bump
    Column(horizontalAlignment=Alignment.CenterHorizontally){
        Box(Modifier.width(size*2.5f).height(size*1.15f),contentAlignment=Alignment.Center){
            AnimalArt(enc.a,Modifier.size(size).offset(x=-gap)
                .graphicsLayer{rotationZ=-tilt;scaleX=pop;scaleY=pop}
                .clip(CircleShape).background(CreamCard).border(1.dp,DeepGreen,CircleShape),
                members[enc.a]?.emoji.orEmpty())
            AnimalArt(enc.b,Modifier.size(size).offset(x=gap)
                .graphicsLayer{rotationZ=tilt;scaleX=pop;scaleY=pop}
                .clip(CircleShape).background(CreamCard).border(1.dp,Color(0xFF43718B),CircleShape),
                members[enc.b]?.emoji.orEmpty())
            if(bump>.6f)Text("✨",fontSize=(size.value*.5f).sp,modifier=Modifier.offset(y=-size*.42f))
        }
        if(label)Text("✦ ${districts[enc.region]} · ${members[enc.a]?.nameCn ?: enc.a}和${members[enc.b]?.nameCn ?: enc.b}碰面了",
            fontSize=11.sp,color=DeepGreen,fontWeight=FontWeight.Bold,
            modifier=Modifier.clip(RoundedCornerShape(9.dp)).background(Cream.copy(.94f))
                .padding(horizontal=8.dp,vertical=3.dp))
    }
}

/**
 * 第 15 轮：把说话气泡贴到 line.actor 的头像旁边，尖角指向头像中心。
 * 位置由 DistrictScene 依据 floors / 底部访客行算出后用 Modifier.offset 传入；
 * 这里只负责气泡本身、尖角方向和把实测尺寸回传给外层做边界收拢。
 * 不新增数据、不改逐句回放节奏（仍为 3400ms/句）。
 */
@Composable
private fun ActorSpeechBubble(name:String,text:String,caption:String,above:Boolean,tail:Dp,width:Dp,
                              onSize:(IntSize)->Unit,modifier:Modifier=Modifier){
    Box(modifier.width(width).wrapContentHeight().onSizeChanged(onSize)){
        // 尖角先画：外半截露出、内半截被气泡底色盖住，形成指向头像的小三角
        Box(Modifier.size(12.dp)
            .align(if(above) Alignment.BottomStart else Alignment.TopStart)
            .offset(x=tail-6.dp,y=if(above)6.dp else (-6).dp)
            .graphicsLayer{rotationZ=45f}
            .background(CreamCard)
            .border(1.5.dp,DeepGreen,RoundedCornerShape(2.dp)))
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(CreamCard)
            .border(1.5.dp,DeepGreen,RoundedCornerShape(16.dp))
            .padding(horizontal=11.dp,vertical=9.dp)){
            Text("$name  说  ·  $caption",fontSize=11.sp,color=MintText)
            Spacer(Modifier.height(3.dp))
            Text(text,color=Ink,fontSize=14.sp,lineHeight=20.sp)
        }
    }
}

@Composable
internal fun IslandMap(data:Island,ids:List<String>,members:Map<String,AnimalOption>,large:Boolean,route:List<Visit>,
                       progress:Float,go:(Int)->Unit,expand:()->Unit){
    var zoom by remember(large){mutableFloatStateOf(1f)}
    var pan by remember(large){mutableStateOf(Offset.Zero)}
    Box(Modifier.fillMaxWidth().aspectRatio(if(large)1.02f else 1.22f).clip(RectangleShape)
        .then(if(!large)Modifier else Modifier.pointerInput(Unit){
            detectTransformGestures { _,delta,factor,_ ->
                zoom=(zoom*factor).coerceIn(1f,3f)
                val x=size.width*(zoom-1)/2
                val y=size.height*(zoom-1)/2
                pan=Offset((pan.x+delta.x).coerceIn(-x,x),(pan.y+delta.y).coerceIn(-y,y))
            }
        })){
        BoxWithConstraints(Modifier.fillMaxSize().graphicsLayer{scaleX=zoom;scaleY=zoom;translationX=pan.x;translationY=pan.y}){
            val w=maxWidth
            val h=maxHeight
            // 第 14 轮：当前回放进度里最近的一次「碰面」，用于头像碰一下与互动提示。
            val meet=encountersOf(route).lastOrNull()
            val meetIds=meet?.let{setOf(it.a,it.b)} ?: emptySet()
            Image(painterResource(R.drawable.island_map),"森屿岛",Modifier.fillMaxSize(),contentScale=ContentScale.FillBounds)
            centers.forEachIndexed { n,(x,y) ->
                Box(Modifier.offset(w*x-w*.17f,h*y-h*.15f).size(w*.34f,h*.34f).clickable{go(n)})
                Text(districts[n],color=Ink,fontSize=13.sp,fontWeight=FontWeight.Bold,
                    modifier=Modifier.offset(w*x-36.dp,h*y+h*.108f).clip(CircleShape).background(Cream.copy(.95f))
                        .border(1.dp,Color(0xFFA5A06A),CircleShape).clickable{go(n)}.padding(horizontal=9.dp,vertical=3.dp))
                if(data.growth[n]>0) Text(blooms[n],fontSize=14.sp,modifier=Modifier.offset(w*x+22.dp,h*y-h*.1f))
            }
            ids.forEachIndexed { i,id ->
                val visits=route.filter{id in it.actors}
                val home=islandIds.indexOf(id).coerceAtLeast(0)/4
                val trail=listOf(home)+visits.map{it.region}
                val target=if(large && progress<1)trail.last() else data.locations[id] ?: home
                val (x,y)=centers[target]
                if(large) Canvas(Modifier.fillMaxSize()){
                    fun point(n:Int)=Offset(size.width*centers[n].first,size.height*centers[n].second+i*6.dp.toPx())
                    trail.zipWithNext().forEach{(a,b)->
                        drawLine(if(i==0)DeepGreen else Color(0xFF43718B),point(a),point(b),2.dp.toPx(),
                            pathEffect=PathEffect.dashPathEffect(floatArrayOf(10f,9f),0f))
                    }
                }
                val ax by animateFloatAsState(x,tween(950),label="x")
                val ay by animateFloatAsState(y,tween(950),label="y")
                AnimalArt(id,Modifier.offset(w*ax+(if(i==0) -35 else 0).dp,h*ay-22.dp)
                    .size(38.dp).clip(CircleShape).background(CreamCard)
                    .border(1.dp,if(id in meetIds) Color(0xFFD98A5B) else if(i==0) DeepGreen else MintText,CircleShape)
                    .clickable{go(target)},members[id]?.emoji.orEmpty())
            }
            // 轨迹走到某地、两只小动物交流时：让它们的头像碰一下，并标出相遇地点与对象。
            if(large && meet!=null){
                val (mx,my)=centers[meet.region]
                Box(Modifier.offset(w*mx-52.dp,h*my-82.dp)
                    .clip(RoundedCornerShape(16.dp)).background(Cream.copy(.93f))
                    .border(1.dp,LineColor,RoundedCornerShape(16.dp)).padding(5.dp)){
                    EncounterBump(meet,members,32.dp)
                }
            }
        }
        Box(Modifier.align(Alignment.BottomEnd).padding(6.dp)){Tag(if(large)"收起" else "放大"){expand()}}
    }
}

@Composable
internal fun DistrictScene(region:Int,data:Island,members:Map<String,AnimalOption>,time:String,focus:Visit?,
                           prefs:android.content.SharedPreferences,back:()->Unit,profile:(String)->Unit,replay:(Visit)->Unit){
    val here=data.events.filter{it.region==region && it.lines.isNotEmpty()}
    val today=data.date==Clock.today()
    val recent=here.lastOrNull()
    val event=focus?.let{f->data.events.find{it.id==f.id}} ?: recent
    val mark="${data.date}-${event?.id}"
    val unseen=remember(mark){!prefs.getBoolean(mark,false)}
    var index by remember(mark){mutableIntStateOf(0)}
    val line=event?.lines?.getOrNull(index)
    val isLive=today && focus==null && event?.time==time
    val show=focus!=null || unseen || isLive
    LaunchedEffect(event?.id,show){
        if(event!=null && show){
            event.lines.forEachIndexed { i,_ ->index=i;delay(3400)}
            prefs.edit().putBoolean(mark,true).apply()
            if(focus==null)index=event.lines.size
        }
    }
    val night=(if(focus!=null) focus.time else time).substringBefore(":").toIntOrNull() !in 6..18
    val tint by animateColorAsState(when(data.weather){
        "雨"->Color(0x364C7187)
        "雾"->Color(0x45F2F0E2)
        "风"->Color(0x22628267)
        "彩虹"->Color(0x25F3BB93)
        "晴"->Color(0x10FFE393)
        else->Color(0x155F7375)
    },tween(2500),label="weather")
    val residents=if(region<4)islandIds.drop(region*4).take(4) else emptyList()
    val active=if(focus!=null || show && line!=null)event else null
    val positions=active?.positions?.takeIf { it.isNotEmpty() } ?: data.locations
    val visitors=positions.filterValues{it==region}.keys-residents.toSet()
    // 第 14 轮：正在看/回放的这段若是一次交流，也让两位当事人头像碰一下。
    val activeEncounter=active?.takeIf{it.actors.size>=2 && it.lines.isNotEmpty()}?.let{
        Encounter(it.actors[0],it.actors[1],it.region,it)
    }
    var weatherOpen by remember{mutableStateOf(false)}
    // 第 15 轮：说话者若不是本区居民，气泡贴到底部访客行对应头像上方。
    // 排序与下方 Row 完全一致（说话者优先），保证尖角指向真实头像。
    val orderedVisitors=visitors.sortedByDescending{it==line?.actor}
    // 气泡实测尺寸：文本长短不固定，先量再定位，避免固定高度把气泡推出场景。
    var bubbleSize by remember{mutableStateOf(IntSize.Zero)}
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())){
        BoxWithConstraints(Modifier.fillMaxWidth().aspectRatio(if(region==4).80f else .49f)){
            val w=maxWidth
            val h=maxHeight
            Image(painterResource(backgrounds.getOrElse(region){R.drawable.wishing_tree}),districts[region],
                Modifier.fillMaxSize(),contentScale=if(region==4)ContentScale.Crop else ContentScale.FillBounds)
            Box(Modifier.fillMaxSize().background(tint))
            if(night)Box(Modifier.fillMaxSize().background(Color(0x40203259)))
            if(data.weather=="雨"||data.weather=="风"){
                val clock=rememberInfiniteTransition(label="weather")
                val phase by clock.animateFloat(0f,1f,infiniteRepeatable(tween(2200,easing=LinearEasing)),label="drift")
                Canvas(Modifier.fillMaxSize()){
                    repeat(45){ n ->
                        val p=Offset(size.width*((n*.163f+if(data.weather=="风")phase else 0f)%1),
                            size.height*((n*.29f+phase)%1))
                        drawLine(Color.White.copy(.62f),p,p+Offset(-6f,if(data.weather=="风")3f else 25f),2f)
                    }
                }
            }
            if(data.weather=="彩虹")Canvas(Modifier.fillMaxSize()){
                listOf(0xFFBA7373,0xFFDAB770,0xFF7AAB88,0xFF8EA3BC).forEachIndexed{i,c->
                    drawArc(Color(c).copy(.6f),180f,180f,false,Offset(size.width*.26f,size.height*.09f+i*10f),
                        androidx.compose.ui.geometry.Size(size.width*.5f,size.width*.28f),style=androidx.compose.ui.graphics.drawscope.Stroke(9f))
                }
            }
            Row(Modifier.fillMaxWidth().padding(10.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.SpaceBetween){
                Tag("‹ 返回"){back()}
                Text(districts[region],color=Ink,fontWeight=FontWeight.Bold,fontSize=21.sp,
                    modifier=Modifier.clip(CircleShape).background(Cream).padding(horizontal=14.dp,vertical=6.dp))
                Tag("${data.weather}  ${focus?.time ?: time}"){weatherOpen=true}
                if(weatherOpen)AlertDialog(onDismissRequest={weatherOpen=false},
                    title={Text("${data.weather} · 北京时间")},
                    text={Text("天气来自${data.source}。你可以在当天手账的「感受」中记录心情，小岛会随之变化。")},
                    confirmButton={TextButton(onClick={weatherOpen=false}){Text("知道了")}})
            }
            if(activeEncounter!=null)Box(Modifier.align(Alignment.BottomStart).padding(start=8.dp,bottom=64.dp)
                .clip(RoundedCornerShape(16.dp)).background(Cream.copy(.9f))
                .border(1.dp,LineColor,RoundedCornerShape(16.dp)).padding(6.dp)){
                EncounterBump(activeEncounter,members,38.dp)
            }
            residents.forEachIndexed { i,id ->
                val a=members[id]
                val (x,y)=floors[region][i]
                val present=(positions[id] ?: region)==region
                val side=w*.255f
                Column(Modifier.offset(w*x-w*.14f,h*y-side).width(w*.28f),horizontalAlignment=Alignment.CenterHorizontally){
                    // 第 15 轮：说话者的头像同时描橘边、轻微放大，和名字标签高亮保持一致
                    val speaking=show && line?.actor==id
                    if(present) AnimalArt(id,Modifier.size(side)
                        .graphicsLayer{val s=if(speaking)1.08f else 1f;scaleX=s;scaleY=s}
                        .clip(CircleShape).background(CreamCard)
                        .border(2.dp,if(speaking)Color(0xFFD98A5B) else LineColor,CircleShape)
                        .clickable{profile(id)}) else Spacer(Modifier.size(side))
                    Tag(a?.nameCn.orEmpty() + if(present)"  ›" else " · 外出",line?.actor==id && show){profile(id)}
                }
            }
            Row(Modifier.align(Alignment.BottomCenter).fillMaxWidth().horizontalScroll(rememberScrollState()).padding(10.dp),
                horizontalArrangement=Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally)){
                orderedVisitors.forEach { id ->
                    val speaking=show && line?.actor==id
                    Column(Modifier.clickable{profile(id)},horizontalAlignment=Alignment.CenterHorizontally){
                        AnimalArt(id,Modifier.size(55.dp)
                            .graphicsLayer{val s=if(speaking)1.08f else 1f;scaleX=s;scaleY=s}
                            .clip(CircleShape).background(CreamCard)
                            .border(2.dp,if(speaking)Color(0xFFD98A5B) else LineColor,CircleShape),
                            members[id]?.emoji.orEmpty())
                        Tag(members[id]?.nameCn ?: id,show && line?.actor==id){profile(id)}
                    }
                }
            }
            if(region==4) repeat((data.growth[4]-1).coerceIn(0,12)){i->
                Text("✦",Modifier.offset(w*(.16f+(i%6)*.125f),h*(.34f+.08f*(i/6)+.025f*(i%2))),color=Color(0xFFFFF3A8),fontSize=21.sp)
            }
            if(region!=4)repeat(data.growth[region].coerceIn(0,5)){i->
                Text(blooms[region],Modifier.offset(w*(.3f+.07f*i),h*.825f),fontSize=17.sp)
            }
            // 第 15 轮：气泡贴到 line.actor 的头像旁（居民用 floors，访客用底部横排），
            // 上下方向按头像在场景的位置决定，并做左右/上下边界收拢；尖角恒指向头像中心。
            if(show && line!=null){
                val actor=line.actor
                // 只有「当时确实在本区」的居民才用 floors 锚点；外出但仍被列为发言人的异常数据
                // 退回底部访客行，不把气泡指到空位上。
                val ri=residents.indexOf(actor).takeIf{it>=0 && (positions[actor] ?: region)==region} ?: -1
                val anchorX:Dp
                val anchorY:Dp
                val avatar:Dp
                val above:Boolean
                if(ri>=0){
                    val (fx,fy)=floors[region][ri]
                    val side=w*.255f
                    anchorX=w*fx                 // 居民列宽 .28w、左偏 .14w → 头像中心恰在 w*fx
                    anchorY=h*fy-side*.5f          // 列顶 h*fy-side，头像中心下移 side*.5f
                    avatar=side
                    above=anchorY>h*.52f         // 下半部 → 气泡在上方
                }else{
                    val vi=orderedVisitors.indexOf(actor).coerceAtLeast(0)
                    anchorX=w*.5f+88.dp*(vi-(orderedVisitors.size-1)/2f)
                    anchorY=h-52.dp
                    avatar=55.dp
                    above=true
                }
                val bubbleW=minOf(206.dp,w*.56f)
                val bubbleH=with(LocalDensity.current){bubbleSize.height.toDp()}
                val left=(anchorX-bubbleW*.5f).coerceIn(8.dp,(w-bubbleW-8.dp).coerceAtLeast(8.dp))
                val wanted=if(above) anchorY-avatar*.5f-bubbleH-12.dp else anchorY+avatar*.5f+12.dp
                val top=wanted.coerceIn(52.dp,(h-bubbleH-8.dp).coerceAtLeast(52.dp))
                val tail=(anchorX-left).coerceIn(18.dp,bubbleW-18.dp)
                val phase=if(isLive)"正在聊" else if(unseen && focus==null)"未读回放" else "回放"
                ActorSpeechBubble(members[actor]?.nameCn ?: actor,line.text,"$phase  ${event?.time.orEmpty()}",
                    above,tail,bubbleW,{bubbleSize=it},Modifier.offset(left,top))
            }
        }
        Column(Modifier.padding(horizontal=16.dp,vertical=10.dp)){
            Text("场景对话   ·   ${here.sumOf{it.lines.size}} 条",fontSize=19.sp,fontWeight=FontWeight.Bold,color=DeepGreen)
            Text("${data.date}   北京时间   ·   天气来自${data.source}",color=MutedInk,fontSize=12.sp)
            if(region==4)Block("森愿树的成长"){
                data.celebrations.forEach{Text(it,color=DeepGreen)}
                Text(when(data.growth[4]){in 0..2 -> "初萌 · 第一片叶"; in 3..9 -> "新枝 · 树荫渐浓"; in 10..29 -> "繁茂 · 星灯初亮"; else -> "星冠 · 满树心愿"},color=MintText)
                growthTitles.forEachIndexed{i,title-> Text("${blooms[i]}  $title    ${data.growth[i]}") }
                Text("每一点改变都留在这里。休息几天，也不会枯萎。",color=MintText)
            }
            if(here.isEmpty())Text("这里暂时很安静。",Modifier.padding(vertical=20.dp))
            here.sortedByDescending{it==focus}.forEach { v->
                Block("${v.time}   ${v.title}"){
                    v.lines.forEach { l ->
                        Row(verticalAlignment=Alignment.CenterVertically){
                            AnimalArt(l.actor,Modifier.size(42.dp).clickable{profile(l.actor)})
                            Text("${members[l.actor]?.nameCn.orEmpty()}   ${l.text}",color=Ink,fontSize=14.sp,lineHeight=21.sp)
                        }
                    }
                    Tag("▷  重看这段"){replay(v)}
                }
            }
        }
    }
}
