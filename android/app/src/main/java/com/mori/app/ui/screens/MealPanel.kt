package com.mori.app.ui.screens

import android.graphics.Bitmap
import android.util.Base64
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.mori.app.data.*
import com.mori.app.ui.theme.CreamCard
import kotlinx.coroutines.*
import org.json.JSONObject
import java.time.LocalDate
import java.time.ZoneId
import java.util.UUID

@Composable
internal fun MealPanel(repo:MoriRepository,accountId:String,send:(String)->Unit) {
    var open by remember { mutableStateOf(false) }
    TextButton(onClick={open=true}) { Text("拍餐照 · 记饮食和饮水 · 定计划") }
    if(open) androidx.compose.ui.window.Dialog(onDismissRequest={open=false}) {
        Surface(shape=MaterialTheme.shapes.large,color=CreamCard) {
            key(accountId,repo) { MealForm(repo,{open=false}) {open=false;send(it)} }
        }
    }
}

@Composable
private fun MealForm(repo:MoriRepository,close:()->Unit,send:(String)->Unit) {
    val api=repo as? ApiRepository
    val context=LocalContext.current
    val scope=rememberCoroutineScope()
    val today=LocalDate.now(ZoneId.of("Asia/Shanghai"))
    var day by remember { mutableStateOf(today) }
    var slot by remember { mutableStateOf("午餐") }
    var food by remember { mutableStateOf("") }
    var amount by remember { mutableStateOf("") }
    var id by remember { mutableStateOf(UUID.randomUUID().toString()) }
    var info by remember { mutableStateOf("") }
    var suggestions by remember { mutableStateOf(listOf<MealAnalysis>()) }
    var pictures by remember {mutableStateOf(listOf<Bitmap>())}
    var busy by remember {mutableStateOf(false)}
    var history by remember {mutableStateOf<JSONObject?>(null)}
    var revision by remember {mutableIntStateOf(0)}
    val labels=mapOf("kcal" to "热量 kcal","protein" to "蛋白质 g","carbs" to "碳水 g","fat" to "脂肪 g")
    val nutrients=remember {mutableStateMapOf<String,String>()}
    var estimated by remember {mutableStateOf(false)}
    fun clearNutrition() { nutrients.clear();estimated=false }
    fun reset() {
        id=UUID.randomUUID().toString();food="";amount="";clearNutrition()
        suggestions=emptyList();pictures=emptyList()
    }
    fun fill(n:JSONObject?) {
        clearNutrition()
        if(n!=null) labels.keys.forEach { nutrients[it]=n.optString(it) }
    }
    LaunchedEffect(day,revision) {
        history=null
        if(api!=null) when(val result=api.mealLog(day.toString())){
            is ServiceResult.Ok -> history=result.data
            is ServiceResult.Err -> info=result.message
        }
    }
    fun analyze(images:List<Bitmap>) {
        busy=true
        scope.launch {
            try {
                pictures=images
                suggestions=emptyList()
                for(bitmap in pictures) {
                    val base64=withContext(Dispatchers.Default) {
                        val bytes=java.io.ByteArrayOutputStream()
                        bitmap.compress(Bitmap.CompressFormat.JPEG,85,bytes)
                        Base64.encodeToString(bytes.toByteArray(),Base64.NO_WRAP)
                    }
                    when(val r=repo.analyzeMeal(ChatImage(base64,"image/jpeg"),null,"physical")){
                        is ServiceResult.Ok -> suggestions=suggestions+r.data
                        is ServiceResult.Err -> info=r.message
                    }
                }
                if(images.isEmpty()) info="图片无法读取，请重新选择"
            } finally {busy=false}
        }
    }
    val picker=rememberLauncherForActivityResult(PickMultipleVisualMedia(3)) { uris ->
        if(uris.isNotEmpty()) scope.launch {
            busy=true
            analyze(withContext(Dispatchers.IO){uris.mapNotNull {loadScaledBitmap(context,it)}})
        }
    }
    val camera=rememberLauncherForActivityResult(TakePicturePreview()){it?.let {bitmap->analyze(listOf(bitmap))}}
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(16.dp)) {
        Row {
            TextButton(onClick=close) {Text("返回聊天")}
            TextButton(enabled=!busy,onClick={day=day.minusDays(1);reset()}) {Text("前一天")}
            TextButton(enabled=!busy && day<today,onClick={day=day.plusDays(1);reset()}) {Text("后一天")}
        }
        Text("$day · 饮食日记",style=MaterialTheme.typography.titleMedium)
        if(api==null) Text("演示模式可试选照片，保存请切换真实服务。")
        history?.let { h ->
            val t=h.getJSONObject("totals")
            Text("饮水 ${t.optDouble("water")} ml · 已填 ${t.optString("kcal","—")} kcal")
            Text("蛋白质 ${t.optString("protein","—")} g · 碳水 ${t.optString("carbs","—")} g · 脂肪 ${t.optString("fat","—")} g · 未填 ${t.optInt("missing")} 份")
            val arr=h.getJSONArray("items")
            repeat(arr.length()){ i ->
                val row=arr.getJSONObject(i)
                Text(row.getString("slot")+" · "+row.getString("name")+" "+row.getString("amount")+(if(row.getString("slot")=="饮水") " ml" else " g"))
                Row {
                    TextButton(enabled=!busy,onClick={
                        reset();id=row.getString("id");food=row.getString("name");slot=row.getString("slot")
                        amount=row.getString("amount");fill(row.optJSONObject("nutrients"));estimated=row.optBoolean("estimated")
                    }){Text("修改")}
                    TextButton(enabled=!busy,onClick={
                        busy=true;scope.launch {
                            when(val r=api!!.removeMeal(row.getString("id"))){
                                is ServiceResult.Ok -> {reset();revision++;info="已删除"}
                                is ServiceResult.Err -> info=r.message
                            };busy=false
                        }
                    }){Text("删除")}
                }
            }
        }
        Row(Modifier.horizontalScroll(rememberScrollState())) {
            for(s in listOf("早餐","午餐","晚餐","加餐","饮水"))
                FilterChip(selected=slot==s,enabled=!busy,onClick={slot=s},label={Text(s)})
        }
        val water=slot=="饮水"
        if(!water) {
            Row {
                TextButton(enabled=!busy,onClick={runCatching{camera.launch(null)}.onFailure{info="相机不可用，请选择相册"}}){Text("拍照")}
                TextButton(enabled=!busy,onClick={picker.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly))}){Text("从相册选 1–3 张")}
            }
            Row { pictures.forEach { Image(it.asImageBitmap(),"餐照预览",Modifier.size(72.dp)) } }
            suggestions.forEachIndexed { i,a ->
                Text("图 ${i+1} · "+if(a.example)"演示候选" else a.note)
                Row(Modifier.horizontalScroll(rememberScrollState())) {
                    a.ingredients.forEach { name-> TextButton(enabled=!busy,onClick={food=name;clearNutrition()}){Text(name)} }
                }
            }
            OutlinedTextField(food,{food=it;clearNutrition()},enabled=!busy,label={Text("菜名和做法，可自行修改")})
        }
        OutlinedTextField(amount,{amount=it;clearNutrition()},enabled=!busy,label={Text(if(water)"饮水量 ml" else "整份重量 g")})
        val number=amount.toDoubleOrNull()?.takeIf {it>0 && it<=10000}
        if(!water) {
            TextButton(enabled=api!=null && !busy && food.isNotBlank() && number!=null,onClick={
                busy=true;scope.launch {
                    when(val r=api!!.estimateMeal(food,number!!)){
                        is ServiceResult.Ok -> {fill(r.data);estimated=true;info="模型估算，确认后保存"}
                        is ServiceResult.Err -> info=r.message
                    };busy=false
                }
            }){Text("用 DeepSeek 估算整份营养")}
            Text(if(estimated)"估算值，可核对修改" else "可按包装填写整份营养，或全部留空")
            labels.forEach { (k,label)-> OutlinedTextField(nutrients[k].orEmpty(),{nutrients[k]=it},enabled=!busy,label={Text(label)}) }
        }
        if(busy) LinearProgressIndicator() else Text(info)
        Button(enabled=api!=null && !busy && number!=null && (water||food.isNotBlank()),onClick={
            val obj=JSONObject().put("id",id).put("day",day.toString()).put("slot",slot)
                .put("name",if(water)"水" else food.trim()).put("amount",number).put("estimated",estimated)
            if(!water && nutrients.values.any{it.isNotBlank()}) {
                val n=JSONObject()
                for(k in labels.keys){
                    val v=nutrients[k]?.toDoubleOrNull()
                    if(v==null||!v.isFinite()||v<0){info="请完整填写四项营养，或全部留空";return@Button}
                    n.put(k,v)
                }
                obj.put("nutrients",n)
            }
            busy=true
            scope.launch {
                when(val r=api!!.saveMeal(obj)){
                    is ServiceResult.Ok -> {reset();revision++;info="已写入生理日记与报告"}
                    is ServiceResult.Err -> info=r.message
                };busy=false
            }
        }) { Text("确认保存") }
        TextButton(enabled=!busy && number!=null && (water||food.isNotBlank()),onClick={
            send("$day $slot "+(if(water)"喝水 $amount ml" else "$food $amount 克")+"，想听听你的建议。")
        }) {Text("发给生理搭子")}
        var plan by remember {mutableStateOf("")}
        var due by remember {mutableStateOf(today.toString())}
        var long by remember {mutableStateOf(false)}
        OutlinedTextField(plan,{plan=it},label={Text("目标和数量，如晚饭后散步 15 分钟")})
        TextButton(enabled=plan.isNotBlank()&&!busy,onClick={send("我想$plan，请先了解我的作息和限制，和我商量短期和长期计划。")}){Text("和搭子商量计划")}
        FilterChip(selected=long,onClick={long=!long},label={Text(if(long)"长期目标" else "短期任务")})
        OutlinedTextField(due,{due=it},label={Text("截止日 yyyy-MM-dd")})
        Button(enabled=!busy && plan.isNotBlank() && runCatching{LocalDate.parse(due)>=today}.getOrDefault(false),onClick={
            busy=true;scope.launch{
                when(val r=repo.createTask("physical",if(long)"long" else "short",plan,due)){
                    is ServiceResult.Ok -> {plan="";info="计划已保存"}
                    is ServiceResult.Err -> info=r.message
                };busy=false
            }
        }){Text("确认加入计划")}
        Text(info)
    }
}

