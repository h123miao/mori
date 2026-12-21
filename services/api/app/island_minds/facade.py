"""第十二轮第二组内部门面：``async decide`` 与 ``reflect``。

契约（见《统一联调约定.md》）：
- 模块级函数，参数统一一个 dict，返回可 JSON 序列化的 dict。
- 回执 ``{ok:true,data:{...}}``；失败 ``{ok:false,error:{code,message,retryable}}``。
- 共用字段：user_id / world_id / branch_id / resident_id / at / request_id。
- 内部接口不直接暴露到公网；user_id 由认证会话取得，不接受任意他人账号。
- 不得把原始异常、密钥、私聊、健康原文写入日志或回执。

设计要点
--------
* decide 只替**一位**居民生成下一步的一句内容；不预写双方整段对白。
* live 走 companion 独立 APIRouter；失败/超时/无凭据均可区分并降级为 local。
* reflect 完全本地、可重放：只用当事人知道的事实，客观事实一致，
  感受与后续意愿允许两人不同。
* 幂等键含 user_id/world_id/branch_id/resident_id/request_id，跨账号、跨分支不串篇。
"""
from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from typing import Any

from . import bridge, local, relations

logger = logging.getLogger("mori.api.island_minds")

COMMON_FIELDS = ("user_id", "world_id", "branch_id", "resident_id", "at", "request_id")
_ACTIONS = frozenset(local.ACTIONS)
_CACHE_MAX = 512
_DECIDE_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_COUNTERS = {"decide": 0, "live": 0, "local": 0, "degraded": 0, "reflect": 0}
_PRIVATE_OUTPUT_KEYS = frozenset({
    "reasoning", "thinking", "analysis", "chain_of_thought", "cot",
    "internal_reasoning", "raw", "prompt", "api_key",
})


def ok(data: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "data": data}


def err(code: str, message: str, retryable: bool = False) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message, "retryable": retryable}}


def diagnostics() -> dict[str, Any]:
    """只读诊断：便于测试核对重复查看不增加模型调用数。"""
    return {"counters": dict(_COUNTERS), "cache_size": len(_DECIDE_CACHE)}


def reset_diagnostics() -> None:
    _COUNTERS.update({"decide": 0, "live": 0, "local": 0, "degraded": 0, "reflect": 0})
    _DECIDE_CACHE.clear()


def _cache_key(payload: dict[str, Any]) -> str:
    return "|".join(str(payload.get(k) or "") for k in COMMON_FIELDS)


def _validate_common(payload: dict[str, Any]) -> str | None:
    for key in COMMON_FIELDS:
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            return f"missing_{key}"
    at = str(payload["at"])
    if "+08:00" not in at and not at.endswith("Z"):
        return "invalid_at_timezone"
    return None


def _sanitize_live(raw: dict[str, Any], material: dict[str, Any]) -> dict[str, Any] | None:
    """只保留契约白名单字段；过滤模型内部推理与越界 target_ids。"""
    if not isinstance(raw, dict):
        return None
    action = raw.get("action")
    if action not in _ACTIONS:
        return None
    allowed = {c["id"] for c in material["candidates"]}
    targets = raw.get("target_ids") if isinstance(raw.get("target_ids"), list) else []
    targets = [str(t) for t in targets if str(t) in allowed][:local.MAX_CANDIDATES]
    if action in ("invite", "accept", "speak", "decline") and not targets and allowed:
        return None
    text = local._text(raw.get("text"))
    if not text:
        return None
    usage_raw = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
    usage = {
        "input_tokens": max(0, int(usage_raw.get("input_tokens") or 0)),
        "output_tokens": max(0, int(usage_raw.get("output_tokens") or 0)),
    }
    out = {
        "action": action,
        "target_ids": targets,
        "text": text,
        "usage": usage,
        "mode_used": "live",
    }
    for key in _PRIVATE_OUTPUT_KEYS:
        out.pop(key, None)
    return out


