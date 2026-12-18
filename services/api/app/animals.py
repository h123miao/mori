"""森屿岛动物目录与四区成长规则。

设计原则（本轮）：
- 目录只提供「角色基础素材」：物种、性格、职业身份、习性、随身道具、外形画面、主色调。
- 这些素材是静态的角色卡片设定，不是每日故事的模板；日记正文由模型自由创作。
- 用户既可以选择预设动物作为灵感，也可以完全自定义任意角色（物种/名字/性格/世界观自由填写）。
- 只借用「不同物种共居的现代社群」这一通用母题，不照搬任何现有影视作品的角色名、
  地名、台词或具体剧情；提示词与目录都不出现《疯狂动物城》/Zootopia 及其角色。
"""

from __future__ import annotations

import re
from typing import Any

ISLAND_NAME = "森屿岛"
TREE_NAME = "森愿树"
TREE_RULE = "持续使用，森愿树逐渐长大；某天没完成任务，植物也不会枯萎，动物不会责怪用户。"

REGIONS: dict[str, dict[str, str]] = {
    "晴芽原野": {
        "key": "sunny",
        "elements": "太阳、风车",
        "time": "清晨",
        "function": "运动与活力",
        "landmarks": "风车坡、花田小径、晨光站台",
        "effect": "完成运动目标，晴芽原野长出新的花朵",
        "plant": "向日葵",
        "signal": "exercise_done",
    },
    "松果森林": {
        "key": "pine",
        "elements": "树木、蘑菇",
        "time": "午后",
        "function": "情绪与治愈",
        "landmarks": "蘑菇环径、松果小屋、树影长椅",
        "effect": "记录心情，松果森林长出新的蘑菇",
        "plant": "蘑菇",
        "signal": "mood_recorded",
    },
    "泡泡水湾": {
        "key": "bubble",
        "elements": "湖泊、荷叶",
        "time": "傍晚",
        "function": "娱乐与解压",
        "landmarks": "荷叶渡口、浅水木桥、泡泡亭",
        "effect": "完成喝水任务，泡泡水湾出现新的荷花",
        "plant": "荷花",
        "signal": "water_done",
    },
    "星眠山谷": {
        "key": "starry",
        "elements": "月亮、星星",
        "time": "深夜",
        "function": "睡眠与陪伴",
        "landmarks": "月亮坡、星粒观测台、晚安灯串",
        "effect": "完成睡眠目标，星眠山谷点亮新的星星",
        "plant": "星星",
        "signal": "sleep_done",
    },
}

REGION_KEYS: tuple[str, ...] = tuple(REGIONS.keys())


def _animal(
    aid: str,
    emoji: str,
    species: str,
    cn: str,
    en: str,
    personality: str,
    region: str,
    preferred: str,
    color: str,
    identity: str,
    traits: str,
    props: str,
    appearance: str,
) -> dict[str, Any]:
    return {
        "id": aid,
        "emoji": emoji,
        "species": species,
        "name_cn": cn,
        "name_en": en,
        "personality": personality,
        "region": region,
        "region_key": REGIONS[region]["key"],
        "region_function": REGIONS[region]["function"],
        "region_effect": REGIONS[region]["effect"],
        "preferred_role": preferred,
        "color": color,
        "identity": identity,
        "traits": traits,
        "props": props,
        "appearance": appearance,
        "custom": False,
    }


