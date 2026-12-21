"""第 12 轮第三组：森屿岛世界调度与前端业务接口。

对外只暴露 router / initialize / start / stop，供 main.py 做最小接线。
生命周期：应用关闭后服务持续在线即可运行；查询只读；默认不做大批量付费调用。
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import Any

from . import config as cfg
from . import facades, scheduler, store as ws
from .api import router

log = logging.getLogger(__name__)

TICK_SECONDS = 60


def initialize() -> dict[str, Any]:
    """幂等迁移 + 发件箱恢复；不生成剧情、不调模型。"""
    from ..island_life import schema
    schema.initialize()
    result = ws.initialize()
    recovery = scheduler.drain_outbox(mode="local")
    return result | {"outbox_recovery": recovery}


def _tick() -> None:
    """服务在线时的后台巡检：只在上游可用且世界已初始化时推进当天。

    新旧调度器隔离：只写 r12_world_ 表，不读/写 island_days、island_facts、island_usage。
    上游未交付或预算未设时付费任务关闭，不静默回退到假数据。
    """
    probe = facades.probe()
    if probe["minds_facade"] == "missing" and not probe["minds_injected"]:
        return
    with ws.db() as conn:
        worlds = [r["world_id"] for r in conn.execute(
            "SELECT DISTINCT world_id FROM r12_world_residents")]
        pairs = conn.execute("SELECT user_id, MAX(CASE WHEN role='physical' THEN animal_id END) p, "
                             "MAX(CASE WHEN role='psychological' THEN animal_id END) m FROM companions "
                             "WHERE animal_id IS NOT NULL GROUP BY user_id HAVING count(*)=2").fetchall()
    for pair in pairs:
        key = cfg.world_id_of(pair["user_id"])
        if key not in worlds:
            ws.initialize_world(key, pair["p"], pair["m"], None, cfg.at_iso())
            worlds.append(key)
    day = cfg.day_of()
    for world_id in worlds:
        try:
            scheduler.run_day(world_id, cfg.LIVE_BRANCH, day, mode="local", until=cfg.at_iso())
        except Exception:
            log.warning("世界调度巡检失败，下次重试")  # 不写原始异常/密钥/私聊


async def _periodic() -> None:
    while True:
        try:
            await asyncio.to_thread(_tick)
        except Exception:
            log.warning("世界调度巡检异常，下次重试")
        await asyncio.sleep(TICK_SECONDS)


async def start() -> asyncio.Task:
    await asyncio.to_thread(initialize)
    return asyncio.create_task(_periodic())


async def stop(task: asyncio.Task | None) -> None:
    if task is None:
        return
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


__all__ = ["router", "initialize", "start", "stop", "cfg", "facades", "scheduler", "ws"]