async def decide(payload: dict[str, Any]) -> dict[str, Any]:
    """替当前 resident_id 决定下一步；mode=local/live。"""
    if not isinstance(payload, dict):
        return err("invalid_payload", "payload 必须是对象")
    problem = _validate_common(payload)
    if problem:
        return err(problem, "缺少共用字段或时间格式不符合北京时间约定")
    mode = payload.get("mode", "local")
    if mode not in ("local", "live"):
        return err("invalid_mode", "mode 只能是 local 或 live")

    key = _cache_key(payload)
    if key in _DECIDE_CACHE:
        cached = _DECIDE_CACHE[key]
        _DECIDE_CACHE.move_to_end(key)
        return ok(dict(cached))
    _COUNTERS["decide"] += 1

    material = local.prompt_material(payload)
    remaining = payload.get("remaining_tokens")
    try:
        quota = int(remaining) if remaining is not None else 4096
    except (TypeError, ValueError):
        quota = 4096

    result: dict[str, Any]
    if quota <= 0:
        # 额度用完：不触发付费模型，明确区分降级原因。
        _COUNTERS["local"] += 1
        _COUNTERS["degraded"] += 1
        text = local._text(f"我在{material['place'] or '这里'}先不说话，把刚才听见的记下来。")
        result = {
            "action": "alone", "target_ids": [], "text": text,
            "usage": {"input_tokens": 0, "output_tokens": 0},
            "mode_used": "local", "degraded_reason": "quota_exhausted", "ends_round": True,
        }
    elif mode == "live":
        _COUNTERS["live"] += 1
        # 网络调用放到线程，避免阻塞事件循环。
        upstream = await asyncio.to_thread(bridge.live_decide, payload, material)
        if upstream.get("ok"):
            parsed = _sanitize_live(upstream.get("data") or {}, material)
            if parsed is not None:
                result = parsed
            else:
                _COUNTERS["degraded"] += 1
                result = local.local_decide(payload, material)
                result["degraded_reason"] = "invalid_upstream_output"
        else:
            _COUNTERS["degraded"] += 1
            result = local.local_decide(payload, material)
            result["degraded_reason"] = str(upstream.get("code") or "upstream_error")
    else:
        _COUNTERS["local"] += 1
        result = local.local_decide(payload, material)

    # 成长方向可尝试 / 迟疑 / 拒绝，不以性格标签覆盖原有经历。
    growth = payload.get("growth_direction")
    if isinstance(growth, str) and growth.strip():
        stance = ("hesitant" if relations.clamp01(material["relationship"].get("caution"), 0.5) >= 0.7
                  else "try")
        result["growth_stance"] = stance
        result["growth_direction"] = local._text(growth, 60)

    _DECIDE_CACHE[key] = dict(result)
    if len(_DECIDE_CACHE) > _CACHE_MAX:
        _DECIDE_CACHE.popitem(last=False)
    return ok(dict(result))


# ---------------------------------------------------------------------------
# reflect：不联网、可重放的本地函数
# ---------------------------------------------------------------------------

_POSITIVE = ("谢谢", "帮", "一起", "别担心", "送", "扶", "找到", "好啊")
_NEGATIVE = ("误会", "不是这样", "我不同意", "生气", "吵", "凭什么")
_DECLINE = ("不想聊", "先不聊", "算了", "我走了", "不方便", "拒绝")
_INVITE = ("一起", "要不要", "来吗", "常来", "试试")


def _visible_lines(event: dict[str, Any], resident_id: str, actors: set[str]) -> list[dict[str, str]]:
    """只保留当事人确实能听见的话；旁观者不会被写成当事人。"""
    out: list[dict[str, str]] = []
    lines = event.get("lines") if isinstance(event.get("lines"), list) else []
    for item in lines:
        if not isinstance(item, dict):
            continue
        actor = str(item.get("actor") or "")
        if actor not in actors:
            continue
        visible_to = item.get("visible_to")
        if isinstance(visible_to, list) and resident_id not in {str(x) for x in visible_to}:
            continue
        if event.get("visibility") == "private":
            private_to = event.get("private_to")
            if isinstance(private_to, list) and resident_id not in {str(x) for x in private_to}:
                continue
        text = local._text(item.get("text"))
        if actor and text:
            out.append({"actor": actor, "text": text})
    return out[:local.MAX_HEARD]