# 16 只预设动物：世界观/职业/道具/外形仅作角色基础素材，供用户自由创作时参考。
# 旧版 07/12/13 的选择在启动时作为自定义角色保留。
ANIMALS: list[dict[str, Any]] = [
    _animal(
        "01", "🦊", "狐狸", "橘跳", "Jumpy", "永远精力充沛的开心果", "晴芽原野", "physical",
        "杏橘色", "晨跑领队 / 校园活动策划",
        "敏捷、社交广泛的习性被化作『社牛公关』：总在张罗音乐会或飞盘赛，用热情打破外界对狐狸『狡猾』的成见。",
        "微磨损的红色羊毛围巾、校园记者证挂绳、腰间运动随身听、掌心彩色荧光棒。",
        "蓬松大尾巴兴奋摆动，单脚离地蹦跳挥手，露出自信笑容。",
    ),
    _animal(
        "02", "🐰", "垂耳兔", "芽芽", "Yaya", "温柔浪漫的幻想家", "松果森林", "psychological",
        "嫩芽绿", "花艺学徒 / 班长",
        "超强听觉与高频跳跃的习性：长耳灵敏捕捉周遭动静，风风火火随时准备冲刺，精力永远满格。",
        "便携胡萝卜记事夹、志愿者胸章、嫩绿色迷你跑鞋。",
        "一只长耳因奔跑微微折下，双手藏在身后，露两颗门牙，眼神亮晶晶。",
    ),
    _animal(
        "03", "🐈‍⬛", "黑猫", "墨叽", "Moki", "傲娇又爱吐槽", "星眠山谷", "psychological",
        "炭灰色", "夜班编辑 / 咖啡馆角落的独立音乐人",
        "独居、夜行与好奇的习性：白天嗜睡、夜里精神，爱在高处俯视人群，表面毒舌，暗中关心每个人。",
        "黄色铜铃铛颈圈、挂着拨片或钥匙扣的挎包、口袋里露出一截毛线团。",
        "尖耳微动，细长尾尖微勾，戴明黄铃铛，歪嘴坏笑带点痞气。",
    ),
    _animal(
        "04", "🐶", "金毛", "布丁", "Pudding", "热情黏人的小太阳", "晴芽原野", "physical",
        "奶黄色", "草地邮差 / 飞盘队队员",
        "寻回本能和极高亲和力：看到别人掉东西就忍不住捡起送还，见谁都当朋友，天然阳光治愈者。",
        "橙色救援小领巾、挂着哨子、帆布腰包里塞着网球和水壶。",
        "大垂耳随动作甩动，吐着粉舌，叼着刚捡回的树枝，尾巴摇成螺旋桨。",
    ),
    _animal(
        "05", "🐻", "棕熊", "栗宝", "Kuri", "憨厚可靠的老好人", "松果森林", "physical",
        "奶咖色", "面包师 / 甜品品鉴师",
        "爱吃甜食与囤积的习性：动作慢半拍，随身带蜂蜜或糖，温厚得像全校最想拥抱的大个子。",
        "绿色粗针织毛线帽、格子围裙口袋露出一罐蜂蜜、印爪印的保温杯。",
        "圆耳毛茸身形厚实，双手憨厚摸着鼓鼓的肚子，眯眼憨笑。",
    ),
    _animal(
        "06", "🐊", "鳄鱼", "牙牙", "Fang", "嘴硬心软的拽哥", "泡泡水湾", "physical",
        "牛油果绿", "浅滩救生员 / 力量举选手",
        "晒太阳、潜水闭气的习性：外表威猛，实则爱在阳光下晒肚皮、喝冰镇果汁的傲娇大个子。",
        "铆钉小背带、脖子挂口哨、口袋塞着防晒润肤霜。",
        "扁长吻部露一排小尖牙，眯眼，小短手叉腰，尾巴微摆。",
    ),
    _animal(
        "07", "🦉", "猫头鹰", "阿策", "Sage", "冷静理性的军师", "星眠山谷", "psychological",
        "栗棕色", "图书管理员 / 天文社社长",
        "夜视敏锐，认得每颗星星的位置，习惯把复杂问题画成简单的小图。",
        "黄铜望远镜、折叠星图和圆框眼镜。",
        "浅色心形脸盘，一边整理翅羽一边侧头听讲。",
    ),
    _animal(
        "08", "🐧", "企鹅", "冰啵", "Bobo", "乐天派小迷糊", "泡泡水湾", "physical",
        "深灰蓝", "游泳教练 / 南极留学生",
        "耐寒、群居、陆地笨拙的习性：怕热不怕冷，冬天穿最少，走路摇晃，但滑冰游泳全校第一。",
        "亮蓝保暖耳罩、企鹅特制温度计吊坠、印冰山图案的小书包。",
        "圆滚身子、亮橘扁嘴，戴毛绒耳罩，在冰面摇摇晃晃前行。",
    ),
    _animal(
        "09", "🐑", "绵羊", "云朵", "Fluffy", "随时随地都想睡觉", "晴芽原野", "psychological",
        "奶油白", "牧场织工 / 图书馆常驻备考生",
        "温顺、抱团、易受惊的习性：极度嗜睡、毛茸蓬松，说话轻声细语，随身带午睡神器。",
        "棉花糖般卷毛、学生证、抱着的小云朵枕头、口袋里的薄荷润喉糖。",
        "头顶堆满卷毛，软耳垂两侧，抱枕头打哈欠，眼角带困倦泪花。",
    ),
    _animal(
        "10", "🐹", "仓鼠", "囤囤", "Tutu", "满脑子都是吃的", "松果森林", "physical",
        "浅焦糖色", "仓库管理员 / 零食商贩",
        "颊囊储食与夜跑的习性：小型啮齿圈里的高速穿梭者，嘴里永远塞满零食，行动敏捷。",
        "迷你格纹斜挎包、微型报童帽、腰间坚果储藏盒。",
        "腮帮鼓圆，圆耳直立，双手骄傲举着比身体还大的葵花籽。",
    ),
    _animal(
        "11", "🦝", "浣熊", "偷乐", "Loki", "鬼点子超多的捣蛋鬼", "星眠山谷", "physical",
        "银灰色", "萤火虫摄影师 / 手工极客",
        "洗刷食物、翻找障碍的习性：外号『拾荒大师』，能把废旧零件改成奇妙小发明，双手闲不住。",
        "标志性黑眼罩花纹、腰间微型扳手、挎包里露出护目镜。",
        "黑眼圈、蓬松条纹大尾，双手在胸前鬼祟快速揉搓，眼神狡黠期待。",
    ),
    _animal(
        "12", "🐥", "小鸡", "啾米", "Chimi", "对什么都充满好奇", "晴芽原野", "physical",
        "柠檬黄", "种子观察员 / 校园广播站小记者",
        "清早沿着花田采访，遇到新鲜事总忍不住踮起脚追问。",
        "口袋录音机、向日葵胸针和迷你麦克风。",
        "蓬松黄绒毛，圆溜溜的眼睛，一撮呆毛跟着步子跳动。",
    ),
    _animal(
        "13", "🐾", "小熊猫", "柚柚", "Yoyo", "古灵精怪的小甜心", "松果森林", "psychological",
        "柚橙色", "树屋画家 / 园艺社长",
        "擅长攀树，喜欢在高处给植物画肖像，随身收藏形状特别的叶子。",
        "帆布邮差包、速写本和植物标本夹。",
        "白眉毛和赤褐色脸颊，蓬松的环纹尾巴绕在身旁。",
    ),
    _animal(
        "14", "🦦", "水獭", "石崽", "Pebble", "珍惜每一份小幸福", "泡泡水湾", "physical",
        "可可棕", "石头收藏家 / 溪流环保义工",
        "玩耍、抱石、收集癖的习性：极度恋物，把最心爱的小石头带在身上，游泳爱仰泳漂浮。",
        "编织挂绳、胸前小口袋装着彩色贝壳、手腕麻绳手链。",
        "圆扁脑袋、灵动小胡须，怀里紧抱心形鹅卵石，笑得眼睛眯成缝。",
    ),
    _animal(
        "15", "🐸", "青蛙", "呱吉", "Gaji", "随遇而安的快乐哲学家", "泡泡水湾", "psychological",
        "薄荷绿", "池塘乐手 / 雨天漫步爱好者",
        "皮肤湿润、鸣囊发达的习性：每逢雨天就兴奋跳跃，爱蹲荷叶边喝茶听雨声。",
        "天然荷叶帽、透明迷你雨伞、明黄防水领巾。",
        "两颗凸起大眼、宽嘴咧开，头顶新鲜荷叶，半蹲准备起跳。",
    ),
    _animal(
        "16", "🐺", "灰狼", "阿凛", "Rin", "外冷内热的守护者", "星眠山谷", "physical",
        "蓝灰色", "山谷巡护员 / 风纪委员",
        "群居嚎叫与领地意识：喜欢集体活动，私下爱穿皮夹克对着月亮哼歌，虚张声势实则暖男。",
        "黑色机车小领巾、朋克铆钉胸针、背包上『禁止喧哗』挂饰。",
        "尖耳耸立、炸毛大尾，双手叉腰故作凶狠呲出小虎牙，眼里闪着少年气。",
    ),
]

