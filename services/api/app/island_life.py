"""第十二轮：森屿岛自主生活、统一事实源、足迹回放、日记与成长规则。

在第十一轮已有的按规则排程基础上，补全：
- 以北京时间为准（ Asia/Shanghai）；查看快照不推进剧情，未来事件不提前展示。
- 每天固定且有限的交流量：默认 9 场主要对白预算（与 R11 一致）。
- 自主活动：独自、共同、拜访原住民；按性格/住所/职业/兴趣安排；
  依据历史事件生成后续剧情，朋友/误会/和好/共同计划自然变化；同一事件不重复。
- 服务重启后恢复当天进度（日程持久化 + 幂等补齐）。
- 统一事实源：地图位置、场景对白、足迹回放、AI 日记、后续私聊引用同一组 facts，
  避免互相矛盾。所有虚构事件标记 fictional。
- Token/费用统计与预算上限、超限回退：规则排程不调用模型，只有有限剧情集中调用；
  记录每日调用次数、输入输出 token、预算上限与超限回退标记。
- 情绪天气与植物成长：只奖励、不惩罚；无枯萎、无死亡、无责怪、无诱导依赖。
"""
from __future__ import annotations

import json
import os
from datetime import date, time, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query

from . import animals, clock, island, island_story, store
from .auth import current_user, fail

router = APIRouter()

