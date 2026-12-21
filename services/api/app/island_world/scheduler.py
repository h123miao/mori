"""后台生活调度器：只决定相遇条件，由居民自己决定说什么。

- 每天最多 32 场常规交流，按居民意愿动态分配，允许少用；一次多人活动计一场。
- 重试/并发不重复（稳定 request_id + UNIQUE 约束）；用户主动聊天不计入后台场次。
- 预算同时限制实际 Token、调用次数及费用；余额耗尽时停止，不透支、不伪造。
- 调度器不生成台词：逐个询问第二组 decide；reflect 只做本地可重放投影。
- 第三组是事件/关系/可展示日记的唯一写入方；记忆写入经幂等发件箱派发，失败可恢复。
- 旁观（GET/view=observer）只读，不触发生成、不改变好感。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from .. import store as base_store
from . import config as cfg
from . import facades, store as ws

# 活动种类：跨区出行、独处、公共/私人交流、多人活动、搬家、社团、工作变化、开店、社区活动。
KINDS = ("alone", "public", "private", "group", "travel", "move", "club", "job", "shop", "community")
ACTIVITY_LABELS = dict(alone="歇脚", public="偶遇", private="悄悄话", group="小聚",
                       travel="散步", move="整理新家", club="社团活动", job="下班路上",
                       shop="小店见闻", community="邻里活动")
PUBLIC_KINDS = frozenset({"public", "group", "community", "club", "shop"})


def _seed(*parts: str) -> int:
    return int(hashlib.sha256("|".join(parts).encode()).hexdigest()[:12], 16)


def _usage_cost(usage: dict[str, Any] | None) -> tuple[int, int, float]:
    usage = usage or {}
    tin = int(usage.get("input_tokens", 0) or 0)
    tout = int(usage.get("output_tokens", 0) or 0)
    cost = (tin / 1_000_000) * cfg.PRICE_IN_PER_M + (tout / 1_000_000) * cfg.PRICE_OUT_PER_M
    return tin, tout, round(cost, 6)


def willingness(world_id: str, resident_id: str, mode: str) -> float:
    """意愿来自第一组 facade 的公开资料；缺失时正式模式不静默回退。"""
    try:
        life = facades.life_facade(mode)
        r = facades.call(life.bootstrap, {"user_id": world_id.removeprefix("world-"), "world_id": world_id,
                                          "resident_id": resident_id, "overrides": {}})
        if r["ok"]:
            profile = (r["data"] or {}).get("profile") or {}
            value = profile.get("willingness")
            if isinstance(value, (int, float)):
                return max(0.0, min(1.0, float(value)))
            return 0.85
    except facades.FacadeUnavailable:
        if mode == "live":
            raise
    return 0.85


def _candidates(world_id: str, branch_id: str, day: str, limit: int,
                mode: str, places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """确定性相遇条件：同一 world/branch/day 重复调用得到同一组候选。"""
    base = _seed(world_id, branch_id, day)
    enabled = [p for p in places if p["enabled"]] or [dict(p, enabled=True) for p in cfg.DEFAULT_PLACES]
    ids = list(cfg.RESIDENT_IDS)
    out: list[dict[str, Any]] = []
    for slot in range(limit):
        rnd = _seed(str(base), str(slot))
        start = 6 * 60 + 30 + slot * 30  # 06:30 起每 30 分钟
        hhmm = f"{start // 60:02d}:{start % 60:02d}"
        place = enabled[rnd % len(enabled)]
        # 意愿动态分配：不足则跳过该场（允许少用），不按上限补齐。
        a = ids[(rnd + slot * 3) % 16]
        b = ids[(rnd // 7 + slot * 5 + 1) % 16]
        if a == b:
            b = ids[(ids.index(a) + 1) % 16]
        actors = [a, b]
        if slot % 7 == 3:
            actors.append(ids[(rnd // 13) % 16])
            actors = list(dict.fromkeys(actors))
        if len(actors) > 1 and a in cfg.BY_ID:
            try:
                if ((rnd % 100) / 100.0) > willingness(world_id, a, mode):
                    continue
            except facades.FacadeUnavailable:
                raise
        kind = KINDS[(rnd // 17 + slot) % len(KINDS)]
        visibility = "public" if kind in PUBLIC_KINDS else "private"
        # 地点开放时间：不在开放时段的候选跳过，出行耗时只记录不真的等待。
        if not (place["open"] <= hhmm <= place["close"]):
            continue
        known = list(cfg.ALL_RESIDENT_IDS) if visibility == "public" else sorted(set(actors) | {a, b})
        out.append({
            "slot": slot, "hhmm": hhmm, "place": place, "actors": actors,
            "kind": kind, "visibility": visibility, "known_to": known,
        })
    return out


def _check_budget(q: dict[str, Any], token_limit: int, max_calls: int, max_cost: float,
                   tin: int = 0, tout: int = 0, calls: int = 0, cost: float = 0.0) -> str | None:
    if q["used"] >= q["limit"]:
        return "daily_limit"
    if q["tokens_in"] + q["tokens_out"] + tin + tout > token_limit:
        return "token_budget"
    if q["calls"] + calls > max_calls:
        return "call_budget"
    if q["estimated_cny"] + cost > max_cost:
        return "cost_budget"
    return None


def run_day(world_id: str, branch_id: str, day: str, **kwargs: Any) -> dict[str, Any]:
    if kwargs.get("mode", "local") != "local":
        return {"ok": False, "error": {"code": "paid_simulation_disabled", "message": "未启用批量付费调度", "retryable": False}}
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        with asyncio.Runner() as runner, base_store.island_transaction():
            return _run_day(world_id, branch_id, day, runner=runner, **kwargs)
    with ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(run_day, world_id, branch_id, day, **kwargs).result()


def _run_day(world_id: str, branch_id: str, day: str, *, runner: asyncio.Runner, mode: str = "local",
            token_limit: int | None = None, max_calls: int | None = None,
            max_cost: float | None = None, event_limit: int | None = None, until: str | None = None) -> dict[str, Any]:
    """执行一个北京时间的后台日。可注入时钟下重放幂等；不等待真实时间流逝。"""
    cfg.validate_day(day)
    token_limit = int(cfg.DEFAULT_TOKEN_LIMIT if token_limit is None else token_limit)
    max_calls = int(cfg.DEFAULT_MAX_CALLS if max_calls is None else max_calls)
    max_cost = float(cfg.DEFAULT_MAX_COST_CNY if max_cost is None else max_cost)
    cap = min(cfg.DAILY_EVENT_LIMIT, int(cfg.DAILY_EVENT_LIMIT if event_limit is None else event_limit))
    created, skipped, errors = 0, 0, []
    places = ws.places(world_id)
    ws.ensure_quota(world_id, branch_id, day)
    try:
        minds = facades.minds_facade(mode)
    except facades.FacadeUnavailable as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message, "retryable": False},
                "day": day, "created": 0}
    uid = world_id.removeprefix("world-")
    life = facades.life_facade(mode)
    seen = {e["request_id"] for e in ws.events(world_id, branch_id, day)}
    rels = {(r["from_id"], r["to_id"]): r for r in ws.relationships(world_id, branch_id)}
    occupied = set()
    if branch_id == cfg.LIVE_BRANCH:
        with ws.db() as conn:
            planned = conn.execute("SELECT plan FROM island_days WHERE user_id=? AND day=?", (uid, day)).fetchone()
            if planned:
                occupied = {(row["time"][:5], actor) for row in json.loads(planned["plan"])["actions"]
                            for actor in row["actors"]}
    for cand in _candidates(world_id, branch_id, day, cap, mode, places):
        q = ws.quota(world_id, branch_id, day)
        if q["used"] >= min(q["limit"], cap):
            skipped += 1
            continue
        request_id = f"{world_id}:{branch_id}:{day}:s{cand['slot']:02d}:{'-'.join(cand['actors'])}:{cand['kind']}"
        at = cfg.at_for(day, cand["hhmm"])
        if any((cand["hhmm"], actor) in occupied for actor in cand["actors"]):
            continue
        if request_id in seen or (until and at > until) or token_limit <= 0:
            continue
        if q["calls"] + len(cand["actors"]) > max_calls:
            break
        common = dict(user_id=uid, world_id=world_id, branch_id=branch_id, at=at)
        memories = {}
        created_at = cfg.at_iso()
        # 1) 调度器只决定相遇条件；逐个询问第二组，由居民自己决定说什么。
        lines: list[dict[str, str]] = []
        usage_total = {"input_tokens": 0, "output_tokens": 0}
        mode_used = mode
        turns = 6
        if q["calls"] + turns > max_calls:
            break
        for turn in range(turns):
            actor = cand["actors"][turn % len(cand["actors"])]
            nearby = [{"id": x, "name": cfg.BY_ID.get(x, {}).get("name", x)}
                      for x in cand["actors"] if x != actor]
            recalled = facades.call(life.recall, {**common, "resident_id": actor, "limit": 3,
                                    "cue": cand["place"]["name"], "request_id": f"{request_id}:recall:{actor}"})
            memories[actor] = recalled.get("data", {}).get("memories", [])
            payload = {
                "user_id": uid, "world_id": world_id, "branch_id": branch_id, "resident_id": actor,
                "request_id": f"{request_id}:decide:{actor}:{turn}", "scene_turn": turn, "at": at,
                "profile": {k:v for k,v in cfg.public_profile(actor).items() if k != "nodes"}, "memories": memories[actor], "relationship": rels.get((actor, nearby[0]["id"]), {}),
                "candidates": nearby, "place": cand["place"]["name"], "public_topics": [],
                "heard_lines": [dict(x) for x in lines],
                "remaining_tokens": max(0, token_limit - q["tokens_in"] - q["tokens_out"]
                                       - usage_total["input_tokens"] - usage_total["output_tokens"]),
                "mode": mode,
            }
            r = facades.call(lambda p: runner.run(minds.decide(p)), payload)
            if not r["ok"]:
                errors.append({"request_id": request_id, "code": r["error"]["code"]})
                break
            d = r["data"] or {}
            if d.get("text"):
                lines.append({"actor": actor, "text": str(d["text"])[:300]})
            u = _usage_cost(d.get("usage"))
            usage_total["input_tokens"] += u[0]
            usage_total["output_tokens"] += u[1]
            mode_used = d.get("mode_used") or mode
            if d.get("action") in ("decline", "alone", "leave"):
                break
        if errors and errors[-1]["request_id"] == request_id:
            continue
        if len(lines) < 2:
            continue
        cand["actors"] = list(dict.fromkeys(line["actor"] for line in lines))
        if len(cand["actors"]) < 2:
            continue
        if cand["visibility"] != "public":
            cand["known_to"] = cand["actors"]
        tin, tout, cost = _usage_cost(usage_total)
        if mode == "local":
            cost = 0.0
        if _check_budget(q, token_limit, max_calls, max_cost, tin, tout, len(lines), cost):
            skipped += 1
            continue
        # 2) 唯一事件：参与者、当时坐标、知情范围、公开气泡、时间。
        positions = {a: cand["place"]["id"] for a in cand["actors"]}
        event = {
            "event_id": f"ev-{hashlib.sha1(request_id.encode()).hexdigest()[:20]}",
            "world_id": world_id, "branch_id": branch_id, "day": day, "at": at,
            "region": cfg.REGION_INDEX.get(cand["place"]["region"], 0),
            "place": cand["place"]["id"], "actors": cand["actors"],
            "title": f"{cand['place']['name']}·{ACTIVITY_LABELS[cand['kind']]}",
            "visibility": cand["visibility"], "lines": lines,
            "positions": positions, "known_to": cand["known_to"],
            "public_bubble": (lines[0]["text"] if cand["visibility"] == "public" and lines else None),
            "request_id": request_id, "source": "simulation" if branch_id != cfg.LIVE_BRANCH else "scheduler",
            "mode_used": mode_used, "created_at": created_at,
        }
        made, event_id = ws.put_event(event)
        if not made:
            skipped += 1  # 重试/并发返回原事件，不重复记账
            continue
        # 3) reflect 是本地可重放投影；第三组写关系与可展示日记，第一组写记忆经发件箱。
        for actor in cand["actors"]:
            others = [x for x in cand["actors"] if x != actor]
            rp = {**common, "resident_id": actor, "request_id": f"{request_id}:reflect:{actor}",
                  "event": {**public_projection(event), "place": cand["place"]["name"]},
                  "candidate_names": {rid: cfg.BY_ID[rid]["name"] for rid in others},
                  "relationship": [rels[(actor, other)] for other in others if (actor, other) in rels],
                  "memories": memories[actor]}
            rr = facades.call(minds.reflect, rp)
            if not rr["ok"]:
                raise RuntimeError("island reflection failed: " + rr["error"]["code"])
            data = rr["data"]
            for rel in data.get("relationships") or [data.get("relationship")]:
                if not rel:
                    continue
                rel.setdefault("from_id", actor)
                rel.setdefault("to_id", others[0])
                rel.setdefault("evidence_ids", [event_id])
                rels[(actor, rel["to_id"])] = rel
                ws.put_relationship(world_id, branch_id, rel, at)
            excerpt = str(data.get("diary_excerpt") or "")[:500]
            if excerpt:
                ws.put_diary(world_id, branch_id, event_id, actor, at, excerpt, mode_used)
            mem = data.get("memory") or {}
            if mem.get("summary"):
                ws.outbox_add(f"{request_id}:remember:{actor}", world_id, branch_id, "remember",
                              {**common, "event_id": event_id, "summary": mem["summary"],
                               "importance": mem.get("importance", 0.4),
                               "source_ids": mem.get("source_ids", [event_id]), "resident_id": actor}, created_at)
        ws.consume_quota(world_id, branch_id, day, events=1, tokens_in=tin, tokens_out=tout,
                         calls=len(lines), cost=cost)
        created += 1
    drain_outbox(mode=mode)
    return {"ok": True, "data": {"day": day, "branch_id": branch_id, "created": created,
                                 "skipped": skipped, "errors": errors,
                                 "quota": ws.quota(world_id, branch_id, day), "mode_used": mode}}


def public_projection(event: dict[str, Any]) -> dict[str, Any]:
    """只投影当前事件给 reflect，不把整座岛的私密状态交给模型。"""
    return {k: event[k] for k in ("event_id", "at", "region", "place", "actors", "title",
                                    "visibility", "lines", "positions")}


def drain_outbox(mode: str = "local") -> dict[str, Any]:
    """失败可恢复：pending 记忆写入重试；上游缺失时保留 pending 并标 error_code。"""
    done, failed = 0, 0
    for item in ws.outbox_pending(limit=128):
        try:
            life = facades.life_facade(mode)
            r = facades.call(life.remember, {"world_id": item["world_id"],
                                            "request_id": item["request_id"], **item["payload"]})
            if r["ok"]:
                ws.outbox_done(item["request_id"])
                done += 1
            else:
                ws.outbox_done(item["request_id"], status="pending", error_code=r["error"]["code"])
                failed += 1
        except facades.FacadeUnavailable as exc:
            ws.outbox_done(item["request_id"], status="pending", error_code=exc.code)
            failed += 1
    return {"done": done, "failed": failed}


def record_user_chat(world_id: str, branch_id: str, day: str, at: str,
                     actors: list[str], title: str) -> tuple[bool, str]:
    """用户主动聊天：留存可见性边界，但不计入后台场次与预算。"""
    request_id = f"{world_id}:{branch_id}:{day}:userchat:{hashlib.sha1((at + title).encode()).hexdigest()[:10]}"
    return ws.put_event({
        "event_id": f"ev-{hashlib.sha1(request_id.encode()).hexdigest()[:20]}",
        "world_id": world_id, "branch_id": branch_id, "day": day, "at": at,
        "region": 0, "place": "board", "actors": actors, "title": title,
        "visibility": "private", "lines": [], "positions": {}, "known_to": actors,
        "public_bubble": None, "request_id": request_id, "source": "user_chat",
        "counts_to_quota": False, "mode_used": "local", "created_at": cfg.at_iso(),
    })