def _tone(lines: list[dict[str, str]], resident_id: str) -> str:
    """本人听见的内容决定感受；不同叙述者听到的投影不同，感受允许不同。"""
    own = " ".join(x["text"] for x in lines)
    if any(w in own for w in _DECLINE):
        return "declined"
    if any(w in own for w in _NEGATIVE):
        return "uneasy"
    if any(w in own for w in _POSITIVE):
        return "warm"
    if any(w in own for w in _INVITE):
        return "curious"
    return "neutral"


def _apply_tone(rel: dict[str, Any], tone: str) -> dict[str, Any]:
    """关系变化只由确实发生的互动驱动；允许完全不变。"""
    d_trust = d_close = d_caution = d_will = 0.0
    if tone == "warm":
        d_trust, d_close, d_caution, d_will = 0.08, 0.06, -0.05, 0.10
        rel["feeling"] = "warm"
    elif tone == "curious":
        d_close, d_will = 0.04, 0.06
        rel["feeling"] = "curious"
    elif tone == "uneasy":
        d_trust, d_caution, d_will = -0.04, 0.08, -0.08
        rel["feeling"] = "uneasy"
    elif tone == "declined":
        d_caution, d_will = 0.05, -0.15
        rel["feeling"] = "reserved"
        rel["stop_invite"] = True
    rel["trust"] = relations.clamp01(relations.clamp01(rel["trust"]) + d_trust)
    rel["closeness"] = relations.clamp01(relations.clamp01(rel["closeness"]) + d_close)
    rel["caution"] = relations.clamp01(relations.clamp01(rel["caution"], 0.5) + d_caution)
    rel["next_willingness"] = relations.clamp01(
        relations.clamp01(rel["next_willingness"], 0.5) + d_will, 0.5
    )
    return rel


def _diary_excerpt(event: dict[str, Any], resident_id: str, peer: str,
                   lines: list[dict[str, str]], rel: dict[str, Any], tone: str) -> str:
    """第一人称片段：客观事实一致，感受与后续意愿独立。"""
    place = local._text(event.get("place"), 40) or "这里"
    at = local._text(event.get("at"), 40)
    title = local._text(event.get("title"), 60)
    heard = next((x["text"] for x in lines if x["actor"] == peer), "") or \
        next((x["text"] for x in lines), "")
    feeling = {
        "warm": "心里松了一下", "curious": "有点想多问一句", "uneasy": "有点没说透",
        "declined": "就把话收住了", "neutral": "没觉得特别",
    }.get(tone, "没觉得特别")
    willing = "下次还愿意再遇见" if relations.clamp01(rel["next_willingness"], 0.5) >= 0.5 else "下次先缓一缓"
    parts = [f"我在{place}"]
    if at:
        parts.append(f"（{at[11:16]}）")
    parts.append(f"遇到{peer}。")
    if title and place not in title:
        parts.append(f"那天有场{title}。")
    if heard:
        heard = local._text(heard, 70).rstrip("。！？!?")
        parts.append(f"我听见{peer}说「{heard}」。")
    parts.append(f"我{feeling}，{willing}。")
    return local._text("".join(parts), 240)