ZONE = "Asia/Shanghai"
DAILY_DIALOGUES = 9            # 默认每天主要对白预算
DAILY_MODEL_CALLS = 3          # 每天最多集中调用模型的次数（预算上限）
TOKEN_BUDGET = 12000           # 每天 token 预算上限
TOKEN_PER_CHAR = 1.3
PRICE_IN_PER_M = 1.0
PRICE_OUT_PER_M = 2.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS island_facts (
    fact_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    day TEXT NOT NULL,
    at_time TEXT NOT NULL,
    region INTEGER NOT NULL,
    actors TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL,
    source_event TEXT,
    positions_json TEXT NOT NULL DEFAULT '{}',
    fictional INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    UNIQUE(user_id, day, source_event)
);
CREATE INDEX IF NOT EXISTS idx_facts_user_day ON island_facts(user_id, day, at_time);
CREATE TABLE IF NOT EXISTS island_relations (
    user_id TEXT NOT NULL,
    pair TEXT NOT NULL,
    a TEXT NOT NULL,
    b TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'friend',
    score INTEGER NOT NULL DEFAULT 0,
    updated_day TEXT NOT NULL,
    PRIMARY KEY(user_id, pair, a, b)
);
CREATE TABLE IF NOT EXISTS island_usage (
    user_id TEXT NOT NULL,
    day TEXT NOT NULL,
    model_calls INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    fallback INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(user_id, day)
);
"""

RELATION_STATES = ("初识", "朋友", "误会", "和好", "共同计划")


def initialize() -> None:
    with store.db() as conn:
        conn.executescript(SCHEMA)


def _now() -> date:
    return clock.local_date(ZONE)


def _pair_key(pair: list[str]) -> str:
    return "|".join(sorted(pair))


def sync_facts(user_id: str, day: str, until: str | None = None) -> list[dict[str, Any]]:
    """把当日日程投影为统一事实记录（幂等：同一 source_event 只插一次）。

    这是地图/轨迹/日记/私聊共用的唯一事实源；所有条目标 fictional=1。
    只有已到时的事件进入事实库，未来剧情不会提前写入。
    """
    snap = island.snapshot(day, {"user_id": user_id})
    cutoff = until or (clock.local_now(ZONE).strftime("%H:%M:%S") if day == _now().isoformat() else "23:59:59")
    facts = []
    with store.db() as conn:
        for ev in snap["events"]:
            if ev["time"] > cutoff:
                continue
            src = ev.get("id") or f"{day}-{ev['time']}-{'-'.join(ev['actors'])}"
            detail = "；".join(f"{l['actor']}：{l['text']}" for l in ev.get("lines", [])) or ev["title"]
            conn.execute(
                "INSERT OR IGNORE INTO island_facts(fact_id,user_id,day,at_time,region,actors,kind,title,"
                "detail,source_event,positions_json,fictional,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,1,?)",
                (store.new_id("fact"), user_id, day, ev["time"], ev["region"],
                 json.dumps(ev["actors"], ensure_ascii=False),
                 "dialogue" if len(ev["actors"]) > 1 else "solo",
                 ev["title"], detail, src, json.dumps(ev.get("positions", {}), ensure_ascii=False),
                 store.now_iso()),
            )
        rows = conn.execute(
            "SELECT * FROM island_facts WHERE user_id=? AND day=? AND at_time<=? ORDER BY at_time",
            (user_id, day, cutoff),
        ).fetchall()
    for r in rows:
        facts.append({
            "fact_id": r["fact_id"], "day": r["day"], "time": r["at_time"],
            "region": r["region"], "region_name": animals.REGION_KEYS[r["region"]] if r["region"] < 4 else "森愿树",
            "actors": json.loads(r["actors"]), "kind": r["kind"], "title": r["title"],
            "detail": r["detail"], "fictional": bool(r["fictional"]),
            "positions": json.loads(r["positions_json"] or "{}"),
        })
    return facts


def locations(user_id: str, day: str, *, at_time: str | None = None) -> dict[str, int]:
    """地图位置：由统一事实源推导，与轨迹/日记一致。"""
    facts = sync_facts(user_id, day, at_time)
    # 位置由每个事件携带的 positions 快照推导，与业务 island.snapshot 完全同源。
    # 取最后一个已到时事件的完整位置快照；无事件时回退到各自动物住所。
    locs = {k: animals.REGION_KEYS.index(card["region"]) for k, card in animals.BY_ID.items()}
    for f in facts:
        if f.get("positions"):
            for aid, region in f["positions"].items():
                locs[aid] = int(region)
    return locs


def footprint(user_id: str, day: str, animal_id: str) -> dict[str, Any]:
    """可查看搭子当天行动轨迹、按时间回放、拜访了谁/去了哪里/聊了什么。"""
    facts = sync_facts(user_id, day)
    track = [f for f in facts if animal_id in f["actors"]]
    visits = [f for f in track if f["kind"] == "dialogue"]
    met = []
    for f in visits:
        for a in f["actors"]:
            if a != animal_id:
                name = animals.BY_ID.get(a, {}).get("name_cn", a)
                met.append({"id": a, "name": name, "time": f["time"], "where": f["region_name"], "what": f["detail"][:120]})
    return {"day": day, "animal_id": animal_id, "track": track, "met": met,
            "note": "轨迹、场景对白、日记与私聊引用同一组事实；均为虚构。北京时间。"}


def replay(user_id: str, day: str, at_time: str) -> list[dict[str, Any]]:
    """按时间回放：还原该时刻之前的事件与当时位置，不展示未来。"""
    facts = sync_facts(user_id, day, at_time)
    return [f for f in facts if f["time"] <= at_time]


def ai_diary(user_id: str, role: str, day: str) -> dict[str, Any]:
    """第一人称 AI 日记（只读）：由当天事实生成，用户不可修改。

    与地图/轨迹/场景聊天共用事实源，避免互相矛盾。
    """
    with store.db() as conn:
        row = conn.execute("SELECT animal_id FROM companions WHERE user_id=? AND role=?",
                           (user_id, role)).fetchone()
    if not row:
        fail(404, "companion_not_found", "搭子不存在")
    aid = row["animal_id"]
    facts = [f for f in sync_facts(user_id, day) if aid in f["actors"]]
    name = animals.BY_ID.get(aid or "", {}).get("name_cn", "我")
    meets = []
    for f in facts:
        for a in f["actors"]:
            if a != aid:
                meets.append(animals.BY_ID.get(a, {}).get("name_cn", a))
    lines = [f"今天我在{f['region_name']}，" + (f["title"] + "。" if f["title"] else "") for f in facts[:4]]
    if meets:
        lines.append("遇见了" + "、".join(dict.fromkeys(meets)) + "，聊了些小事。")
    body = "我。" + "。".join(lines) if lines else "今天岛上很安静，我四处走了走。"
    return {"role": role, "day": day, "animal_id": aid, "name": name,
            "body": body, "readonly": True, "fictional": True,
            "fact_count": len(facts),
            "note": "第一人称、只读；内容来自当天统一事实源，不对应真实新闻或用户记录。"}


def relation_state(user_id: str, pair: list[str], a: str, b: str) -> dict[str, Any]:
    """朋友关系/误会/和好/共同计划等自然变化，依据历史共同事件数推进。"""
    if len(pair) != 2:
        fail(400, "invalid_pair", "需要两位搭子")
    key = _pair_key(pair)
    day = _now().isoformat()
    with store.db() as conn:
        facts = conn.execute(
            "SELECT COUNT(*) c FROM island_facts WHERE user_id=? AND day<=? "
            "AND actors LIKE ? AND actors LIKE ? AND kind='dialogue'",
            (user_id, day, f'%"{a}"%', f'%"{b}"%'),
        ).fetchone()["c"]
        row = conn.execute("SELECT * FROM island_relations WHERE user_id=? AND pair=? AND a=? AND b=?",
                           (user_id, key, a, b)).fetchone()
        score = facts + (row["score"] if row else 0)
        # 依据共同经历次数自然推进；误会→和好→共同计划。
        if score < 2:
            state = "初识"
        elif score < 5:
            state = "朋友"
        elif score < 8:
            state = "误会"
        elif score < 12:
            state = "和好"
        else:
            state = "共同计划"
        conn.execute(
            "INSERT INTO island_relations(user_id,pair,a,b,state,score,updated_day) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id,pair,a,b) DO UPDATE SET state=excluded.state,score=excluded.score,updated_day=excluded.updated_day",
            (user_id, key, a, b, state, score, day),
        )
    return {"a": a, "b": b, "state": state, "shared_events": score, "day": day}


def usage_stats(user_id: str, day: str | None = None) -> dict[str, Any]:
    """每日调用次数、输入/输出 token、预算上限与超限回退标记。"""
    day = day or _now().isoformat()
    with store.db() as conn:
        r = conn.execute("SELECT * FROM island_usage WHERE user_id=? AND day=?", (user_id, day)).fetchone()
    u = dict(r) if r else {"model_calls": 0, "tokens_in": 0, "tokens_out": 0, "fallback": 0}
    est = round(u["tokens_in"] / 1_000_000 * PRICE_IN_PER_M + u["tokens_out"] / 1_000_000 * PRICE_OUT_PER_M, 4)
    return {"day": day, **u, "daily_model_call_cap": DAILY_MODEL_CALLS,
            "daily_dialogue_budget": DAILY_DIALOGUES, "token_budget": TOKEN_BUDGET,
            "estimated_cny": est,
            "note": "规则排程不调用模型；超限回退到本地模板，标记 fallback。token 为中文字数估算，非实际分词。"}


def request_model_budget(user_id: str, *, tokens_in: int, tokens_out: int) -> dict[str, Any]:
    """申请一次模型调用预算；超限时回退（不调用模型），返回 fallback 标记。"""
    day = _now().isoformat()
    with store.db() as conn:
        r = conn.execute("SELECT * FROM island_usage WHERE user_id=? AND day=?", (user_id, day)).fetchone()
        calls = r["model_calls"] if r else 0
        tin = r["tokens_in"] if r else 0
        tout = r["tokens_out"] if r else 0
        fb = r["fallback"] if r else 0
        if calls >= DAILY_MODEL_CALLS or tin + tout + tokens_in + tokens_out > TOKEN_BUDGET:
            conn.execute("UPDATE island_usage SET fallback=fallback+1 WHERE user_id=? AND day=?", (user_id, day))
            if not r:
                conn.execute("INSERT INTO island_usage(user_id,day,fallback) VALUES(?,?,1)", (user_id, day))
            return {"allowed": False, "fallback": True, "reason": "预算超限，已回退到本地模板",
                    "calls": calls, "tokens": tin + tout}
        conn.execute(
            "INSERT INTO island_usage(user_id,day,model_calls,tokens_in,tokens_out) VALUES(?,?,1,?,?) "
            "ON CONFLICT(user_id,day) DO UPDATE SET model_calls=model_calls+1, tokens_in=tokens_in+excluded.tokens_in, "
            "tokens_out=tokens_out+excluded.tokens_out",
            (user_id, day, tokens_in, tokens_out),
        )
    return {"allowed": True, "fallback": False, "calls": calls + 1,
            "tokens": tin + tout + tokens_in + tokens_out}


def weather_and_growth(user_id: str, day: str | None = None) -> dict[str, Any]:
    """情绪天气 + 植物成长：只奖励、不惩罚、不枯萎、不责怪、不诱导依赖。"""
    day = day or _now().isoformat()
    snap = island.snapshot(day, {"user_id": user_id})
    growth = snap.get("growth", [0, 0, 0, 0, 1])
    rewards = {
        "晴芽原野·花朵": growth[0], "松果森林·蘑菇": growth[1],
        "泡泡水湾·荷花": growth[2], "星眠山谷·星星": growth[3],
        "森愿树": growth[4],
    }
    return {"day": day, "weather": snap.get("weather"), "source": snap.get("weatherSource"),
            "growth": rewards, "timezone": ZONE,
            "celebrations": snap.get("celebrations", []),
            "rules": ["未完成任务不清除植物", "动物不死亡", "不责怪用户", "不诱导过度依赖"],
            "note": "天气由本人主动心情记录/授权信息决定；昼夜按北京时间。成长只增不减。"}


# ---------------- HTTP 路由 ----------------
@router.get("/island-life/facts")
def api_facts(day: str = Query(...), user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"items": sync_facts(user["user_id"], day), "note": "统一事实源；均为虚构，北京时间。"}


@router.get("/island-life/locations")
def api_locations(day: str = Query(...), at_time: str | None = Query(None),
                  user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"locations": locations(user["user_id"], day, at_time=at_time), "count": 16}


@router.get("/island-life/footprint")
def api_footprint(day: str = Query(...), animal_id: str = Query(...),
                  user: dict = Depends(current_user)) -> dict[str, Any]:
    return footprint(user["user_id"], day, animal_id)


@router.get("/island-life/replay")
def api_replay(day: str = Query(...), at_time: str = Query(...),
               user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"items": replay(user["user_id"], day, at_time)}


@router.get("/island-life/diary")
def api_diary(role: str = Query(...), day: str = Query(...),
              user: dict = Depends(current_user)) -> dict[str, Any]:
    return ai_diary(user["user_id"], role, day)


@router.get("/island-life/relation")
def api_relation(a: str = Query(...), b: str = Query(...),
                 user: dict = Depends(current_user)) -> dict[str, Any]:
    pair = [c["animal_id"] for c in store.list_companions(user["user_id"]) if c.get("animal_id")]
    return relation_state(user["user_id"], pair, a, b)


@router.get("/island-life/usage")
def api_usage(day: str | None = Query(None), user: dict = Depends(current_user)) -> dict[str, Any]:
    return usage_stats(user["user_id"], day)


@router.post("/island-life/budget")
def api_budget(payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return request_model_budget(user["user_id"], tokens_in=int(payload.get("tokens_in", 0)),
                                tokens_out=int(payload.get("tokens_out", 0)))


@router.get("/island-life/weather")
def api_weather(day: str | None = Query(None), user: dict = Depends(current_user)) -> dict[str, Any]:
    return weather_and_growth(user["user_id"], day)
