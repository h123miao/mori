"""第十二轮：性格成长系统。

设计原则：
- 专业能力恒定：生理搭子永远擅长理性分析，心理搭子永远擅长情感沟通。
  这是不可变的 baseline，不随互动改变。
- 可成长项（随交流缓慢变化）：说话习惯、幽默程度、表达方式、兴趣偏好、
  对用户熟悉程度、与其他动物关系。变化有上限、有下限、可解释，绝不跳变。
- 反模板：提供基于「互动序号 + 主题 + 相识程度」的表达变体选择器，
  避免固定问候、重复安慰、机械建议。每次从多个措辞里按确定性散列挑选，
  并去重最近的问候语。
- 虚构生活：搭子可讲自己今天遇到的原住民与趣事；所有内容标记 fictional，
  与真实新闻（topic_candidates，需 source/url）严格区分。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Depends

from . import store
from .auth import current_user, fail

router = APIRouter()

# 专业能力：恒定基线，任何成长都不修改。
EXPERTISE = {
    "physical": (
        "理性分析：先陈述可核对的事实，标注来源与不确定性，再给可执行建议；缺数据只询问不下结论。",
        "擅长：运动、睡眠、穿戴读数的解读与短期行动跟进。",
    ),
    "psychological": (
        "情感沟通：先复述感受，区分用户表达/设备读数/虚构内容，善提问，不替用户下结论。",
        "擅长：倾听日常、情绪梳理、有来源的兴趣话题与日记整理。",
    ),
}

GROWABLE = ("speech_habit", "humor", "expression", "interest_preference", "familiarity", "island_relations")
# 可成长项取值域（离散档位，避免跳变）。
LEVELS = {
    "humor": ("克制", "偶尔调侃", "轻松幽默", "爱开玩笑"),
    "expression": ("简洁", "条理分明", "温和展开", "细腻生动"),
    "familiarity": ("初识", "熟悉", "很熟", "默契"),
    "speech_habit": ("礼貌正式", "自然平和", "带口头禅", "亲近随和"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS personality_state (
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    interactions INTEGER NOT NULL DEFAULT 0,
    humor INTEGER NOT NULL DEFAULT 0,
    expression INTEGER NOT NULL DEFAULT 0,
    familiarity INTEGER NOT NULL DEFAULT 0,
    speech_habit INTEGER NOT NULL DEFAULT 0,
    interest_json TEXT NOT NULL DEFAULT '[]',
    relations_json TEXT NOT NULL DEFAULT '{}',
    recent_greetings TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(user_id, role)
);
"""


def initialize() -> None:
    with store.db() as conn:
        conn.executescript(SCHEMA)


def _default(user_id: str, role: str) -> dict[str, Any]:
    return {
        "user_id": user_id, "role": role, "interactions": 0,
        "humor": 0, "expression": 0, "familiarity": 0, "speech_habit": 0,
        "interest_json": "[]", "relations_json": "{}", "recent_greetings": "[]",
        "updated_at": store.now_iso(),
    }


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    d["expertise"] = list(EXPERTISE[d["role"]])
    d["trait_levels"] = {
        "humor": LEVELS["humor"][min(d["humor"], 3)],
        "expression": LEVELS["expression"][min(d["expression"], 3)],
        "familiarity": LEVELS["familiarity"][min(d["familiarity"], 3)],
        "speech_habit": LEVELS["speech_habit"][min(d["speech_habit"], 3)],
    }
    return d


def get_state(user_id: str, role: str) -> dict[str, Any]:
    if role not in EXPERTISE:
        fail(400, "invalid_role", "角色不合法")
    with store.db() as conn:
        r = conn.execute("SELECT * FROM personality_state WHERE user_id=? AND role=?",
                         (user_id, role)).fetchone()
        return _row(r) if r else _row(_default(user_id, role))


