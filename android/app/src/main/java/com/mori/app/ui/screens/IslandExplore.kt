package com.mori.app.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mori.app.R
import com.mori.app.data.*
import com.mori.app.ui.theme.*
import kotlinx.coroutines.delay
import org.json.JSONArray
import org.json.JSONObject

@Composable
internal fun ExploreScreen(repo:MoriRepository, owner:String, initial:String?, consumed:()->Unit) {
    val context=LocalContext.current
    val prefs=remember(owner){context.getSharedPreferences("mori-campus-$owner",0)}
    val original=remember {
        val data=JSONArray(context.assets.open("resident_profiles.json").bufferedReader().use{it.readText()})
        List(data.length()){data.getJSONObject(it)}.associateBy { it.getString("id") }
    }
    var revision by remember {mutableIntStateOf(0)}
    val profiles=remember(revision,owner) {
        original.mapValues { (id,defaults) ->
            prefs.getString(id,null)?.let {runCatching{JSONObject(it)}.getOrNull()} ?: defaults
        }
    }
    var current by remember {mutableStateOf(initial?.takeIf{it in profiles})}
    var section by remember {mutableIntStateOf(0)}
    var region by remember {mutableIntStateOf(-1)}
    var pair by remember {mutableStateOf(false)}
    var edit by remember {mutableStateOf(false)}
    var observer by remember {mutableStateOf(false)}
    val root=rememberScrollState()
    LaunchedEffect(Unit){consumed()}
    fun back(){
        when {
            edit->edit=false
            current!=null->current=null
            pair->pair=false
            else->section=0
        }
    }
    BackHandler(edit || current!=null || pair || section!=0) {back()}
    if(pair){ ChoosePair(repo){pair=false};return }
    val id=current
    if(id!=null){
        val profile=profiles.getValue(id)
        if(edit) EditResident(profile,{edit=false}) {changed->
            if(changed==null) prefs.edit().remove(id).apply() else prefs.edit().putString(id,changed.toString()).apply()
            revision++;edit=false
        } else ResidentPage(profile,{back()},{edit=true})
        return
    }
    Column(Modifier.fillMaxSize().background(Cream).padding(horizontal=16.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical=10.dp),verticalAlignment=Alignment.CenterVertically){
            Text("探索",fontWeight=FontWeight.Bold,fontSize=26.sp,color=DeepGreen,modifier=Modifier.weight(1f))
            if(section==0) Tag("选择搭子"){pair=true}
        }
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(9.dp)){
            listOf("居民手册","关系","时光").forEachIndexed { i,name -> Tag(name,section==i){section=i} }
        }
        Spacer(Modifier.height(10.dp))
        if(section==0){
            Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(6.dp)){
                (listOf("全岛 16")+districts.take(4)).forEachIndexed {i,label->Tag(label,region==i-1){region=i-1}}
            }
            Column(Modifier.fillMaxSize().verticalScroll(root).padding(vertical=12.dp),verticalArrangement=Arrangement.spacedBy(10.dp)){
                islandIds.filterIndexed {i,_->region<0||i/4==region}.chunked(2).forEach { row->
                    Row(horizontalArrangement=Arrangement.spacedBy(10.dp)){
                        row.forEach { key ->
                            val p=profiles.getValue(key)
                            val tint=listOf(0xfff5eac7,0xffe1e9d3,0xffdaebe7,0xffe8e2ee)[islandIds.indexOf(key)/4]
                            Column(Modifier.weight(1f).clip(RoundedCornerShape(22.dp)).background(androidx.compose.ui.graphics.Color(tint))
                                .clickable{current=key}.padding(12.dp),horizontalAlignment=Alignment.CenterHorizontally) {
                                Text(p.getString("region"),fontSize=12.sp,color=MutedInk)
                                AnimalArt(key,Modifier.size(96.dp))
                                Text(p.getString("name")+"  "+p.optString("en"),fontWeight=FontWeight.Bold,color=Ink)
                                Text(p.optString("major"),fontSize=13.sp,color=DeepGreen)
                            }
                        }
                    }
                }
            }
        }else key(section){
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(10.dp)){
                Text(if(section==1)"关系手记" else "时光模拟",fontSize=20.sp,fontWeight=FontWeight.Bold,color=Ink)
                Views(observer){observer=it}
                if(!observer) Block("只读观察"){
                    AnimalArt("07",Modifier.size(112.dp).align(Alignment.CenterHorizontally))
                    Text("切换到上帝视角，查看居民相遇时的两本日记和时光预演。")
                    Tag("切换到上帝视角",true){observer=true}
                } else if(section==1) Relations(repo,profiles){current=it}
                else TimeBudget()
            }
        }
    }
}

