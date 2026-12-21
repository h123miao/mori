"""第 12 轮第三组前端业务接口：/v1/island/v2。

客户端传来的 user_id 一律忽略，账号归属只由 Bearer token 决定。
所有 GET 只读：不触发生成、不改变好感、不调付费模型。
缺失 / 拒绝 / 上游失败 / 模拟 / 真实返回用 code 与 mode_used 明确区分。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from .. import island_life as old_life, store as base_store
from ..auth import current_user, fail
from . import config as cfg
from . import facades, scheduler, simulation, store as ws, visibility as vis

router = APIRouter()
ZONE = cfg.ZONE


class InitializeIn(BaseModel):
    physical_id: str | None = None
    psychological_id: str | None = None
    overrides: dict[str, Any] = Field(default_factory=dict)


class SimulationIn(BaseModel):
    days: int
    mode: str = "local"
    token_limit: int = cfg.DEFAULT_TOKEN_LIMIT


class AdvanceIn(BaseModel):
    steps: int | None = None
    start_day: str | None = None


def _scope(user: dict[str, Any], branch_id: str | None) -> tuple[str, str, str]:
    """返回 (user_id, world_id, branch_id)；world_id 由 token 派生。"""
    uid = user["user_id"]
    world_id = cfg.world_id_of(uid)
    branch = branch_id or cfg.LIVE_BRANCH
    if branch != cfg.LIVE_BRANCH:
        sim = next((s for s in ws.simulations(world_id) if s["branch_id"] == branch), None)
        if not sim:
            fail(404, "not_found", "分支不存在或已清理")
    return uid, world_id, branch


def _view(world_id: str, user_id: str, view: str | None) -> str:
    try:
        return vis.effective_view(world_id, user_id, view)
    except vis.VisibilityDenied as exc:
        fail(exc.status, exc.code, exc.message)


def _day(day: str | None) -> str:
    value = day or cfg.day_of()
    try:
        return cfg.validate_day(value)
    except ValueError as exc:
        fail(400, "invalid_day", str(exc))


def _weather(uid: str, day: str) -> dict[str, Any]:
    """保留天气与四区成长、森愿树，只读旧岛事实，不写旧表、不惩罚用户。"""
    try:
        w = old_life.weather_and_growth(uid, day)
        return {"weather": w.get("weather") or "多云", "source": w.get("source") or "默认天气",
                "growth": w.get("growth", {}), "rules": w.get("rules", []),
                "tree": cfg.TREE, "timezone": ZONE}
    except Exception:
        return {"weather": "多云", "source": "默认天气", "growth": {}, "rules": [],
                "tree": cfg.TREE, "timezone": ZONE}


def _custom_residents(uid: str) -> list[str]:
    """既有自定义居民保留独立编号，不顶替 16 位默认居民。"""
    with base_store.db() as conn:
        rows = conn.execute(
            "SELECT animal_id FROM companions WHERE user_id=? AND animal_id LIKE 'C-%'", (uid,)
        ).fetchall()
    return [f"X-{hashlib.sha1(r['animal_id'].encode()).hexdigest()[:8]}" for r in rows]


# ---------------- 居民手册 ----------------

def _books_ready():
    from ..island_life.facade import init_status
    return init_status()["ready"]


@router.get("/residents")
def residents(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """公开白名单；区分公开节点存在与私有原稿未导入。"""
    return {"items": [cfg.public_profile(r["id"]) for r in cfg.RESIDENTS],
            "count": len(cfg.RESIDENTS), "user_resident_id": cfg.USER_RESIDENT_ID,
            "regions": list(cfg.REGIONS),
            "region_residents": {k: list(v) for k, v in cfg.REGION_RESIDENTS.items()},
            "places": [dict(p) for p in cfg.DEFAULT_PLACES],
            "private_material_imported": _books_ready(),
            "note": "只返回公开节点（stage/text）；私有原稿未导入，不输出原文或未发生的候选经历。"}


@router.get("/residents/{resident_id}")
def resident_detail(resident_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    profile = cfg.public_profile(resident_id)
    if not profile:
        fail(404, "not_found", "居民不存在")
    world_id = cfg.world_id_of(user["user_id"])
    with ws.db() as conn:
        row = conn.execute(
            "SELECT role,home_place,nickname,initialized_at FROM r12_world_residents "
            "WHERE world_id=? AND resident_id=?", (world_id, resident_id),
        ).fetchone()
    return {"item": profile | {
        "account_copy": dict(row) if row else None,
        "private_material_imported": _books_ready(),
        "initialization_editable": ["nickname"],
    }}


@router.post("/initialize")
def initialize(payload: InitializeIn, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, _ = _scope(user, None)
    # 复用已有登录/选角数据；禁止同一搭子。
    with base_store.db() as conn:
        rows = conn.execute(
            "SELECT role,animal_id FROM companions WHERE user_id=? AND animal_id IS NOT NULL", (uid,)
        ).fetchall()
    chosen = {r["role"]: r["animal_id"] for r in rows}
    physical = payload.physical_id or chosen.get("physical")
    psychological = payload.psychological_id or chosen.get("psychological")
    if physical and psychological and physical == psychological:
        fail(400, "same_companion", "两位专属搭子不能相同")
    for value in (physical, psychological):
        if value and value not in cfg.BY_ID and not str(value).startswith("C-"):
            fail(400, "invalid_animal", "搭子编号不在居民目录内")
    result = ws.initialize_world(world_id, physical, psychological, payload.overrides, cfg.at_iso())
    # 自定义居民独立编号，不覆盖 16 位默认居民。
    custom = _custom_residents(uid)
    return {"ok": True, "data": result | {"custom_residents": custom,
            "companions_changeable": True, "life_book_unchanged": True,
            "note": "两位专属搭子可换，人生不换；入住后通过后续经历改变，不清空以前的关系。"}}


# ---------------- 小家：快照 / 足迹 ----------------

@router.get("/home")
def home(day: str | None = Query(None), user: dict[str, Any] = Depends(current_user)):
    """Merge public encounters with the original scenic route. Never generate on read."""
    from .. import island
    uid, world, branch = _scope(user, None)
    day = _day(day)
    result = island.snapshot(day, user)
    rows = ws.events(world, branch, day, until=cfg.at_iso())
    notes = {}
    for row in ws.diary_entries(world, branch, day=day):
        notes.setdefault(row["event_id"], {})[row["resident_id"]] = row["excerpt"]
    locations = {rid: cfg.REGION_INDEX[profile["region"]] for rid, profile in cfg.BY_ID.items()}
    for event in rows:
        if event["visibility"] != "public" or not vis.event_visible(event, "resident", "17"):
            continue
        note = notes.get(event["event_id"], {})
        result["events"].append(dict(id=event["event_id"], time=event["at"][11:16],
            region=event["region"], title=event["title"], category="岛民相遇",
            actors=event["actors"], lines=event["lines"], entries=note))
        for rid, text in note.items():
            old = result["diaries"].get(rid, "")
            result["diaries"][rid] = (old + "\n" + event["at"][11:16] + " " + text).strip()
    result["events"].sort(key=lambda e: e["time"])
    for event in result["events"]:
        for rid in event["actors"]:
            locations[rid] = event["region"]
        event["positions"] = locations.copy()
    result["locations"].update(locations)
    result["mode_used"] = "local"
    return result

@router.get("/snapshot")
def snapshot(day: str | None = Query(None), view: str | None = Query(None),
             branch_id: str | None = Query(None),
             user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, branch = _scope(user, branch_id)
    eff = _view(world_id, uid, view)
    d = _day(day)
    now = cfg.at_iso()
    until = now if d == cfg.day_of() else cfg.at_for(d, "23:59")
    raw = ws.events(world_id, branch, d, until=until)
    events = vis.visible_events(raw, eff, cfg.USER_RESIDENT_ID)
    w = _weather(uid, d)
    return {
        "branch_id": branch, "at": now, "day": d, "view": eff,
        "weather": w["weather"], "weather_source": w["source"], "growth": w["growth"],
        "tree": w["tree"], "rules": w["rules"], "timezone": w["timezone"],
        "locations": {rid: place for ev in events for rid, place in ev["positions"].items()},
        "events": events, "quota": ws.quota(world_id, branch, d) if eff == "observer" else
        {"used": len(events), "limit": cfg.DAILY_EVENT_LIMIT},
        "mode_used": "local",
        "source": "r12_world_events",
        "note": "只读查询；不触发生成、不改变好感、不调付费模型。",
    }


@router.get("/encounters")
def encounters(day: str | None = Query(None), view: str | None = Query(None),
               branch_id: str | None = Query(None),
               user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """小家 → 全岛足迹 → 相遇的地方：与原足迹接口并存，同源于已落库事件。"""
    uid, world_id, branch = _scope(user, branch_id)
    eff = _view(world_id, uid, view)
    d = _day(day)
    events = vis.visible_events(ws.events(world_id, branch, d), eff, cfg.USER_RESIDENT_ID)
    items = []
    for e in events:
        if len(e["actors"]) < 2:
            continue
        items.append({"event_id": e["id"], "at": e["at"], "place": e["place"],
                      "region": e["region"], "actors": e["actors"], "title": e["title"],
                      "lines": e["lines"], "positions": e["positions"],
                      "diary_entries": (vis.visible_event(world_id, branch, e["id"], eff,
                                                         cfg.USER_RESIDENT_ID) or {}).get("diary_entries", [])})
    return {"items": items, "day": d, "branch_id": branch,
            "note": "展开对话、对照日记、回看原地点；不通过 GET 现编故事。"}


@router.get("/events/{event_id}")
def event_detail(event_id: str, view: str | None = Query(None),
                 branch_id: str | None = Query(None),
                 user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, branch = _scope(user, branch_id)
    eff = _view(world_id, uid, view)
    item = vis.visible_event(world_id, branch, event_id, eff, cfg.USER_RESIDENT_ID)
    if item is None:
        fail(404, "not_found", "事件不存在或不可见")
    return {"item": item, "branch_id": branch, "view": eff}


@router.get("/events/{event_id}/replay")
def event_replay(event_id: str, view: str | None = Query(None),
                 branch_id: str | None = Query(None),
                 user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """回放使用当时地点与 positions，不重新生成内容。"""
    uid, world_id, branch = _scope(user, branch_id)
    eff = _view(world_id, uid, view)
    item = vis.visible_event(world_id, branch, event_id, eff, cfg.USER_RESIDENT_ID)
    if item is None:
        fail(404, "not_found", "事件不存在或不可见")
    return {"event_id": event_id, "at": item["at"], "place": item["place"],
            "positions": item["positions"], "lines": item["lines"],
            "diary_entries": item["diary_entries"], "readonly": True,
            "note": "回放坐标取自事件落库时的 positions 快照。"}


# ---------------- 探索：关系 / 日记 ----------------

@router.get("/relationships")
def relationships(day: str | None = Query(None), view: str | None = Query(None),
                  branch_id: str | None = Query(None),
                  user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, branch = _scope(user, branch_id)
    eff = _view(world_id, uid, view)
    d = _day(day) if day else None
    return {"items": vis.visible_relationships(world_id, branch, d, eff, cfg.USER_RESIDENT_ID),
            "day": d, "branch_id": branch, "view": eff,
            "note": "关系条目保留 from_id/to_id/evidence_ids，授权后才可读。"}


@router.get("/relationships/evidence")
def relationship_evidence(event_id: str = Query(...), view: str | None = Query(None),
                          branch_id: str | None = Query(None),
                          user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, branch = _scope(user, branch_id)
    eff = _view(world_id, uid, view)
    ev = ws.event(world_id, branch, event_id)
    if not ev or not vis.event_visible(ev, eff, cfg.USER_RESIDENT_ID):
        fail(404, "not_found", "证据事件不存在或不可见")
    rels = [r for r in vis.visible_relationships(world_id, branch, ev["day"], eff, cfg.USER_RESIDENT_ID)
            if event_id in r["evidence_ids"]]
    return {"items": rels, "event_id": event_id, "diary_entries":
            vis.visible_event(world_id, branch, event_id, eff, cfg.USER_RESIDENT_ID)["diary_entries"] if
            vis.visible_event(world_id, branch, event_id, eff, cfg.USER_RESIDENT_ID) else []}


@router.get("/diaries/{resident_id}")
def diaries(resident_id: str, day: str | None = Query(None), view: str | None = Query(None),
            branch_id: str | None = Query(None),
            user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """现有只读岛民日记本：按人按日下发，不重做日记页面、不覆盖用户手账。"""
    uid, world_id, branch = _scope(user, branch_id)
    eff = _view(world_id, uid, view)
    d = _day(day)
    return {"items": vis.visible_diaries(world_id, branch, resident_id, d, eff),
            "resident_id": resident_id, "day": d, "branch_id": branch, "readonly": True,
            "note": "日记未生成返回空列表；无权限条目完全省略，不拼接虚构内容。"}


@router.get("/diaries/{resident_id}/compare")
def diary_compare(resident_id: str, event_id: str = Query(...), view: str | None = Query(None),
                   branch_id: str | None = Query(None),
                   user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, branch = _scope(user, branch_id)
    eff = _view(world_id, uid, view)
    item = vis.visible_event(world_id, branch, event_id, eff, cfg.USER_RESIDENT_ID)
    if item is None:
        fail(404, "not_found", "事件不存在或不可见")
    return {"event_id": event_id, "resident_id": resident_id,
            "items": [e for e in item["diary_entries"] if e["resident_id"] == resident_id],
            "counterparts": [e for e in item["diary_entries"] if e["resident_id"] != resident_id],
            "readonly": True}


# ---------------- 探索：时光（模拟） ----------------

@router.get("/simulations")
def simulations(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, _ = _scope(user, None)
    return {"items": simulation.list_all(world_id), "preview": simulation.preview(cfg.day_of()),
            "note": "先展示预算和上限，明确确认才创建隔离模拟；未运行不显示推演结果。"}


@router.post("/simulations")
def create_simulation(payload: SimulationIn, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, _ = _scope(user, None)
    result = simulation.create(world_id, payload.days, payload.mode, payload.token_limit)
    if not result["ok"]:
        fail(400, result["error"]["code"], result["error"]["message"])
    return result


@router.get("/simulations/{sim_id}")
def get_simulation(sim_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, _ = _scope(user, None)
    sim = simulation.get(world_id, sim_id)
    if not sim:
        fail(404, "not_found", "模拟不存在")
    return simulation.public(sim)


@router.delete("/simulations/{sim_id}")
def delete_simulation(sim_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, _ = _scope(user, None)
    result = simulation.cleanup(world_id, sim_id)
    if not result["ok"]:
        fail(404, result["error"]["code"], result["error"]["message"])
    return result


@router.post("/simulations/{sim_id}/pause")
def pause_simulation(sim_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, _ = _scope(user, None)
    result = simulation.set_status(world_id, sim_id, "paused")
    if result is None:
        fail(404, "not_found", "模拟不存在")
    if not result["ok"]:
        fail(409, result["error"]["code"], result["error"]["message"])
    return result


@router.post("/simulations/{sim_id}/resume")
def resume_simulation(sim_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, _ = _scope(user, None)
    result = simulation.set_status(world_id, sim_id, "resumed")
    if result is None:
        fail(404, "not_found", "模拟不存在")
    if not result["ok"]:
        fail(409, result["error"]["code"], result["error"]["message"])
    return result


@router.post("/simulations/{sim_id}/run")
def run_simulation(sim_id: str, payload: AdvanceIn = AdvanceIn(),
                   user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """显式确认才推进；模拟分支独立，正式岛 live 状态不变，不发真实提醒。"""
    uid, world_id, _ = _scope(user, None)
    result = simulation.advance(world_id, sim_id, steps=payload.steps, start_day=payload.start_day)
    if not result["ok"]:
        code = result["error"]["code"]
        status = 404 if code == "not_found" else 409 if code in ("paused", "cleaned") else 400
        fail(status, code, result["error"]["message"])
    return result


# ---------------- 诊断 / 联调（只读） ----------------

@router.get("/status")
def status(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    uid, world_id, _ = _scope(user, None)
    p = facades.probe()
    with ws.db() as conn:
        version = conn.execute("SELECT value FROM r12_world_meta WHERE key='schema_version'").fetchone()
        backups = [r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'r12w_bak_v%'")]
        old_days = conn.execute("SELECT COUNT(*) FROM island_days WHERE user_id=?", (uid,)).fetchone()[0]
    return {"world_id": world_id, "zone": ZONE, "at": cfg.at_iso(),
            "schema_version": version["value"] if version else None, "backups": backups,
            "facades": p, "old_scheduler_rows": old_days,
            "daily_event_limit": cfg.DAILY_EVENT_LIMIT, "sim_limits": cfg.SIM_LIMITS,
            "live_enabled": False,
            "old_island_isolated": True,
            "note": "岛民后台互动和时光推演仅使用本地规则，批量付费生成关闭。"}
