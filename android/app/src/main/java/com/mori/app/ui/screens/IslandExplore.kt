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
import kotlinx.coroutines.launch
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
                    Text("查看岛民公开相遇和日记对照，或预演另一条时间线。未获授权的内容保持私密。")
                    Tag("切换到上帝视角",true){observer=true}
                } else if(section==1) Relations(repo,profiles){current=it}
                else TimeBudget(repo)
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
private fun TimeBudget(repo:MoriRepository){
    var days by remember { mutableIntStateOf(7) }
    var sims by remember(repo) { mutableStateOf(listOf<JSONObject>()) }
    var message by remember(repo) { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var running by remember { mutableStateOf("") }
    var stop by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf<String?>(null) }
    val scope=rememberCoroutineScope()
    val api=repo as? ApiRepository
    suspend fun reload(){
        val result=api?.simulations() ?: return
        if(result is ServiceResult.Err){message=result.message;sims=emptyList();return}
        val rows=result.getOrNull()?.optJSONArray("items") ?: JSONArray()
        sims=List(rows.length()){rows.getJSONObject(it)}.reversed()
    }
    fun run(id:String?){
        if(api==null || busy) return
        busy=true; stop=false; message=""
        scope.launch{
            try {
                val initial=if(id==null) api.newSimulation(days) else api.simAction(id,"resume")
                if(initial is ServiceResult.Err){message=initial.message;return@launch}
                val key=initial.getOrNull()?.optJSONObject("data")?.optString("id").orEmpty()
                if(key.isBlank()){message="未取得模拟编号";return@launch}
                running=key
                while(!stop){
                    val next=api.simAction(key,"run")
                    if(next is ServiceResult.Err){message=next.message;break}
                    val updated=next.getOrNull()?.optJSONObject("data") ?: break
                    sims=listOf(updated)+sims.filterNot{it.optString("id")==key}
                    if(updated.optString("status")=="completed") break
                    delay(100)
                    if(stop) break
                    val resumed=api.simAction(key,"resume")
                    if(resumed is ServiceResult.Err){message=resumed.message;break}
                }
            } finally { running="";busy=false;reload() }
        }
    }
    LaunchedEffect(repo){reload()}
    Image(painterResource(R.drawable.wishing_tree),"森愿树",Modifier.fillMaxWidth().height(154.dp).clip(RoundedCornerShape(20.dp)),contentScale=ContentScale.Crop)
    Block("另一条时间线"){
        Row(horizontalArrangement=Arrangement.spacedBy(6.dp)){
            listOf(7,30,365).forEach {n-> Tag("$n 天",days==n){if(!busy) days=n}}
        }
        Text("全岛上限  ${days*32} 场",fontSize=23.sp,color=DeepGreen)
        Text("每天最多 32 场。只在本地模拟，不调用付费模型，不改写正式岛的日记。",color=MutedInk)
        if(api==null) Text("切换到真实服务后可运行模拟。")
        else Button({confirm=""},enabled=!busy){Text("开始模拟")}
        if(message.isNotBlank())Text(message,color=Ink)
    }
    for(sim in sims){
        val id=sim.getString("id")
        val done=sim.getInt("completed_days")
        val count=sim.getInt("days")
        Block("$count 天 · "+when{done==count->"已完成";id==running->"推演中";else->"待继续"}){
            Text("已模拟 $done 天 · 相遇 ${sim.getInt("event_count")} 场")
            Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
                if(id==running) Tag(if(stop)"暂停中" else "暂停",true){stop=true}
                if(!busy && done<count) Tag("继续",true){run(id)}
                if(!busy) Tag("清理",false){confirm=id}
            }
        }
    }
    confirm?.let{key->
        AlertDialog(onDismissRequest={confirm=null},
            title={Text(if(key.isBlank()) "模拟 $days 天的岛上生活？" else "清理这条时间线？")},
            text={Text(if(key.isBlank()) "本地规则推演，费用 0 元。离开页面后可回来继续。" else "将删除这次模拟的事件、日记与记忆，正式岛保持不变。")},
            dismissButton={TextButton({confirm=null}){Text("取消")}},
            confirmButton={TextButton({
                confirm=null
                if(key.isBlank()) run(null) else if(api!=null && !busy){
                    busy=true
                    scope.launch{try{
                        val r=api.removeSimulation(key)
                        message=if(r is ServiceResult.Err)r.message else "模拟已清理"
                        reload()
                    }finally{busy=false}}
                }
            }){Text("确定")}})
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
                visits.forEach {v->Tag(v.time+" "+v.actors.joinToString("与"){name(it)},v.id==event.id){selected=v.id}}
            }
            Block(event.title){
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceEvenly){
                    event.actors.forEach{key->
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
    if(observer) event.actors.forEach{actor->
        val note=event.entries[actor]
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