def reflect(payload: dict[str, Any]) -> dict[str, Any]:
    """同步、不联网、可重放的反思；只用当事人知道的事实。"""
    if not isinstance(payload, dict):
        return err("invalid_payload", "payload 必须是对象")
    problem = _validate_common(payload)
    if problem:
        return err(problem, "缺少共用字段或时间格式不符合北京时间约定")
    event = payload.get("event")
    if not isinstance(event, dict):
        return err("missing_event", "reflect 需要 event 对象")
    event_id = str(event.get("event_id") or event.get("id") or "")
    if not event_id:
        return err("missing_event_id", "事件必须用 event_id 关联，不按时分或昵称匹配")
    actors_raw = event.get("actors") if isinstance(event.get("actors"), list) else []
    actors = {str(x) for x in actors_raw if isinstance(x, (str, int))}
    resident_id = str(payload["resident_id"])
    if resident_id not in actors:
        # 非参与者不生成个人反思，也不暴露事件内容。
        return err("not_participant", "该居民未参与此事件，不生成反思")
    _COUNTERS["reflect"] += 1

    lines = _visible_lines(event, resident_id, actors)
    objective = {
        "event_id": event_id,
        "at": local._text(event.get("at"), 40),
        "place": local._text(event.get("place"), 60),
        "region": local._text(event.get("region"), 60),
        "title": local._text(event.get("title"), 80),
        "actors": sorted(actors),
    }
    tone = _tone(lines, resident_id)

    # 事件投影里实际接触到的对手方（去掉自己），逐一构造双向变化。
    peers = [str(x) for x in actors_raw if isinstance(x, (str, int)) and str(x) != resident_id]
    raw_rel = payload.get("relationship")
    rel_map: dict[str, dict[str, Any]] = {}
    if isinstance(raw_rel, list):
        for item in raw_rel:
            if isinstance(item, dict) and item.get("to_id"):
                rel_map[str(item["to_id"])] = item
    elif isinstance(raw_rel, dict):
        to_id = raw_rel.get("to_id")
        if to_id:
            rel_map[str(to_id)] = raw_rel
        else:
            # 未指明方向时按当事人->第一个接触方解释。
            if peers:
                rel_map[peers[0]] = raw_rel

    memories = local.sanitize_memories(payload.get("memories"))
    profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
    peer_profiles = payload.get("peer_profiles") if isinstance(payload.get("peer_profiles"), dict) else {}

    relationships: list[dict[str, Any]] = []
    for peer in peers:
        rel = relations.normalize_relation(rel_map.get(peer), resident_id, peer)
        rel = _apply_tone(rel, tone)
        relations.add_evidence(rel, event_id)
        # 昵称只在证据可追溯、场合明确时出现。
        if rel.get("nickname") is None and relations.nickname_allowed(rel, event_id, "private"):
            candidate = next((local._text(x.get("nickname"), 24) for x in lines
                              if isinstance(x, dict) and x.get("nickname")), "")
            if candidate:
                rel["nickname"] = candidate
                rel["nickname_scope"] = "private"
        if relations.romance_allowed(profile, peer_profiles.get(peer), rel):
            rel["bond_hint"] = "close_bond"  # 只描述倾向，不预先配对、不设恋爱率
        relationships.append(relations.project_relation(rel))

    primary = relationships[0] if relationships else relations.project_relation(
        relations.blank_relation(resident_id, resident_id)
    )
    peer_name = local._text((payload.get("candidate_names") or {}).get(peers[0], peers[0]), 32) \
        if peers else "自己"
    excerpt = _diary_excerpt(event, resident_id, peer_name, lines,
                             relations.normalize_relation(rel_map.get(peers[0]) if peers else None,
                                                          resident_id, peers[0] if peers else resident_id),
                             tone)
    importance = relations.clamp01(0.25 + (0.2 if tone in ("warm", "uneasy", "declined") else 0.0)
                                   + (0.1 if memories else 0.0), 0.25)
    tone_cn = {
        "warm": "心里松了一下", "curious": "有点想多问一句", "uneasy": "有点没说透",
        "declined": "把话收住了", "neutral": "没觉得特别",
    }.get(tone, "没觉得特别")
    memory = {
        "summary": local._text(
            f"我在{objective['place'] or '这里'}和{peer_name}有一次{objective['title'] or '相遇'}；我{tone_cn}。", 160
        ),
        "importance": importance,
        "source_ids": [event_id],
    }
    return ok({
        "relationship": primary,
        "relationships": relationships,
        "memory": memory,
        "diary_excerpt": excerpt,
        "objective_facts": objective,
        "sources": {
            "event_id": event_id,
            "evidence_ids": [event_id],
            "line_actors": sorted({x["actor"] for x in lines}),
            "heard_count": len(lines),
        },
        "resident_id": resident_id,
        "tone": tone,
        "mode_used": "local",
        "readonly": True,
        "note": "本地可重放；客观事实一致，感受与后续意愿按当事人独立计算。",
    })