@Composable
private fun ResidentPage(p:JSONObject,back:()->Unit,edit:()->Unit) {
    val id=p.getString("id")
    val art=listOf(R.drawable.meadow,R.drawable.forest,R.drawable.bay,R.drawable.valley)[islandIds.indexOf(id)/4]
    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(14.dp)){
        Box(Modifier.fillMaxWidth().height(202.dp).clip(RoundedCornerShape(22.dp))){
            Image(painterResource(art),p.optString("region"),Modifier.fillMaxSize(),contentScale=ContentScale.Crop)
            Row(Modifier.fillMaxWidth().padding(10.dp),horizontalArrangement=Arrangement.SpaceBetween){
                Tag("‹ 返回"){back()};Tag("编辑档案"){edit()}
            }
            AnimalArt(id,Modifier.size(130.dp).align(Alignment.BottomCenter))
        }
        Block(p.getString("name")+"  ·  "+p.optString("en")){
            Text("${p.optString("species")}    ${p.optInt("age")} 岁    ${p.optString("gender")}    ${p.optString("grade")}")
            Text("${p.optString("region")}  ·  ${p.optString("major")}",color=DeepGreen)
            Text("家乡  ${p.optString("home")}     生日  ${p.optString("birthday")}")
            Text("随身带着  "+p.optString("item"))
            if(p.optString("change").isNotBlank())Text("想试试  "+p.optString("change"))
        }
        val nodes=p.getJSONArray("nodes")
        Block("人生之书  ·  ${nodes.length()} 段公开经历"){
            repeat(nodes.length()){i->
                val n=nodes.getJSONObject(i)
                Text(n.getString("stage"),fontWeight=FontWeight.Bold,color=DeepGreen)
                Text(n.getString("text"),color=Ink)
                HorizontalDivider(color=LineColor)
            }
            Tag("修改初始档案"){edit()}
        }
    }
}

@Composable
private fun EditResident(p:JSONObject,back:()->Unit,save:(JSONObject?)->Unit) {
    var draft by remember {mutableStateOf(p)}
    Column(Modifier.fillMaxSize().background(Cream).verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement=Arrangement.spacedBy(8.dp)) {
        Row {Tag("‹ 取消"){back()};Text("    初始档案",fontSize=22.sp,color=Ink)}
        Text("保存到当前账号的本机居民手册。搭子选角与模型设定在「我的」管理。",color=MutedInk)
        mapOf("name" to "名字","gender" to "性别","age" to "入学年龄","birthday" to "生日","major" to "专业","change" to "希望尝试的改变").forEach{ (field,label)->
            OutlinedTextField(draft.optString(field),{value->
                val limit=when(field){"age"->3;"name"->8;"change"->80;else->20}
                draft=JSONObject(draft.toString()).put(field,value.take(limit))
            },label={Text(label)},modifier=Modifier.fillMaxWidth())
        }
        val nodes=draft.getJSONArray("nodes")
        repeat(nodes.length()){index->
            val n=nodes.getJSONObject(index)
            OutlinedTextField(n.getString("text"),{value->
                val copy=JSONObject(draft.toString())
                copy.getJSONArray("nodes").getJSONObject(index).put("text",value.take(120))
                draft=copy
            },label={Text(n.getString("stage"))},modifier=Modifier.fillMaxWidth())
        }
        val age=draft.optString("age").toIntOrNull()
        val valid=age!=null && age in 1..120 && draft.optString("name").isNotBlank()
        if(!valid)Text("请填写名字和 1 到 120 岁的入学年龄。")
        Button(enabled=valid,onClick={save(draft)},modifier=Modifier.fillMaxWidth()){Text("保存档案")}
        TextButton(onClick={save(null)}){Text("恢复原始档案")}
    }
}

@Composable
private fun Views(observer:Boolean,change:(Boolean)->Unit) {
    Row(horizontalArrangement=Arrangement.spacedBy(6.dp)){
        Tag("居民视角",!observer){change(false)}
        Tag("上帝视角",observer){change(true)}
    }
}

@Composable
private fun TimeBudget(){
    var days by remember {mutableIntStateOf(7)}
    Image(painterResource(R.drawable.wishing_tree),"森愿树",Modifier.fillMaxWidth().height(170.dp).clip(RoundedCornerShape(20.dp)),contentScale=ContentScale.Crop)
    Block("另一条时间线"){
        Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(6.dp)){
            listOf(7,30,365).forEach {n-> Tag("$n 天",days==n){days=n}}
        }
        Text("全岛上限  ${days*32} 场",fontSize=24.sp,color=DeepGreen)
        Text("按全岛每日最多 32 场预演。两位搭子当前每天共安排 9 场，$days 天共 ${days*9} 场。")
        Text("仅计算场次，不调用模型或写入日记。",color=MutedInk)
    }
}