@Composable
internal fun MealHistory(repo:MoriRepository) {
    if(repo !is ApiRepository) {Text("请切换至真实服务查看已保存的饮食"); return}
    val today=LocalDate.now(ZoneId.of("Asia/Shanghai"))
    var day by remember {mutableStateOf(today)}
    var lines by remember(day){mutableStateOf("正在读取…")}
    LaunchedEffect(day,repo){
        lines=when(val r=repo.mealLog(day.toString())){
            is ServiceResult.Err -> r.message
            is ServiceResult.Ok -> {
                val a=r.data.getJSONArray("items")
                (0 until a.length()).joinToString("\n"){ i->
                    val row=a.getJSONObject(i)
                    val kcal=row.optJSONObject("nutrients")?.optString("kcal")
                    row.getString("slot")+" · "+row.getString("name")+" "+row.getString("amount")+
                        (if(row.getString("slot")=="饮水") " ml" else " g")+
                        (if(kcal==null) "" else " · $kcal kcal"+if(row.optBoolean("estimated"))"（估算）" else "")
                }.ifBlank{"当天暂无记录"}
            }
        }
    }
    DateStepper(day.toString(),{day=day.minusDays(1)},if(day<today)({day=day.plusDays(1)}) else null,{day=today})
    Text(lines)
}
