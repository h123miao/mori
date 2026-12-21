"""第十二轮：搭子长期记忆系统。

十位一类的记忆分类、基于「时间衰减 × 重要程度 × 重复强化」的检索排序、
查看/纠正/删除/恢复、删除后 30 天回收站（回收站内禁止模型检索）、
用户与搭子严格隔离、两位搭子只共享用户明确授权的摘要。

设计要点：
- 所有记忆以 (user_id, scope) 隔离；scope ∈ {user, physical, psychological, island}。
  physical 私聊产生的记忆 scope=physical，心理搭子默认检索不到，反之亦然。
- 只有 scope='shared' 且用户已授权的条目会进入另一位搭子的上下文。
- 删除即软删除并写入回收站，purge_after 为 30 天；被删除条目在任何检索中都排除。
- 排序分数 = importance × exp(-age/half_life) × (1 + repetition*0.15) (+ 固定偏好加成)。
  实际中文字数（len(text)）与 token 估算分开记录，绝不混用。
"""
from __future__ import annotations

import math
import os
import re
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query

from . import clock, store
from .auth import current_user, fail

router = APIRouter()

CATEGORIES = (
    "user_basic",        # 用户基本信息
    "interest",          # 兴趣爱好
    "important_person",  # 重要人物
    "recent_event",      # 近期生活事件
    "longterm_goal",     # 长期目标
    "emotion_change",    # 情绪变化
    "health_habit",      # 健康习惯
    "shared_experience", # 共同经历
    "companion_life",    # 搭子自身经历（虚构）
    "island_relation",   # 岛民关系
)
SCOPES = ("user", "physical", "psychological", "shared", "island")
RECYCLE_DAYS = 30
DEFAULT_HALF_LIFE = float(os.getenv("MORI_MEMORY_HALF_LIFE_DAYS", "21"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS lt_memories (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    category TEXT NOT NULL,
    text TEXT NOT NULL,
    importance REAL NOT NULL DEFAULT 0.5,
    repetition INTEGER NOT NULL DEFAULT 0,
    pinned INTEGER NOT NULL DEFAULT 0,
    confirmed_on TEXT NOT NULL,
    last_reinforced TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'chat',
    deleted INTEGER NOT NULL DEFAULT 0,
    deleted_at TEXT,
    purge_after TEXT,
    fictional INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_lt_mem_user ON lt_memories(user_id, scope, deleted);
CREATE TABLE IF NOT EXISTS lt_shared_grants (
    user_id TEXT NOT NULL,
    memory_id TEXT NOT NULL,
    audience TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(user_id, memory_id, audience)
);
CREATE TABLE IF NOT EXISTS lt_usage (
    user_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    day TEXT NOT NULL,
    calls INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(user_id, scope, day)
);
"""


def initialize() -> None:
    with store.db() as conn:
        conn.executescript(SCHEMA)


def _validate(category: str, scope: str) -> None:
    if category not in CATEGORIES:
        fail(400, "invalid_category", "记忆分类不在允许列表内")
    if scope not in SCOPES:
        fail(400, "invalid_scope", "记忆范围不在允许列表内")


def _to_days(text: str) -> date:
    return date.fromisoformat(text[:10])


def score(item: dict[str, Any], today: date, half_life: float = DEFAULT_HALF_LIFE) -> float:
    """时间衰减 × 重要程度 × 重复强化；固定记忆不随时间衰减到 0。"""
    age = max(0, (today - _to_days(item["last_reinforced"])).days)
    decay = 0.5 ** (age / max(1.0, half_life))
    if item.get("pinned"):
        decay = max(decay, 0.85)  # 用户长期保留的重要经历
    repetition = int(item.get("repetition", 0))
    return round(min(1.0, float(item["importance"]) * decay * (1 + 0.15 * repetition)), 6)


def _row(r: Any) -> dict[str, Any]:
    return {
        "id": r["id"], "scope": r["scope"], "category": r["category"],
        "text": r["text"], "importance": r["importance"], "repetition": r["repetition"],
        "pinned": bool(r["pinned"]), "confirmed_on": r["confirmed_on"],
        "last_reinforced": r["last_reinforced"], "source": r["source"],
        "fictional": bool(r["fictional"]), "deleted": bool(r["deleted"]),
        "deleted_at": r["deleted_at"], "purge_after": r["purge_after"],
    }


def add(
    user_id: str, scope: str, category: str, text: str, *, importance: float = 0.5,
    source: str = "chat", today: str | None = None, fictional: bool = False,
) -> dict[str, Any]:
    """新增记忆；同范围同分类相同文本视为重复提及，得到强化而非重复条目。"""
    _validate(category, scope)
    text = (text or "").strip()
    if not text:
        fail(400, "empty_memory", "记忆内容不能为空")
    if category == "companion_life":
        fictional = True
    day = today or store.now_iso()[:10]
    with store.db() as conn:
        row = conn.execute(
            "SELECT * FROM lt_memories WHERE user_id=? AND scope=? AND category=? AND text=? AND deleted=0",
            (user_id, scope, category, text),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE lt_memories SET repetition=repetition+1, importance=MIN(1.0, importance+0.05), "
                "last_reinforced=? WHERE id=?", (day, row["id"]),
            )
            return _row(conn.execute("SELECT * FROM lt_memories WHERE id=?", (row["id"],)).fetchone())
        mid = store.new_id("mem")
        conn.execute(
            "INSERT INTO lt_memories(id,user_id,scope,category,text,importance,repetition,pinned,"
            "confirmed_on,last_reinforced,source,fictional) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (mid, user_id, scope, category, text, max(0.0, min(1.0, importance)), 0, 0,
             day, day, source, 1 if fictional else 0),
        )
        return _row(conn.execute("SELECT * FROM lt_memories WHERE id=?", (mid,)).fetchone())


def list_items(user_id: str, *, scope: str | None = None, category: str | None = None,
               include_deleted: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM lt_memories WHERE user_id=?"
    args: list[Any] = [user_id]
    if not include_deleted:
        sql += " AND deleted=0"
    if scope:
        _validate(category or "user_basic", scope)
        sql += " AND scope=?"
        args.append(scope)
    if category:
        sql += " AND category=?"
        args.append(category)
    sql += " ORDER BY confirmed_on DESC"
    with store.db() as conn:
        return [_row(r) for r in conn.execute(sql, args).fetchall()]


def recall(user_id: str, role: str, *, limit: int = 8, today: str | None = None,
           include_recycled: bool = False) -> list[dict[str, Any]]:
    """按角色检索可用记忆。回收站条目（含已删除）绝不进入模型上下文。"""
    if role not in ("physical", "psychological", "user", "group"):
        fail(400, "invalid_role", "角色不合法")
    today_d = date.fromisoformat((today or store.now_iso())[:10])
    # 可见范围：本人资料 + 本搭子记忆 + 岛民关系；群聊可看双方共享摘要。
    scopes = {"user", "island"}
    if role in ("physical", "psychological"):
        scopes.add(role)
        scopes.add("shared")
    elif role == "group":
        scopes = {"shared"}  # group only receives explicitly approved summaries
    with store.db() as conn:
        rows = conn.execute(
            "SELECT * FROM lt_memories WHERE user_id=? AND deleted=0", (user_id,)
        ).fetchall()
        grants = {
            r["memory_id"] for r in conn.execute(
                "SELECT memory_id FROM lt_shared_grants WHERE user_id=? AND audience=? AND revoked=0",
                (user_id, role),
            ).fetchall()
        }
    items = []
    for r in rows:
        if r["scope"] not in scopes:
            continue
        # 共享记忆必须经用户明确授权给该受众。
        if r["scope"] == "shared" and r["id"] not in grants and role != "user":
            continue
        item = _row(r)
        item["score"] = score(item, today_d)
        items.append(item)
    items.sort(key=lambda x: -x["score"])
    return items[:limit]


def correct(user_id: str, memory_id: str, text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        fail(400, "empty_memory", "纠正内容不能为空")
    with store.db() as conn:
        r = conn.execute("SELECT * FROM lt_memories WHERE id=? AND user_id=?", (memory_id, user_id)).fetchone()
        if not r:
            fail(404, "not_found", "记忆不存在")
        conn.execute("UPDATE lt_memories SET text=?, last_reinforced=? WHERE id=?",
                     (text, store.now_iso()[:10], memory_id))
        return _row(conn.execute("SELECT * FROM lt_memories WHERE id=?", (memory_id,)).fetchone())


def pin(user_id: str, memory_id: str, pinned: bool) -> dict[str, Any]:
    with store.db() as conn:
        r = conn.execute("SELECT * FROM lt_memories WHERE id=? AND user_id=?", (memory_id, user_id)).fetchone()
        if not r:
            fail(404, "not_found", "记忆不存在")
        conn.execute("UPDATE lt_memories SET pinned=? WHERE id=?", (1 if pinned else 0, memory_id))
        return _row(conn.execute("SELECT * FROM lt_memories WHERE id=?", (memory_id,)).fetchone())


def delete(user_id: str, memory_id: str) -> dict[str, Any]:
    """软删除进入 30 天回收站；期间检索强制排除。"""
    with store.db() as conn:
        r = conn.execute("SELECT * FROM lt_memories WHERE id=? AND user_id=?", (memory_id, user_id)).fetchone()
        if not r or r["deleted"]:
            fail(404, "not_found", "记忆不存在或已删除")
        now = store.now_iso()
        purge = (clock.utc_now() + timedelta(days=RECYCLE_DAYS)).isoformat(timespec="seconds").replace("+00:00", "Z")
        conn.execute("UPDATE lt_memories SET deleted=1, deleted_at=?, purge_after=? WHERE id=?",
                     (now, purge, memory_id))
        # 删除即撤销所有共享授权。
        conn.execute("UPDATE lt_shared_grants SET revoked=1 WHERE user_id=? AND memory_id=?",
                     (user_id, memory_id))
        return {"id": memory_id, "state": "recycled", "purge_after": purge,
                "message": f"已移入回收站，{RECYCLE_DAYS} 天后清除；期间模型不再检索"}


def restore(user_id: str, memory_id: str) -> dict[str, Any]:
    with store.db() as conn:
        r = conn.execute("SELECT * FROM lt_memories WHERE id=? AND user_id=?", (memory_id, user_id)).fetchone()
        if not r or not r["deleted"]:
            fail(404, "not_found", "回收站条目不存在")
        # 过期判断用纯日期比较，避免时区歧义。
        if r["purge_after"] and store.now_iso()[:10] >= r["purge_after"][:10]:
            conn.execute("DELETE FROM lt_memories WHERE id=?", (memory_id,))
            fail(410, "recycle_expired", "已超过 30 天保留期，条目已清除")
        conn.execute("UPDATE lt_memories SET deleted=0, deleted_at=NULL, purge_after=NULL WHERE id=?",
                     (memory_id,))
        return {"id": memory_id, "state": "restored", "message": "已恢复；如需跨搭子共享请重新授权"}


def list_recycle(user_id: str) -> list[dict[str, Any]]:
    with store.db() as conn:
        rows = conn.execute(
            "SELECT * FROM lt_memories WHERE user_id=? AND deleted=1 ORDER BY deleted_at DESC", (user_id,)
        ).fetchall()
    out = []
    for r in rows:
        item = _row(r)
        remaining = 0
        if r["purge_after"]:
            remaining = max(0, (_to_days(r["purge_after"]) - clock.utc_now().date()).days)
        item["days_remaining"] = remaining
        out.append(item)
    return out


def purge_expired(user_id: str) -> int:
    today = store.now_iso()[:10]
    with store.db() as conn:
        cur = conn.execute(
            "DELETE FROM lt_memories WHERE user_id=? AND deleted=1 AND purge_after<=?", (user_id, today)
        )
        return cur.rowcount


def grant_share(user_id: str, memory_id: str, audience: str) -> dict[str, Any]:
    if audience not in ("physical", "psychological", "group"):
        fail(400, "invalid_audience", "受众不合法")
    with store.db() as conn:
        r = conn.execute("SELECT * FROM lt_memories WHERE id=? AND user_id=? AND deleted=0",
                         (memory_id, user_id)).fetchone()
        if not r:
            fail(404, "not_found", "记忆不存在或已删除")
        if r["scope"] != "shared" and r["category"] != "shared_experience":
            fail(400, "summary_required", "请先创建独立共享摘要，不可转发专属记忆")
        conn.execute("INSERT OR REPLACE INTO lt_shared_grants(user_id,memory_id,audience,created_at,revoked) "
                     "VALUES(?,?,?,?,0)", (user_id, memory_id, audience, store.now_iso()))
        if r["scope"] != "shared":
            conn.execute("UPDATE lt_memories SET scope='shared' WHERE id=?", (memory_id,))
    return {"id": memory_id, "audience": audience, "state": "granted",
            "message": "已授权共享给指定搭子/场景"}


# ---------------- HTTP 路由 ----------------

@router.get("/longterm/categories")
def categories(user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"categories": list(CATEGORIES), "scopes": list(SCOPES),
            "recycle_days": RECYCLE_DAYS, "half_life_days": DEFAULT_HALF_LIFE,
            "ranking": "importance × exp(-age/half_life) × (1+0.15×repetition)"}


@router.post("/longterm/memories")
def api_add(payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return add(user["user_id"], payload.get("scope", "user"), payload.get("category", "recent_event"),
               payload.get("text", ""), importance=float(payload.get("importance", 0.5)),
               source=payload.get("source", "chat"), today=payload.get("day"))


@router.get("/longterm/memories")
def api_list(scope: str | None = Query(None), category: str | None = Query(None),
             user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"items": list_items(user["user_id"], scope=scope, category=category)}


@router.get("/longterm/recall")
def api_recall(role: str = Query("physical"), limit: int = Query(8),
               user: dict = Depends(current_user)) -> dict[str, Any]:
    items = recall(user["user_id"], role, limit=limit)
    return {"items": items, "note": "回收站条目与未授权共享条目已排除；scores 为检索权重，非 token"}


@router.patch("/longterm/memories/{memory_id}")
def api_correct(memory_id: str, payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    if "pinned" in payload:
        return pin(user["user_id"], memory_id, bool(payload["pinned"]))
    return correct(user["user_id"], memory_id, payload.get("text", ""))


@router.delete("/longterm/memories/{memory_id}")
def api_delete(memory_id: str, user: dict = Depends(current_user)) -> dict[str, Any]:
    return delete(user["user_id"], memory_id)


@router.post("/longterm/memories/{memory_id}/restore")
def api_restore(memory_id: str, user: dict = Depends(current_user)) -> dict[str, Any]:
    return restore(user["user_id"], memory_id)


@router.get("/longterm/recycle")
def api_recycle(user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"items": list_recycle(user["user_id"])}


@router.post("/longterm/purge")
def api_purge(user: dict = Depends(current_user)) -> dict[str, Any]:
    return {"purged": purge_expired(user["user_id"])}


@router.post("/longterm/memories/{memory_id}/share")
def api_share(memory_id: str, payload: dict, user: dict = Depends(current_user)) -> dict[str, Any]:
    return grant_share(user["user_id"], memory_id, payload.get("audience", "psychological"))
