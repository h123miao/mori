"""纯本地规则编排。日程中没有账号资料、聊天、摘要原文或设备数据。"""

from __future__ import annotations

from datetime import date
from random import Random

from .animals import BY_ID, REGION_KEYS

PLACES = ("风车坡", "蘑菇环径", "荷叶渡口", "星粒观测台", "森愿树下")
# 每只动物的第一人称近况与随身物品，供日记、见面对白使用。
HABITS = {
    "01": ("晨跑队从校门出发，一口气跑到了风车坡！", "红围巾"),
    "02": ("刚才插花时，听见树洞里有小小的呼噜声。", "胡萝卜记事夹"),
    "03": ("夜班校对到一首诗。行吧，勉强有点好听。", "吉他拨片"),
    "04": ("今天的信件都送到啦，最后一封是给我的！", "救援哨"),
    "05": ("后厨的蜂蜜饼出炉了，我特意留了两块。", "格子围裙"),
    "06": ("浅滩巡完三圈了。才没特意绕路来看你。", "果汁瓶"),
    "07": ("图书馆关门前，我把星图按季节排好了。", "黄铜望远镜"),
    "08": ("泳队的孩子都会换气啦，我倒是忘了带泳镜。", "温度计"),
    "09": ("刚织完这条毛巾，等我打个小小的哈欠。", "云朵枕头"),
    "10": ("仓库的榛子分完啦，腮帮里还有两粒。", "坚果盒"),
    "11": ("我把快门调慢了一点，萤火虫就成了小尾巴！", "扳手"),
    "12": ("今天的小种子冒出绿芽啦，你猜有多高？", "麦克风"),
    "13": ("园艺社的树苗发芽了，我给每一片叶子都画了像。", "速写本"),
    "14": ("清理溪床时捡到一对心形石头，我们一人一颗。", "贝壳手链"),
    "15": ("池塘乐队缺个鼓手，水滴倒是很合拍。", "荷叶帽"),
    "16": ("山谷巡护提前收工了。顺路陪你走一段吧。", "机车领巾"),
}

# 两位来客交替说话。每个故事的收尾同时是日记里的回忆。
VISITS = (
    ("迟到的校报", "校报的头版怎么空了一块？", "摄影社那张照片还在路上。", "先画个取景框，给大家留支笔？",
     "让路过的同学补一张自画像！", "结果一整版都是笑脸。"),
    ("失物招领处", "值班桌上多了一把巴掌大的伞。", "伞柄写着花圃二号。", "原来是给幼苗遮阳的！",
     "咱们去把它插回土里吧。", "小苗总算又有了自己的屋顶。"),
    ("夜市试营业", "我的摊位只收故事，换热栗子。", "讲迷路的故事能换多少？", "看你迷了几次路。",
     "那你得再炒一锅，我方向感太差。", "今天听来的故事够写一本小书。"),
    ("桥下的回声", "听，木板底下有谁在敲门。", "一长两短，我来敲回去。", "咦，是只松果卡在水车里！",
     "把它拨出来，再转一圈试试。", "水车终于又唱起了歌。"),
    ("合唱课的空拍", "老师让我数四拍，我总抢半拍。", "跟着我的脚步走，停一下。", "一、二、三……",
     "第四拍留给呼吸。再来一次！", "这回大家的声音落在了一起。"),
    ("邮局的怪信", "这里有封信，地址只写了最高处。", "上山吗？还是爬树？", "信封上有点面粉。",
     "那就是面包店最高的那层架子！", "架子上的面团收到了第一封信。"),
    ("给星星让座", "露天剧场只剩最后一排啦。", "那里最好，抬头就能看到天。", "那我们多摆一张椅子。",
     "留给第一颗来看戏的星星。", "谢幕的时候，整个天空都亮了。"),
    ("迷路的风筝", "线头在草丛里，风筝去哪了？", "往上看，那一团彩色的。", "缠在树枝上了，帮我松一点线。",
     "接住啦，尾巴还好好的！", "风筝又飞过了树梢。"),
    ("画室里的脚印", "画布上怎么多了一排小脚丫？", "颜料盘边也有，往门口去了。", "先别擦，给它们画条小路吧。",
     "路的尽头再添一间屋子。", "一串脚印就这样有了家。"),
)


