"""7/30/365 天隔离模拟：独立分支、可暂停/恢复/清理、正式岛状态不变。

- 模拟计时不等于持续运行真实天数：用注入的 day 序列推进，不等待真实时间。
- 预算与上限先展示、明确确认（显式 run）才生成；未运行不显示推演结果。
- 不发真实提醒、默认不做大批量付费调用；mode=live 且上游未交付时直接拒绝。
"""

from __future__ import annotations

import uuid
from threading import RLock
from functools import wraps
from datetime import date, timedelta
from typing import Any

from . import config as cfg
from . import facades, scheduler, store as ws


# The app runs one local API process. Do not let overlapping resume or delete
# requests on one branch resurrect a cleaned world.
_locks = [RLock() for _ in range(64)]


def serialized(fn):
    @wraps(fn)
    def call(world_id, sim_id, *args, **kwargs):
        with _locks[hash((world_id, sim_id)) % len(_locks)]:
            return fn(world_id, sim_id, *args, **kwargs)
    return call


def preview(day: str) -> dict[str, Any]:
    """时光页先展示预算和上限，明确确认才创建隔离模拟。"""
    return {
        "choices": [
            {"days": d, "max_events": cfg.SIM_LIMITS[d], "daily_limit": cfg.DAILY_EVENT_LIMIT,
             "token_limit": cfg.DEFAULT_TOKEN_LIMIT, "mode": "local", "requires_confirm": True}
            for d in cfg.SIM_DAYS
        ],
        "note": "未运行不可显示推演结果；模拟计时不等于持续运行真实天数；默认不做大批量付费调用。",
        "at": cfg.at_for(day, "00:00"),
    }


def create(world_id: str, days: int, mode: str, token_limit: int) -> dict[str, Any]:
    if days not in cfg.SIM_DAYS:
        return {"ok": False, "error": {"code": "invalid_days", "message": "days 只能是 7/30/365", "retryable": False}}
    if mode not in ("local", "live"):
        return {"ok": False, "error": {"code": "invalid_mode", "message": "mode 只能是 local/live", "retryable": False}}
    if token_limit < 0:
        return {"ok": False, "error": {"code": "invalid_token_limit", "message": "token_limit 不能为负", "retryable": False}}
    if mode == "live":
        p = facades.probe()
        if p["life_facade"] == "missing" or p["minds_facade"] == "missing":
            return {"ok": False, "error": {"code": "upstream_missing",
                    "message": "正式模式需要第一/二组 facade；未交付时付费任务关闭", "retryable": False}}
        return {"ok": False, "error": {"code": "paid_simulation_disabled",
                "message": "未启用付费批量模拟，请选择本地模式", "retryable": False}}
    sim_id = f"sim-{uuid.uuid4().hex[:12]}"
    branch_id = f"sim-{uuid.uuid4().hex[:16]}"
    at = cfg.at_iso()
    sim = {
        "id": sim_id, "world_id": world_id, "branch_id": branch_id, "days": days,
        "status": "created", "completed_days": 0, "event_count": 0,
        "quota": {"max_events": cfg.SIM_LIMITS[days], "token_limit": token_limit,
                  "used": 0, "calls": 0, "estimated_cny": 0.0},
        "mode_used": mode, "token_limit": token_limit, "created_at": at, "updated_at": at,
    }
    ws.put_simulation(sim)
    return {"ok": True, "data": public(sim)}


def public(sim: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": sim["id"], "branch_id": sim["branch_id"], "status": sim["status"],
        "days": sim["days"], "completed_days": sim["completed_days"],
        "event_count": sim["event_count"], "quota": sim["quota"], "mode_used": sim["mode_used"],
    }


def get(world_id: str, sim_id: str) -> dict[str, Any] | None:
    return ws.simulation(world_id, sim_id)


def list_all(world_id: str) -> list[dict[str, Any]]:
    return [public(s) for s in ws.simulations(world_id)]


