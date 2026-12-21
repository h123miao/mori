package com.mori.app.data

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate

val districts = listOf("晴芽原野", "松果森林", "泡泡水湾", "星眠山谷", "森愿树")
val islandIds = "01 04 09 12 05 13 02 10 06 08 14 15 03 07 11 16".split(" ")
val addresses = listOf("野花地下小屋","红屋顶木屋","风车牧草屋","向日葵稻草窝","蜂蜜木屋","竹林空中树屋","花丛兔子洞","坚果地下仓库",
    "暖水浅滩石头屋","冷水海岸小冰屋","鹅卵石河岸小屋","巨型荷叶小屋","月光屋顶阁楼","古树星空图书馆","萤火虫树洞","山顶月光石洞")
val occupations = listOf("晨跑领队","草地邮差","牧场织工","种子观察员","面包师","树屋画家","花艺学徒","仓库管理员",
    "浅滩救生员","游泳教练","石头收藏家","池塘乐手","夜班编辑","图书管理员","萤火虫摄影师","山谷巡护员")
data class IslandLine(val actor:String, val text:String)
data class Visit(val id:String, val time:String, val region:Int, val title:String, val category:String,
                 val actors:List<String>, val lines:List<IslandLine>, val positions:Map<String,Int> = emptyMap(), val entries:Map<String,String> = emptyMap())
data class MemoryVisit(val day:String,val title:String,val actors:List<String>,val time:String)
data class Island(val date:String, val weather:String,val source:String,val growth:List<Int>,
                  val events:List<Visit>,val locations:Map<String,Int>,val diaries:Map<String,String>,val pair:List<String> = emptyList(),
                  val names:Map<String,String> = emptyMap(), val memories:List<MemoryVisit> = emptyList(),
                  val celebrations:List<String> = emptyList())

internal fun parseIsland(o:JSONObject):Island {
    val positions = o.getJSONObject("locations")
    val names=o.optJSONObject("names") ?: JSONObject()
    fun strings(o:JSONObject,k:String)=o.optJSONArray(k)?.let{a->List(a.length()){a.getString(it)}}.orEmpty()
    val books = o.optJSONObject("diaries") ?: JSONObject()
    return Island(o.getString("date"),o.getString("weather"),o.optString("weatherSource"),
        List(5){o.getJSONArray("growth").optInt(it)},
        o.getJSONArray("events").objects().map { e ->
            val ids=e.getJSONArray("actors")
            Visit(e.getString("id"), e.getString("time"),e.getInt("region").also { require(it in 0..4) },
                e.getString("title"),e.getString("category"),List(ids.length()){ids.getString(it)},
                (e.optJSONArray("lines") ?: JSONArray()).objects().map { IslandLine(it.getString("actor"),it.getString("text")) },
                e.optJSONObject("positions")?.let { p -> p.keys().asSequence().associateWith { p.getInt(it).coerceIn(0,4) } }.orEmpty(),
                e.optJSONObject("entries")?.let { notes -> notes.keys().asSequence().associateWith { notes.getString(it) } }.orEmpty())
        }.sortedBy { it.time },
        positions.keys().asSequence().associateWith { positions.getInt(it).coerceIn(0,4) },
        books.keys().asSequence().associateWith { books.getString(it) }, strings(o,"pair"),
        names.keys().asSequence().associateWith { names.getString(it) },
        o.optJSONArray("memories")?.objects().orEmpty().map {
            MemoryVisit(it.getString("day"),it.getString("title"),strings(it,"actors"),it.getString("time"))
        },strings(o,"celebrations"))
}

fun Companion.asResident() = AnimalOption(animalId.orEmpty(), animalEmoji ?: "✦", animalSpecies.orEmpty(),
    name, animalEn.orEmpty(),animalPersonality.orEmpty(),islandRegion ?: districts.first(),
    islandRegionKey.orEmpty(),islandRegionFunction.orEmpty(),"",role,identity=animalIdentity,
    traits=animalTraits,props=animalProps,appearance=animalAppearance,custom=animalCustom)