BY_ID: dict[str, dict[str, Any]] = {item["id"]: item for item in ANIMALS}


def animal_by_id(animal_id: str | None) -> dict[str, Any] | None:
    if not animal_id:
        return None
    return BY_ID.get(str(animal_id).strip())


def _region_bundle(region: str) -> dict[str, str]:
    meta = REGIONS.get(region) or REGIONS["晴芽原野"]
    return {
        "region": region if region in REGIONS else "晴芽原野",
        "region_key": meta["key"],
        "region_function": meta["function"],
        "region_effect": meta["effect"],
    }


def make_custom_animal(data: dict[str, Any]) -> dict[str, Any]:
    """根据用户输入构造一个完全自定义的角色。

    必填：species（物种，可为真实动物、幻想生物或拟人物件）、name（角色名）。
    选填：name_en / personality / region / world_view / identity / traits / props / appearance / emoji / color。
    自定义角色同样映射到森屿岛四区之一，以便健康信号产生逻辑一致的变化；未指定则按偏好角色给默认值。
    """
    species = str(data.get("species") or "").strip()
    name = str(data.get("name") or data.get("name_cn") or "").strip()
    if not species or not name:
        raise ValueError("custom animal requires species and name")

    preference = str(data.get("preferred_role") or data.get("role") or "physical")
    if preference not in ("physical", "psychological"):
        preference = "physical"
    region = str(data.get("region") or "").strip()
    if region not in REGIONS:
        region = "晴芽原野" if preference == "physical" else "松果森林"

    slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", f"{species}{name}")[:12] or "custom"
    animal = {
        "id": f"C-{slug}",
        "emoji": str(data.get("emoji") or "✦").strip()[:8],
        "species": species[:40],
        "name_cn": name[:40],
        "name_en": str(data.get("name_en") or data.get("nameEn") or "").strip()[:40],
        "personality": str(data.get("personality") or "正在认识自己的新伙伴").strip()[:80],
        **_region_bundle(region),
        "preferred_role": preference,
        "color": str(data.get("color") or "未指定").strip()[:20],
        "identity": str(data.get("identity") or "森屿岛的新居民").strip()[:80],
        "traits": str(data.get("traits") or data.get("world_view") or data.get("worldView") or "").strip()[:400],
        "props": str(data.get("props") or "").strip()[:300],
        "appearance": str(data.get("appearance") or "").strip()[:300],
        "custom": True,
    }
    return animal


def resolve_animal(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """解析选择载荷：给定 animal_id 用预设，给定 custom 字段则构造自定义角色。"""
    if not data:
        return None
    if data.get("custom"):
        return make_custom_animal(data)
    return animal_by_id(str(data.get("id") or data.get("animal_id") or "").strip())


def catalog() -> dict[str, Any]:
    return {
        "island": ISLAND_NAME,
        "tree": TREE_NAME,
        "tree_rule": TREE_RULE,
        "regions": REGIONS,
        "region_keys": list(REGIONS),
        "items": ANIMALS,
        "custom_hint": {
            "description": "也可完全自定义角色：物种、名字、性格、世界观自由填写，映射到四区之一。",
            "fields": ["species", "name", "name_en", "personality", "identity", "traits", "props", "appearance", "emoji", "color", "region"],
        },
    }
