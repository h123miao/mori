"""确定性本地决策：无网络、可重放，明确标记 mode_used=local。

只使用传入的本人可见素材：自己的经历/记忆/关系、当前能听见的话、
附近可见同伴、地点与可用公开资讯。不接触整座岛的私密状态，不输出推理过程。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

ACTIONS = ("invite", "accept", "speak", "decline", "leave", "alone")

# 明确拒绝 / 停止信号：一旦听见，本人不再主动搭话。
_DECLINE_WORDS = ("不想聊", "先不聊", "别问了", "我走了", "算了", "不方便", "拒绝", "不用了")
_INVITE_WORDS = ("一起", "要不要", "来吗", "试试", "见过", "聊聊")
_THANKS_WORDS = ("谢谢", "多谢", "帮了", "太好了")
_ARGUE_WORDS = ("不是这样", "我不同意", "误会", "凭什么", "生气")
_TOPIC_WORDS = ("书", "哲学", "历史", "器物", "时事", "理财", "新闻", "读到", "来源")

# 交流以每场 6 至 12 句为参考，允许提前结束：单句决策只产生当前说话者的一句。
MAX_TEXT = 160
MAX_HEARD = 12
MAX_CANDIDATES = 8
MAX_MEMORIES = 8
MAX_TOPICS = 6


def _stable(*parts: Any) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    return str(value or "").strip().replace("\n", " ")[:limit]


def sanitize_heard(lines: Any) -> list[dict[str, str]]:
    """只保留当前能听见的 {actor,text}，剥离其余私有字段。"""
    out: list[dict[str, str]] = []
    if not isinstance(lines, list):
        return out
    for item in lines[-MAX_HEARD:]:
        if not isinstance(item, dict):
            continue
        actor = _text(item.get("actor"), 32)
        text = _text(item.get("text"))
        if actor and text:
            out.append({"actor": actor, "text": text})
    return out


def sanitize_candidates(items: Any) -> list[dict[str, str]]:
    """candidates 仅包含可见的附近对象 {id,name}；不得夹带私密状态。"""
    out: list[dict[str, str]] = []
    if not isinstance(items, list):
        return out
    for item in items[:MAX_CANDIDATES]:
        if not isinstance(item, dict):
            continue
        rid = _text(item.get("id"), 16)
        name = _text(item.get("name"), 32)
        if rid:
            out.append({"id": rid, "name": name or "同伴"})
    return out


def sanitize_topics(items: Any) -> list[dict[str, str]]:
    """公开资讯必须带来源与时间；缺少来源时不能宣称最新。"""
    out: list[dict[str, str]] = []
    if not isinstance(items, list):
        return out
    for item in items[:MAX_TOPICS]:
        if not isinstance(item, dict):
            continue
        title = _text(item.get("title"), 80)
        if not title:
            continue
        source = _text(item.get("source"), 80)
        published = _text(item.get("published_at"), 40)
        out.append({
            "title": title,
            "source": source,
            "published_at": published,
            "has_source": "true" if (source and published) else "false",
        })
    return out


def sanitize_memories(items: Any) -> list[dict[str, str]]:
    """第一组 recall 的最小信息：不得带正文、未来事件或已删除内容。"""
    out: list[dict[str, str]] = []
    if not isinstance(items, list):
        return out
    for item in items[:MAX_MEMORIES]:
        if not isinstance(item, dict):
            continue
        summary = _text(item.get("summary"), 100)
        if summary:
            out.append({
                "id": _text(item.get("id"), 64),
                "summary": summary,
                "source_event_id": _text(item.get("source_event_id"), 64),
            })
    return out


def _visible_material(payload: dict[str, Any]) -> dict[str, Any]:
    """收敛到本人可见素材，作为 local 与 live 共用的输入边界。"""
    return {
        "profile": payload.get("profile") if isinstance(payload.get("profile"), dict) else {},
        "memories": sanitize_memories(payload.get("memories")),
        "relationship": payload.get("relationship") if isinstance(payload.get("relationship"), dict) else {},
        "candidates": sanitize_candidates(payload.get("candidates")),
        "place": _text(payload.get("place"), 60),
        "public_topics": sanitize_topics(payload.get("public_topics")),
        "heard_lines": sanitize_heard(payload.get("heard_lines")),
    }


def estimate_tokens(material: dict[str, Any], text: str) -> dict[str, int]:
    """本地估算，不与真实上游回传混用；按字符数粗估，明确标注 local。"""
    try:
        size = len(json.dumps(material, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        size = 0
    return {
        "input_tokens": max(1, (size + 1) // 2),
        "output_tokens": max(1, (len(text) + 1) // 2),
    }


def _habit_hint(profile: dict[str, Any], memories: list[dict[str, str]]) -> str:
    """从具体经历、动物习性、眼前反馈形成习惯，不用性格标签覆盖经历。"""
    nodes = profile.get("nodes") if isinstance(profile.get("nodes"), list) else []
    if nodes:
        last = nodes[-1]
        if isinstance(last, dict) and last.get("text"):
            return _text(last.get("text"), 60)
    if profile.get("item"):
        return f"随身带着{_text(profile.get('item'), 40)}"
    if memories:
        return f"想起{_text(memories[0]['summary'], 50)}"
    return "先在原地停一会儿"


def local_decide(payload: dict[str, Any], material: dict[str, Any] | None = None) -> dict[str, Any]:
    """返回契约字段 {action,target_ids,text,usage,mode_used}，可附加降级原因。"""
    m = material or _visible_material(payload)
    heard = m["heard_lines"]
    candidates = m["candidates"]
    topics = m["public_topics"]
    rel = m["relationship"]
    profile = m["profile"]
    place = m["place"] or "这里"

    last_text = " ".join(x["text"] for x in heard)
    last_actor = heard[-1]["actor"] if heard else ""
    seed = _stable(payload.get("user_id"), payload.get("world_id"), payload.get("branch_id"),
                   payload.get("resident_id"), payload.get("at"), payload.get("request_id"), m)
    pick = int(seed[:8], 16)

    caution = 0.5
    closeness = 0.0
    try:
        caution = min(1.0, max(0.0, float(rel.get("caution", 0.5))))
        closeness = min(1.0, max(0.0, float(rel.get("closeness", 0.0))))
    except (TypeError, ValueError):
        pass

    action = "speak"
    target_ids: list[str] = []
    habit = _habit_hint(profile, m["memories"])

    # 提前离开 / 独处：额度低、听得太久或明确被拒绝后不再主动。
    if any(w in last_text for w in _DECLINE_WORDS) and caution >= 0.4:
        action = "decline"
        text = f"我在{place}听见了，就不多问了；{habit}。"
    elif rel.get("last_decision") == "decline" or caution >= 0.85:
        action = "alone"
        text = f"我先自己待一会儿，{habit}。"
    elif len(heard) >= 10 or (payload.get("remaining_tokens") is not None
                              and isinstance(payload.get("remaining_tokens"), (int, float))
                              and 0 < payload["remaining_tokens"] < 60):
        action = "leave"
        text = f"今天先到这里，我在{place}记下这几句就回去。"
    elif not candidates:
        action = "alone"
        text = f"{place}这会儿只有我，{habit}。"
    elif "scene_turn" in payload:
        turn = int(payload["scene_turn"])
        peer = next((c for c in candidates if c["id"] == last_actor), candidates[0])
        target_ids = [peer["id"]]
        subject = {"荷叶渡口":"被水冲得透亮的小石头", "岛民学校":"一张没署名的书签",
                   "花房":"刚冒芽的薄荷", "古树星空图书馆":"本地星图", "松果咖啡馆":"最后一块松子饼",
                   "风车运动场":"掉在跑道边的风筝", "星粒天文台":"天边那颗亮星",
                   "浅水餐厅":"一份新出的甜品"}.get(place, "一张手绘小岛地图")
        if turn == 0:
            action = "invite"
            greeting = "又见面啦" if rel.get("evidence_ids") else "你好呀"
            text = f"{peer['name']}，{greeting}！我刚在{place}发现了{subject}。"
        elif turn == 1:
            action = "accept"
            text = f"咦，{subject}？我刚才居然没注意到。带我看看吧！"
        elif turn == 2:
            text = ("我也看到了！要不要画进今天的手账？" if len(candidates)>1
                    else "就在那边！我想把它画下来，你帮我想个标题吧。")
        elif turn == 3:
            text = f"叫《{place}的小秘密》怎么样？" if pick % 2 else "我想到了，就叫《差一点错过》！"
        elif turn == 4:
            text = "喜欢！我来画，你来写字，分工刚刚好。" if pick % 2 else "就用这个吧，我再画上我们几个的脚印。"
        else:
            text = f"好，画完给{peer['name']}也留一份。" if len(candidates)>1 else "好呀，下次见面记得带给我看！"
    elif any(w in last_text for w in _INVITE_WORDS) and last_actor:
        action = "accept"
        target_ids = [candidates[0]["id"]]
        text = f"我听见{last_actor}那句了，好啊，就在{place}一起待会儿。"
    elif any(w in last_text for w in _THANKS_WORDS) or any(w in last_text for w in _ARGUE_WORDS):
        action = "speak"
        target_ids = [candidates[0]["id"]]
        text = f"我在{place}接一句：先按刚才发生的事说清楚，别急着下结论。"
    elif len(candidates) > 1 and len(heard) >= 3:
        action = "speak"  # 群聊：仍只替当前说话者生成一句
        target_ids = [c["id"] for c in candidates[:3]]
        text = f"你们都在{place}，我插一句：{habit}。"
    elif any(w in last_text for w in _TOPIC_WORDS) or topics:
        # 转移话题：只谈有来源的公开资讯；无来源不宣称最新。
        sourced = [t for t in topics if t["has_source"] == "true"]
        if sourced:
            t = sourced[pick % len(sourced)]
            topic = f"{t['title']}（来源 {t['source']}，{t['published_at']}）"
        else:
            topic = "之前读到的一段旧文字，来源还没记全"
        action = "speak"
        target_ids = [candidates[0]["id"]]
        text = f"换个话题吧，我在{place}想起{topic}，不急着说它是不是最新。"
    elif closeness < 0.2 and caution >= 0.5:
        action = "invite"  # 陌生人也可以相识，不依赖岛主在线或搭子身份
        target_ids = [candidates[0]["id"]]
        text = f"我在{place}第一次见{candidates[0]['name']}，先问一句：你常来这边吗？"
    else:
        target_ids = [candidates[0]["id"]]
        text = f"我在{place}接一句，{habit}。"

    text = _text(text)
    usage = estimate_tokens(m, text)
    out: dict[str, Any] = {
        "action": action,
        "target_ids": target_ids,
        "text": text,
        "usage": usage,
        "mode_used": "local",
    }
    if action in ("decline", "leave", "alone"):
        out["ends_round"] = True
    return out


def prompt_material(payload: dict[str, Any]) -> dict[str, Any]:
    """供 companion 侧构造内容数据：与 local 使用同一套可见性收敛。"""
    return _visible_material(payload)