@Composable
private fun Relations(repo:MoriRepository,profiles:Map<String,JSONObject>,open:(String)->Unit){
    var day by remember {mutableStateOf(Clock.today())}
    var island by remember(day){mutableStateOf<Island?>(null)}
    var error by remember(day){mutableStateOf("")}
    DateStepper(day,{day=Clock.previousDay(day)},if(day<Clock.today())({day=Clock.nextDay(day)}) else null,{day=Clock.today()})
    LaunchedEffect(repo,day){
        while(true){
            if(repo is ApiRepository){
                when(val r=repo.island(day)){
                    is ServiceResult.Ok -> {island=r.data;error=""}
                    is ServiceResult.Err -> error=r.message
                }
            } else {
                val pair=repo.getCompanions().getOrNull().orEmpty().sortedBy{it.role}.mapNotNull{it.animalId}
                if(pair.size!=2){error="请先选择两位搭子";break}
                island=previewIsland(day,if(day==Clock.today())Clock.nowTime() else "23:59",pair,
                    repo.listAnimals().getOrNull().orEmpty().associateBy{it.id},emptyList(),emptyList())
            }
            if(day!=Clock.today())break
            delay(30000)
        }
    }
    if(error.isNotBlank())Text(error)
    island?.let{data->
        val visits=data.events.filter{it.actors.size>=2&&it.lines.isNotEmpty()&&it.category!="关于我"}
        if(visits.isEmpty())Text("这天还没有公开相遇记录。")
        else {
            fun name(key:String)=profiles[key]?.optString("name")?:data.names[key]?:key
            var selected by remember(day){mutableStateOf(visits.last().id)}
            val event=visits.find{it.id==selected}?:visits.last()
            Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(6.dp)){
                visits.forEach {v->Tag(v.actors.joinToString("与"){name(it)},v.id==event.id){selected=v.id}}
            }
            Block(event.title){
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceEvenly){
                    event.actors.take(2).forEach{key->
                        Column(Modifier.clickable(enabled=key in profiles){open(key)},horizontalAlignment=Alignment.CenterHorizontally) {
                            AnimalArt(key,Modifier.size(96.dp));Text(name(key))
                        }
                    }
                }
                Text(event.time+"  ·  "+districts[event.region])
                EncounterNotes(data,event,true,::name)
            }
        }
    }
}

@Composable
private fun EncounterNotes(data:Island,event:Visit,observer:Boolean,name:(String)->String){
    event.lines.forEach{Text(name(it.actor)+"  "+it.text,color=Ink)}
    if(observer) event.actors.take(2).forEach{actor->
        val note=data.diaries[actor]?.lineSequence()?.firstOrNull{it.startsWith(event.time)}
        Text(name(actor)+"的日记",fontWeight=FontWeight.Bold,color=DeepGreen)
        Text(note?:"当天还没有写下这次相遇。",color=MutedInk)
    }
}

@Composable
internal fun IslandEncounters(data:Island,members:Map<String,AnimalOption>,open:(Visit)->Unit){
    val events=data.events.filter { it.lines.isNotEmpty() && it.actors.size>=2 && it.category!="关于我" }
    var selected by remember(data.date){mutableStateOf<String?>(null)}
    var observer by remember{mutableStateOf(false)}
    fun name(id:String)=data.names[id]?:members[id]?.nameCn?:id
    Block("相遇的地方"){
        Views(observer){observer=it}
        if(events.isEmpty())Text("这一天还没有公开对话。")
        events.asReversed().forEach{v->
            val visible=selected==v.id
            Row(Modifier.fillMaxWidth().clickable{selected=if(visible)null else v.id}.padding(vertical=7.dp),
                verticalAlignment=Alignment.CenterVertically){
                v.actors.take(2).forEach{AnimalArt(it,Modifier.size(42.dp))}
                Column(Modifier.weight(1f).padding(start=8.dp)){
                    Text(v.actors.joinToString("与"){name(it)},color=DeepGreen,fontWeight=FontWeight.Bold)
                    Text(v.time+" · "+districts[v.region]+" · "+v.title,fontSize=12.sp,color=MutedInk)
                }
                Text(if(visible)"收起" else "展开",color=DeepGreen)
            }
            if(visible){
                EncounterNotes(data,v,observer,::name)
                Tag("回看这次相遇"){open(v)}
            }
            HorizontalDivider(color=LineColor)
        }
    }
}