@serialized
def set_status(world_id: str, sim_id: str, status: str) -> dict[str, Any] | None:
    sim = ws.simulation(world_id, sim_id)
    if not sim:
        return None
    allowed = {"running": ("created", "paused", "running"),
               "paused": ("created", "running"),
               "resumed": ("paused",)}
    if status in allowed and sim["status"] not in allowed[status]:
        return {"ok": False, "error": {"code": "invalid_transition",
                "message": f"当前状态 {sim['status']} 不能切到 {status}", "retryable": False}}
    sim["status"] = {"running": "running", "paused": "paused", "resumed": "running"}.get(status, status)
    sim["updated_at"] = cfg.at_iso()
    ws.put_simulation(sim)
    return {"ok": True, "data": public(sim)}


@serialized
def advance(world_id: str, sim_id: str, *, steps: int | None = None,
            start_day: str | None = None) -> dict[str, Any]:
    """显式确认后推进模拟；独立分支、不写 live；上限与余额耗尽即停。"""
    sim = ws.simulation(world_id, sim_id)
    if not sim:
        return {"ok": False, "error": {"code": "not_found", "message": "模拟不存在", "retryable": False}}
    if sim["status"] == "paused":
        return {"ok": False, "error": {"code": "paused", "message": "模拟已暂停", "retryable": False}}
    if sim["status"] == "cleaned":
        return {"ok": False, "error": {"code": "cleaned", "message": "模拟已清理", "retryable": False}}
    total = int(steps if steps is not None else sim["days"] - sim["completed_days"])
    total = max(0, min(total, sim["days"] - sim["completed_days"]))
    base_day = sim["quota"].get("start_day") or start_day or sim["created_at"][:10]
    try:
        start = date.fromisoformat(base_day) + timedelta(days=sim["completed_days"])
        start + timedelta(days=total)
    except (ValueError, OverflowError):
        return {"ok": False, "error": {"code": "invalid_day", "message": "日期超出范围", "retryable": False}}
    sim["quota"]["start_day"] = base_day
    cap = cfg.SIM_LIMITS[sim["days"]]
    quota = sim["quota"]
    sim["status"] = "running"
    for i in range(total):
        if sim["event_count"] >= cap:
            break
        day = (start + timedelta(days=i)).isoformat()
        result = scheduler.run_day(world_id, sim["branch_id"], day, mode=sim["mode_used"],
                                   token_limit=sim["token_limit"],
                                   event_limit=min(cfg.DAILY_EVENT_LIMIT, cap - sim["event_count"]))
        if not result["ok"]:
            return {"ok": False, "error": result["error"], "data": public(sim)}
        data = result["data"]
        sim["event_count"] += data["quota"]["used"]
        sim["completed_days"] += 1
        q = data["quota"]
        quota["used"] = sim["event_count"]
        quota["calls"] = quota.get("calls", 0) + q["calls"]
        quota["estimated_cny"] = round(quota.get("estimated_cny", 0.0) + q["estimated_cny"], 6)
        sim["updated_at"] = cfg.at_iso()
        ws.put_simulation(sim)
    sim["quota"] = quota
    sim["status"] = "completed" if sim["completed_days"] >= sim["days"] else "paused"
    sim["updated_at"] = cfg.at_iso()
    ws.put_simulation(sim)
    return {"ok": True, "data": public(sim)}


@serialized
def cleanup(world_id: str, sim_id: str) -> dict[str, Any]:
    sim = ws.simulation(world_id, sim_id)
    if not sim:
        return {"ok": False, "error": {"code": "not_found", "message": "模拟不存在", "retryable": False}}
    removed = ws.delete_branch(world_id, sim["branch_id"])
    return {"ok": True, "data": {"id": sim_id, "branch_id": sim["branch_id"],
                                 "cleaned": True, "removed_rows": removed,
                                 "live_branch_untouched": True}}