// Demo uses a fixed daily timetable. The view only reveals past slots, never adds encounters.
internal fun previewIsland(day:String, now:String, pair:List<String>, residents:Map<String,AnimalOption>,
                           tasks:List<Task>, entries:List<JournalEntry>):Island {
    val seed = LocalDate.parse(day).dayOfYear
    val others = islandIds.filterNot { it in pair }
    val slots = "06:40 07:20 08:30 09:40 10:15 11:35 12:25 13:40 14:30 15:20 16:15 18:30 20:45".split(" ")
    val routes = listOf(0,1,2,1,2,1,0,2,1,2,1,2,0)
    val places = residents.mapValues { districts.indexOf(it.value.region).coerceAtLeast(0) }.toMutableMap()
    val events = slots.mapIndexedNotNull { i,t ->
        if (t>now) return@mapIndexedNotNull null
        val who=routes[i]
        val shared=i in listOf(0,6,12)
        val walk=i in listOf(3,4,9,10)
        val a=pair[if(who==2) 1 else 0]
        val b=if(shared) pair.last() else others[(seed+i)%others.size]
        val r=if(shared) listOf(0,4,3)[i/6] else if(walk) (i+seed)%5 else islandIds.indexOf(b)/4
        places[a]=r
        if (!walk) places[b]=r
        val item=listOf("向日葵的种子","一篮松果","一颗白石子","今晚的星图","一张心愿卡")[r]
        val name=residents[b]?.nameCn.orEmpty()
        val scene=when(i){
            0 -> listOf("早呀，陪我去风车旁跑一圈？","等我系好鞋带。","向日葵都醒啦！","看，那边有个小小的脚印。","跟过去看看？","走，跑到栅栏再回来。")
            1,11 -> listOf("$name，你还留着那张明信片吗？","在课本里夹着呢。","今天我画了$item。","寄去山谷吧，阿策会喜欢。","晚班邮车几点来？","铃声一响，布丁就到啦。")
            2,7 -> listOf("下课啦，咱们玩猜声音？","我先来，沙沙沙。","松林里的风？","差一点，是翻书的声音。","那你猜猜咚咚咚！","是我饿得咕咕叫的肚子吗？")
            5,8 -> listOf("集市要开张了，招牌挂哪儿？","别挡住窗子。","可我够不着屋檐。","我去借把梯子。","歪了一点点……","正好像在对路人眨眼！")
            12 -> listOf("今晚的月亮真像一块饼。","你是还没吃晚饭吧？","我给你留了一半。","月亮还是饼？","饼呀，另一半月亮明天再看。","说好了，明晚见。")
            else -> listOf(
            "$name，我在路上捡到了$item。","我正好想把它画下来！","那我来帮你找个好角度。",
            "等等，影子也要画进去。","留个空白吧，写上今天的日期。","好啊，下次在森愿树下交换画册。"
        )}
        val lines=if(walk) emptyList() else scene.mapIndexed { j,msg -> IslandLine(if(j%2==0)a else b,msg) }
        val title=when(i){0->"风车晨跑";1,11->"寄张明信片";2,7->"放学猜声音";5,8->"集市的新招牌";12->"月亮和饼";else->"一起画画"}
        Visit("$day-$i",t,r,if(walk)"沿小路散步" else "和$name · $title",
            if(shared||walk)"岛上生活" else "好友来访",if(walk)listOf(a) else listOf(a,b),lines,places.toMap())
    }
    val completed=tasks.filter { it.status=="completed" && (it.confirmedOn ?: day)<=day }
    fun total(pattern:String)=completed.count { Regex(pattern).containsMatchIn(it.title) }
    val mood=entries.lastOrNull { it.day==day }?.feelings.orEmpty()
    val weather=when {
        Regex("特别开心|惊喜|幸福").containsMatchIn(mood)->"彩虹"
        Regex("不开心|伤心").containsMatchIn(mood)->"雨"
        Regex("疲惫|迷茫|累").containsMatchIn(mood)->"雾"
        Regex("开心|放松|高兴").containsMatchIn(mood)->"晴"
        Regex("难过|低落|伤心").containsMatchIn(mood)->"雨"
        Regex("烦|焦虑").containsMatchIn(mood)->"风"
        else->"多云"
    }
    return Island(day,weather,if(mood.isEmpty())"默认天气" else "手账感受",
        listOf(total("跑|运动|走路|步行"),entries.count { it.day<=day && it.feelings.isNotBlank() },
            total("水"),total("睡|早寝"),1+completed.size),events,places,
        pair.associateWith { id -> events.filter { id in it.actors }.joinToString("。"){ "${it.time} 在${districts[it.region]}${it.title}" } })
}
