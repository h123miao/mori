package com.mori.app.ui.screens

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.PermissionController
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.*
import androidx.health.connect.client.records.metadata.DataOrigin
import androidx.health.connect.client.request.AggregateRequest
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import com.mori.app.data.*
import java.time.*
import kotlinx.coroutines.launch

private val miTypes = mapOf(
    "steps" to StepsRecord::class, "sleep" to SleepSessionRecord::class,
    "heart_rate" to HeartRateRecord::class, "spo2" to OxygenSaturationRecord::class,
    "distance" to DistanceRecord::class, "calories" to ActiveCaloriesBurnedRecord::class,
    "resting_hr" to RestingHeartRateRecord::class, "activity" to ExerciseSessionRecord::class
).mapValues { HealthPermission.getReadPermission(it.value) }

private val beijing = ZoneId.of("Asia/Shanghai")

internal suspend fun readMiDay(client: HealthConnectClient, origin: DataOrigin,
    day: LocalDate, allowed: Set<String>): List<WearableRecord> {
    val begin = day.atStartOfDay(beijing).toInstant()
    val end = minOf(day.plusDays(1).atStartOfDay(beijing).toInstant(), Instant.now())
    if (end <= begin) return emptyList()
    val range = TimeRangeFilter.between(begin,end)
    val filter = setOf(origin)
    val rows = mutableListOf<WearableRecord>()
    fun put(key:String, value:Number, unit:String, time:Instant=end) {
        rows += WearableRecord(day.toString(),key,value.toString(),unit,"wearable",
            "小米运动健康 · ${origin.packageName}", "mi-${origin.packageName}-$day-$key",
            time.toString(),beijing.id,"physical","HealthConnect.$key")
    }
    val metrics = buildSet<androidx.health.connect.client.aggregate.AggregateMetric<*>> {
        if ("steps" in allowed) add(StepsRecord.COUNT_TOTAL)
        if ("distance" in allowed) add(DistanceRecord.DISTANCE_TOTAL)
        if ("calories" in allowed) add(ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL)
        if ("sleep" in allowed) add(SleepSessionRecord.SLEEP_DURATION_TOTAL)
        if ("activity" in allowed) add(ExerciseSessionRecord.EXERCISE_DURATION_TOTAL)
    }
    if (metrics.isNotEmpty()) {
        val a=client.aggregate(AggregateRequest(metrics,range,filter))
        if ("steps" in allowed) a[StepsRecord.COUNT_TOTAL]?.let { put("steps",it,"步") }
        if ("distance" in allowed) a[DistanceRecord.DISTANCE_TOTAL]?.let { put("distance",it.inMeters.toLong(),"m") }
        if ("calories" in allowed) a[ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL]?.let { put("calories",it.inKilocalories.toLong(),"kcal") }
        if ("sleep" in allowed) a[SleepSessionRecord.SLEEP_DURATION_TOTAL]?.let { put("sleep",it.toMinutes(),"min") }
        if ("activity" in allowed) a[ExerciseSessionRecord.EXERCISE_DURATION_TOTAL]?.let { put("activity",it.toMinutes(),"min") }
    }
    suspend fun <T:androidx.health.connect.client.records.Record> last(type:kotlin.reflect.KClass<T>) =
        client.readRecords(ReadRecordsRequest(type,range,filter,ascendingOrder=false,pageSize=1)).records.firstOrNull()
    if ("heart_rate" in allowed) last(HeartRateRecord::class)?.samples?.filter {it.time>=begin && it.time<end}
        ?.maxByOrNull {it.time}?.let { put("heart_rate",it.beatsPerMinute,"bpm",it.time) }
    if ("spo2" in allowed) last(OxygenSaturationRecord::class)?.let { put("spo2",it.percentage.value,"%",it.time) }
    if ("resting_hr" in allowed) last(RestingHeartRateRecord::class)?.let { put("resting_hr",it.beatsPerMinute,"bpm",it.time) }
    return rows
}

@Composable
internal fun MiFitnessPanel(repo:MoriRepository, onChange:()->Unit) {
    val context=LocalContext.current
    val scope=rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var info by remember { mutableStateOf("") }
    var days by remember { mutableIntStateOf(1) }
    val status=HealthConnectClient.getSdkStatus(context)
    Text("在小米运动健康的「我的 → 第三方数据」开启 Health Connect 写入，再允许 MORI 读取。仅同步小米来源到当前账号，供生理搭子和报告使用。")
    if (repo.usesDemoData) { Text("请先切到真实服务"); return }
    if (status != HealthConnectClient.SDK_AVAILABLE) {
        Text(if(status==HealthConnectClient.SDK_UNAVAILABLE_PROVIDER_UPDATE_REQUIRED) "请安装或更新 Health Connect" else "这台设备暂时无法使用 Health Connect")
        return
    }
    fun sync() {
        if(busy) return
        busy=true
        scope.launch {
            try {
                val client=HealthConnectClient.getOrCreate(context)
                val grants=client.permissionController.getGrantedPermissions()
                val allowed=miTypes.filterValues {it in grants}.keys
                if(allowed.isEmpty()) {
                    repo.revokeHealth()
                    info="尚未授予读取权限，请在 Health Connect 中允许 MORI 读取。"
                    return@launch
                }
                val conn=repo.getHealthConnection()
                if(conn is ServiceResult.Err) { info=conn.message;return@launch }
                val old=(conn as ServiceResult.Ok).data
                if(old.status=="connected" && !old.physicalAccess) {
                    info="生理搭子访问权限已关闭，请先调整访问范围。";return@launch
                }
                val binding=repo.connectHealth("health_connect","小米运动健康 · Health Connect",null,
                    allowed.toList(),true,old.status=="connected" && old.psychologicalAccess)
                if(binding is ServiceResult.Err){info=binding.message;return@launch}
                val today=LocalDate.now(beijing)
                val records=mutableListOf<WearableRecord>()
                for(pkg in listOf("com.xiaomi.wearable","com.mi.health")) {
                    repeat(days) { records+=readMiDay(client,DataOrigin(pkg),today.minusDays(it.toLong()),allowed) }
                    if(records.isNotEmpty()) break
                }
                if(records.isEmpty()) {
                    info="已授权 ${allowed.size} 项。近 $days 天没有小米记录，请先在小米运动健康同步手表，再检查 Health Connect 的数据来源。"
                    return@launch
                }
                info=when(val r=repo.syncHealth(records,if(days==1)"incremental" else "backfill")) {
                    is ServiceResult.Err -> "读取成功，上传失败 · ${r.message}"
                    is ServiceResult.Ok -> if(r.data.ok) "已读取 ${records.size} 条，新增 ${r.data.accepted}，更新 ${r.data.updated}，未变 ${r.data.unchanged}" else r.data.reason ?: "服务未接收"
                }
            } catch(e:Exception) {info="读取失败 · ${e.javaClass.simpleName}，请检查系统授权及服务连接"}
            finally { busy=false;onChange() }
        }
    }
    val ask=rememberLauncherForActivityResult(PermissionController.createRequestPermissionResultContract()) {sync()}
    TextButton(enabled=!busy,onClick={days=1;runCatching {ask.launch(miTypes.values.toSet())}.onFailure{info="请在系统设置中开启健康权限"}}){Text("授权并同步今天")}
    TextButton(enabled=!busy,onClick={days=1;sync()}){Text("刷新今天")}
    TextButton(enabled=!busy,onClick={days=7;sync()}){Text("补同步近七天")}
    if(busy) Text("正在读取小米运动健康…") else if(info.isNotEmpty()) Text(info)
}