def habit(card: dict) -> tuple[str, str]:
    if card["id"] in HABITS:
        return HABITS[card["id"]]
    # 自定义角色只按性格选择语气，不拼接自由输入的背景。
    if any(word in card["personality"] for word in ("安静", "害羞", "内向")):
        return "我在角落里看了好久，终于鼓起勇气来打招呼。", "小书签"
    return "我来报到啦！今天想把小岛的每条路都走一遍。", "小岛地图"


def make_plan(day: date, pair: list[dict], previous_days: int, seed: str) -> dict:
    rng = Random(f"{seed}/{day.isoformat()}")
    a, b = pair
    residents = {**BY_ID, a["id"]: a, b["id"]: b}
    homes = {key: REGION_KEYS.index(card["region"]) for key, card in residents.items()}
    npcs = [key for key in BY_ID if key not in (a["id"], b["id"])]
    rng.shuffle(npcs)
    actions = []

    def move(time, card, region):
        actions.append({"time": time, "actors": [card["id"]], "region": region})

    def meet(time, left, right, region, title, words, category="岛上生活"):
        actors = [left["id"], right["id"]]
        actions.append({
            "id": f"{day}-{time}", "time": time, "actors": actors, "region": region,
            "title": title, "category": category,
            "lines": [{"actor": actors[i % 2], "text": word} for i, word in enumerate(words)],
        })

    for card in pair:
        move("06:25", card, (homes[card["id"]] + 1) % 4)
        move("22:10", card, homes[card["id"]])
    for npc in npcs:
        move(f"08:{rng.randrange(60):02d}", residents[npc], (homes[npc] + rng.randint(1, 4)) % 5)
        move("21:55", residents[npc], homes[npc])

    second = habit(b)
    project = rng.choice(("灯笼", "纸花", "风铃", "许愿牌", "小彩旗", "纸风车"))
    morning = rng.randrange(4)
    greeting = ("以后就叫我一起出门吧。" if not previous_days else
                "又见面啦，给你留了老位置。" if previous_days < 5 else
                "就知道你会走这条路，早饭还是老样子？")
    meet("07:20", a, b, morning, f"一起做{project}", (
        f"早啊，我在{PLACES[morning]}等你。", greeting,
        f"放学后广场有集市，要不要做一串{project}？",
        f"好！我拿{second[1]}压住草图。", "我去借点彩纸，午休见。", "带上剪刀，我负责穿线。"))

    conflict = previous_days % 4 == 1
    if conflict:
        meet("13:10", b, a, 4, "两张不同的草图", (
            "怎么照你那张图剪了？我的还没看呢。", "我以为你也想要圆的。",
            "可是我画了一上午的星星。", "再改就来不及开摊了呀。",
            "那我先去透透气。", "等等……我把你的图也收好。"))
        meet("20:35", a, b, 4, "星星和圆月，和好啦", (
            "对不起，中午没听完就动手了。", "我也着急了，咱们一起改吧。",
            "圆的当月亮，旁边挂你的星星？", "好啊，我来打最后一个结。",
            f"瞧，咱俩的{project}都挂上去了！", "和好啦，明天还一起摆摊。"))
    else:
        meet("13:10", b, a, 4, f"{project}少了一角", (
            "糟了，剪刀多走了一步。", "缺口像不像一颗小牙印？", "那就再剪几个，排成一圈。",
            "中间留个洞，从这边往外看。", "刚好把树冠装进去了！", "这个设计得给你记一功。"))
        meet("20:35", a, b, 4, "收摊后的约定", (
            f"最后一个{project}，留给咱们吧。", "挂在树下，路过就能看见。", "今天有个小朋友问我们明天来不来。",
            "你怎么说？", "得问问我的老搭档呀。" if previous_days else "先问问我的新搭档呀。", "来！下回我带点心。"))

    visits = rng.sample(VISITS, 6)
    for idx, time in enumerate(("09:00", "10:25", "11:55", "15:20", "17:15", "18:45")):
        lead, guest = pair[idx % 2], residents[npcs[idx]]
        region = homes[guest["id"]] if idx < 4 else homes[lead["id"]]
        title, *story = visits[idx]
        meet(time, lead, guest, region, title,
             (habit(lead)[0] if idx < 2 else f"嗨，{guest['name_cn']}！", habit(guest)[0], *story),
             "好友来访" if idx >= 4 else "岛上生活")

    return {
        "homes": homes,
        "names": {key: value["name_cn"] for key, value in residents.items()},
        "actions": sorted(actions, key=lambda x: x["time"]),
        "notes": {npc: habit(residents[npc])[0] for npc in npcs},
    }
