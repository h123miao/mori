"""R12-01 记忆与副本的数据访问层。

所有写入/读取都强制带 (user_id, world_id, branch_id, resident_id) 作用域，
不同账号、不同世界、不同分支、不同居民严格隔离，不提供跨作用域回退。
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .. import store
from . import schema

CST = timezone(timedelta(hours=8))


def _now() -> str:
    return store.now_iso()


def _parse_at(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _purge_after() -> str:
    return (datetime.now(CST) + timedelta(days=schema.RECYCLE_DAYS)).date().isoformat()


# ---------------- 记忆写入 ----------------
def upsert_memory(
    *, user_id: str, world_id: str, branch_id: str, resident_id: str,
    event_id: str, summary: str, importance: float, occurred_at: str | None,
    source_ids: list[str], emotional: bool = False, mention: bool = False,
    pinned: bool = False,
) -> tuple[dict[str, Any], bool]:
    """按 event_id 幂等写入。重复重放同一事件只强化，不新增记忆。

    返回 (memory_row_dict, created)。deleted 的记忆在回收站期间重放不会复活，
    除非显式 restore。
    """
    with store.db() as conn:
        row = conn.execute(
            "SELECT * FROM r12_life_memory WHERE user_id=? AND world_id=? AND branch_id=? "
            "AND resident_id=? AND event_id=?",
            (user_id, world_id, branch_id, resident_id, event_id),
        ).fetchone()
        if row:
            # 已删除（回收站）不因重放而复活；也不改变归属。
            conn.execute(
                "UPDATE r12_life_memory SET mention_count=mention_count+?, "
                "emotional=MAX(emotional,?), importance=MIN(1.0, importance+?) "
                "WHERE memory_id=? AND deleted=0",
                (1 if mention else 0, 1 if emotional else 0, 0.02 if emotional else 0.0, row["memory_id"]),
            )
            cur = conn.execute("SELECT * FROM r12_life_memory WHERE memory_id=?", (row["memory_id"],)).fetchone()
            return dict(cur), False
        mid = store.new_id("r12mem")
        conn.execute(
            "INSERT INTO r12_life_memory(memory_id,user_id,world_id,branch_id,resident_id,event_id,"
            "summary,importance,occurred_at,source_ids,mention_count,emotional,pinned,deleted,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)",
            (mid, user_id, world_id, branch_id, resident_id, event_id, summary, importance,
             occurred_at, json.dumps(source_ids, ensure_ascii=False), 1, 1 if emotional else 0,
             1 if pinned else 0, _now()),
        )
        return dict(conn.execute("SELECT * FROM r12_life_memory WHERE memory_id=?", (mid,)).fetchone()), True


def get_memory(memory_id: str, *, user_id: str, world_id: str, branch_id: str, resident_id: str) -> dict | None:
    with store.db() as conn:
        row = conn.execute(
            "SELECT * FROM r12_life_memory WHERE memory_id=? AND user_id=? AND world_id=? "
            "AND branch_id=? AND resident_id=?",
            (memory_id, user_id, world_id, branch_id, resident_id),
        ).fetchone()
    return dict(row) if row else None


def recall_memories(
    *, user_id: str, world_id: str, branch_id: str, resident_id: str,
    cue: str = "", limit: int = 5, as_of: str | None = None,
    half_life_days: int = 30,
) -> list[dict[str, Any]]:
    """检索记忆：按事件先后（不读未来）、时间衰减×重要度×重复强化×情感增强排序。

    - deleted=1 或 purge_after 已过的条目一律不召回（回收站期间禁止模型调用）。
    - 只返回 {id, summary, occurred_at, source_event_id}，不含正文。
    - as_of 为当前北京时间；occurred_at 晚于 as_of 的未来事件不返回。
    """
    as_of_dt = _parse_at(as_of) or datetime.now(CST)
    with store.db() as conn:
        rows = conn.execute(
            "SELECT * FROM r12_life_memory WHERE user_id=? AND world_id=? AND branch_id=? "
            "AND resident_id=? AND deleted=0",
            (user_id, world_id, branch_id, resident_id),
        ).fetchall()
    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        # 回收站过期兜底：即使 deleted 标志因异常未更新，也不召回。
        if r["purge_after"] and r["purge_after"] <= date.today().isoformat():
            continue
        occurred = _parse_at(r["occurred_at"])
        # 未来知识：发生时间晚于当前时刻的一律不可见。
        if occurred and occurred > as_of_dt:
            continue
        if occurred:
            age = max(0, (as_of_dt.date() - occurred.date()).days)
            decay = 0.5 ** (age / max(1, half_life_days))
        else:
            decay = 1.0  # 基础设定不随时间衰减
        repetition = 1.0 + min(0.5, 0.1 * max(0, r["mention_count"] - 1))
        emotion = 1.0 + (0.2 if r["emotional"] else 0.0)
        pinned = 0.15 if r["pinned"] else 0.0
        score = decay * repetition * emotion * r["importance"] + pinned
        # cue 命中做轻量加权（只在摘要层面匹配，绝不回读全书正文）。
        if cue and cue in r["summary"]:
            score += 0.25
        scored.append((score, r))
    scored.sort(key=lambda p: (-p[0], p[1]["event_id"]))
    out = []
    for _, r in scored[: min(8, max(1, limit))]:
        out.append({
            "id": r["memory_id"],
            "summary": r["summary"],
            "occurred_at": r["occurred_at"],
            "source_event_id": r["event_id"],
        })
    return out


# ---------------- 回收站 ----------------
def forget_by_source(
    *, user_id: str, world_id: str, branch_id: str, resident_id: str | None,
    source_id: str, action: str,
) -> int:
    """按 source_id 撤回/恢复/清除记忆，返回受影响条数。

    source_id 存于 source_ids JSON 数组中；匹配其中任一项即命中。
    action=trash   -> deleted=1，立即停止召回，purge_after=30天后
    action=restore -> deleted=0，清空 purge_after（恢复只出现一次，幂等）
    action=purge   -> 物理删除（过期不可恢复）
    """
    assert action in ("trash", "restore", "purge"), action
    affected = 0
    with store.db() as conn:
        if action == "restore":
            # 恢复只看回收站中的条目
            sql = ("SELECT * FROM r12_life_memory WHERE user_id=? AND world_id=? AND branch_id=? "
                   "AND deleted=1")
        elif action == "purge":
            # 清除需覆盖活跃条目与回收站条目（已 trash 的 deleted=1 也必须能物理清除）
            sql = ("SELECT * FROM r12_life_memory WHERE user_id=? AND world_id=? AND branch_id=? "
                   "AND deleted IN (0,1)")
        else:  # trash
            sql = ("SELECT * FROM r12_life_memory WHERE user_id=? AND world_id=? AND branch_id=? "
                   "AND deleted=0")
        args: list[Any] = [user_id, world_id, branch_id]
        if resident_id:
            sql += " AND resident_id=?"
            args.append(resident_id)
        rows = conn.execute(sql, args).fetchall()
        targets = [r for r in rows if source_id in (json.loads(r["source_ids"] or "[]"))]
        for r in targets:
            if action == "trash":
                conn.execute("UPDATE r12_life_memory SET deleted=1, purge_after=? WHERE memory_id=?",
                             (_purge_after(), r["memory_id"]))
            elif action == "restore":
                conn.execute("UPDATE r12_life_memory SET deleted=0, purge_after=NULL WHERE memory_id=?",
                             (r["memory_id"],))
            else:  # purge
                conn.execute("DELETE FROM r12_life_memory WHERE memory_id=?", (r["memory_id"],))
            affected += 1
    return affected


def purge_expired() -> int:
    """清理回收站中已过 30 天的条目（过期不可恢复）。"""
    today = date.today().isoformat()
    with store.db() as conn:
        cur = conn.execute("DELETE FROM r12_life_memory WHERE deleted=1 AND purge_after<=?", (today,))
        return cur.rowcount


def count_memories(*, user_id: str, world_id: str, branch_id: str, resident_id: str) -> int:
    with store.db() as conn:
        return conn.execute(
            "SELECT COUNT(*) c FROM r12_life_memory WHERE user_id=? AND world_id=? AND branch_id=? "
            "AND resident_id=? AND deleted=0",
            (user_id, world_id, branch_id, resident_id),
        ).fetchone()["c"]