def observe(user_id: str, role: str, *, topic: str = "", liked: bool = True,
            met_animal: str | None = None) -> dict[str, Any]:
    """一次互动后的成长推进。专业能力不变；可成长项按互动数缓慢升档（封顶 3）。"""
    if role not in EXPERTISE:
        fail(400, "invalid_role", "角色不合法")
    with store.db() as conn:
        r = conn.execute("SELECT * FROM personality_state WHERE user_id=? AND role=?",
                         (user_id, role)).fetchone()
        st = dict(r) if r else _default(user_id, role)
        n = int(st["interactions"]) + 1
        st["interactions"] = n
        # 每 8 次互动升一档，最多到 3（缓慢、有上限）。
        tier = min(3, n // 8)
        st["familiarity"] = tier
        st["humor"] = min(3, max(0, tier - 1))
        st["expression"] = tier
        st["speech_habit"] = min(3, tier)
        # 兴趣偏好：主题被喜欢则纳入，去重，最多 8 个。
        interests = json.loads(st["interest_json"] or "[]")
        if liked and topic and topic not in interests and len(interests) < 8:
            interests.append(topic[:20])
        st["interest_json"] = json.dumps(interests, ensure_ascii=False)
        # 岛民关系：见面次数累积，关系从「初识」到「老朋友」。
        relations = json.loads(st["relations_json"] or "{}")
        if met_animal:
            cnt = int(relations.get(met_animal, 0)) + 1
            relations[met_animal] = cnt
        st["relations_json"] = json.dumps(relations, ensure_ascii=False)
        st["updated_at"] = store.now_iso()
        conn.execute(
            "INSERT INTO personality_state(user_id,role,interactions,humor,expression,familiarity,"
            "speech_habit,interest_json,relations_json,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id,role) DO UPDATE SET interactions=excluded.interactions, humor=excluded.humor, "
            "expression=excluded.expression, familiarity=excluded.familiarity, "
            "speech_habit=excluded.speech_habit, interest_json=excluded.interest_json, "
            "relations_json=excluded.relations_json, updated_at=excluded.updated_at",
            (user_id, role, st["interactions"], st["humor"], st["expression"], st["familiarity"],
             st["speech_habit"], st["interest_json"], st["relations_json"], st["updated_at"]),
        )
        return _row(conn.execute("SELECT * FROM personality_state WHERE user_id=? AND role=?",
                                 (user_id, role)).fetchone())


# 反模板措辞池：按 (角色, 类型, 序号) 确定性选择，且避免最近 N 次重复。
_OPENERS = {
    "physical": [
        "先把已知的记录摆出来。", "我看了下目前的情况。", "按你给的信息，", "别急，我们一条条看。",
        "数据先放这儿。", "关于这件事，我看到的是。",
    ],
    "psychological": [
        "我听到你说了。", "嗯，这件事听起来不轻松。", "先慢一点，我在。", "你愿意说，我就认真听。",
        "这句话里有点累。", "我在意的是你刚才的感受。",
    ],
}
_COMFORTS = {
    "physical": ["按自己的节奏来就好。", "有变化我们再一起看。", "别硬撑，休息也是安排。"],
    "psychological": ["这没什么好急的。", "你的感受是被允许的。", "慢慢说，不急着下结论。"],
}
_ADVICE = {
    "physical": ["要不要先记一笔，明天再回看？", "先做一个最小动作试试。", "把不确定的部分标出来。"],
    "psychological": ["你想先从哪一部分说起？", "如果愿意，可以写下来。", "先照顾好今天的自己。"],
}


def _pick(pool: list[str], key: str) -> str:
    idx = int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16) % len(pool)
    return pool[idx]


def expression_variant(user_id: str, role: str, *, kind: str = "opener", turn: int = 0) -> dict[str, Any]:
    """返回去模板化的表达变体，并记录最近问候以防重复。"""
    if role not in EXPERTISE or kind not in ("opener", "comfort", "advice"):
        fail(400, "invalid_input", "角色或类型不合法")
    pools = {"opener": _OPENERS, "comfort": _COMFORTS, "advice": _ADVICE}[kind]
    st = get_state(user_id, role)
    recent = json.loads(st["recent_greetings"] or "[]")
    pool = pools[role]
    chosen = _pick(pool, f"{user_id}|{role}|{kind}|{turn}")
    if kind == "opener" and chosen in recent:
        for candidate in pool:
            if candidate not in recent:
                chosen = candidate
                break
    if kind == "opener":
        recent = (recent + [chosen])[-3:]
        with store.db() as conn:
            conn.execute("UPDATE personality_state SET recent_greetings=? WHERE user_id=? AND role=?",
                         (json.dumps(recent, ensure_ascii=False), user_id, role))
    return {"role": role, "kind": kind, "variant": chosen,
            "expertise_unchanged": list(EXPERTISE[role]),
            "note": "确定性选择 + 最近问候去重；专业能力恒定。"}


def fictional_share(user_id: str, role: str, *, animal: str = "牙牙", turn: int = 0) -> dict[str, Any]:
    """搭子分享的虚构生活片段，明确标记 fictional，不与真实新闻混淆。"""
    st = get_state(user_id, role)
    familiarity = st["familiarity"]
    scenes = (
        f"今天在森愿树下遇见{animal}，它讲了件趣事。",
        f"路过花田时想起你上次说的话。",
        f"傍晚的水湾很安静，我捡了一颗好看的石头。",
        f"夜里整理笔记，发现白天忽略的小细节。",
    )
    text = _pick(scenes, f"{user_id}|{role}|{turn}")
    return {"role": role, "text": text, "fictional": True,
            "distinction": "这是搭子虚构的岛上生活，不是真实新闻，也不是你的个人记录。",
            "familiarity_level": LEVELS["familiarity"][min(familiarity, 3)]}


@router.get("/personality/{role}")
def api_state(role: str, user: dict = Depends(current_user)) -> dict[str, Any]:
    return get_state(user["user_id"], role)


@router.post("/personality/{role}/observe")
def api_observe(role: str, payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return observe(user["user_id"], role, topic=payload.get("topic", ""),
                   liked=bool(payload.get("liked", True)), met_animal=payload.get("met_animal"))


@router.get("/personality/{role}/variant")
def api_variant(role: str, kind: str = "opener", turn: int = 0,
                user: dict = Depends(current_user)) -> dict[str, Any]:
    return expression_variant(user["user_id"], role, kind=kind, turn=turn)


@router.get("/personality/{role}/fictional")
def api_fictional(role: str, animal: str = "牙牙", turn: int = 0,
                  user: dict = Depends(current_user)) -> dict[str, Any]:
    return fictional_share(user["user_id"], role, animal=animal, turn=turn)
