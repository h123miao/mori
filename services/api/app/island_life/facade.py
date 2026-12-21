"""R12-01 第一组内部接口 facade（Python 3.12 联调约定）。

模块级函数，参数统一为一个 dict，返回可 JSON 序列化的 dict：
    成功 {ok: true, data: {...}}
    失败 {ok: false, error: {code, message, retryable}}

四个接口：bootstrap / recall / remember / forget。
内部接口不直接暴露公网；user_id 从认证会话取，用户 API 不得传入任意他人 user_id。
不把原始异常、密钥、私聊、健康原文写日志。
"""
from __future__ import annotations

import json
from typing import Any

from .. import animals, store
from . import importer, schema, store_life

# 默认分支
LIVE = "live"

# 档案白名单字段（与居民节点草案一致，不输出正文或未发生的候选经历）
_PROFILE_FIELDS = ("id", "name", "en", "species", "region", "home", "item", "major", "gender", "birthday", "age", "grade")


def _ok(data: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "data": data}


def _fail(code: str, message: str, retryable: bool = False) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message, "retryable": retryable}}


def _scope(args: dict[str, Any]) -> tuple[str, str, str, str] | None:
    """校验并返回 (user_id, world_id, branch_id, resident_id)。"""
    uid = str(args.get("user_id") or "").strip()
    wid = str(args.get("world_id") or uid).strip()
    bid = str(args.get("branch_id") or LIVE).strip()
    rid = str(args.get("resident_id") or "").strip()
    if not uid or not rid:
        return None
    return uid, wid, bid, rid


def _current_revision() -> str:
    with store.db() as conn:
        row = conn.execute("SELECT revision FROM r12_life_source_book ORDER BY imported_at DESC LIMIT 1").fetchone()
    return row["revision"] if row else "v1"


def bootstrap(args: dict[str, Any]) -> dict[str, Any]:
    """初始化居民档案：白名单字段 + revision + ready。

    默认书来自本地已导入的私有材料；未导入时明确提示，不在线重写。
    overrides 只影响本人副本，不改动共享基础书。入住后不一键重置。
    """
    sc = _scope(args)
    if not sc:
        return _fail("invalid_scope", "user_id 与 resident_id 必填")
    uid, wid, bid, rid = sc
    overrides = args.get("overrides") if isinstance(args.get("overrides"), dict) else {}
    with store.db() as conn:
        book = conn.execute(
            "SELECT * FROM r12_life_source_book WHERE resident_id=? ORDER BY imported_at DESC LIMIT 1",
            (rid,),
        ).fetchone()
        nodes = conn.execute(
            "SELECT stage,text FROM r12_life_public_node WHERE resident_id=? ORDER BY seq",
            (rid,),
        ).fetchall()
    card = animals.BY_ID.get(rid, {})
    profile = {k: card.get(k) for k in _PROFILE_FIELDS}
    profile["id"] = rid
    # 中文名与编号以附件/草案为准（草案可能有独立姓名映射）
    if not profile.get("name"):
        profile["name"] = card.get("name_cn")
    # 应用本人副本 overrides（只覆盖白名单键）
    for k, v in overrides.items():
        if k in _PROFILE_FIELDS:
            profile[k] = v
    ready = bool(book)
    data = {
        "profile": profile,
        "revision": book["revision"] if book else None,
        "ready": ready,
        "public_nodes": [{"stage": n["stage"], "text": n["text"]} for n in nodes],
        "public_node_count": len(nodes),
        "source": {
            "name": book["name"] if book else None,
            "version": book["version"] if book else None,
            "han_count": book["han_count"] if book else None,
        } if book else None,
        "note": "共享基础书只读；overrides 只作用于本人副本。公开节点与私有书 ready 分开。" if ready
                else "该居民原稿未导入，未在线重写任何内容。",
    }
    return _ok(data)


def recall(args: dict[str, Any]) -> dict[str, Any]:
    """检索记忆：返回 {id, summary, occurred_at, source_event_id} 最少信息。

    仅本人可用；不返回正文、未来事件或已删除内容。
    """
    sc = _scope(args)
    if not sc:
        return _fail("invalid_scope", "user_id 与 resident_id 必填")
    uid, wid, bid, rid = sc
    cue = str(args.get("cue") or "")
    try:
        limit = int(args.get("limit", 5))
    except (TypeError, ValueError):
        return _fail("invalid_limit", "limit 必须是整数")
    limit = max(1, min(8, limit))
    as_of = args.get("at") or None
    half_life = int(args.get("half_life_days", 30))
    memories = store_life.recall_memories(
        user_id=uid, world_id=wid, branch_id=bid, resident_id=rid,
        cue=cue, limit=limit, as_of=as_of, half_life_days=half_life,
    )
    return _ok({"memories": memories, "count": len(memories)})


def remember(args: dict[str, Any]) -> dict[str, Any]:
    """写入记忆：按 event_id 幂等，重放不重复记忆。

    importance 取 0 到 1；source_ids 为字符串数组。
    """
    sc = _scope(args)
    if not sc:
        return _fail("invalid_scope", "user_id 与 resident_id 必填")
    uid, wid, bid, rid = sc
    event_id = str(args.get("event_id") or "").strip()
    summary = str(args.get("summary") or "").strip()
    if not event_id or not summary:
        return _fail("invalid_args", "event_id 与 summary 必填")
    try:
        importance = float(args.get("importance", 0.5))
    except (TypeError, ValueError):
        return _fail("invalid_importance", "importance 必须是 0 到 1 的数字")
    importance = max(0.0, min(1.0, importance))
    source_ids = args.get("source_ids") or []
    if not isinstance(source_ids, list):
        return _fail("invalid_source_ids", "source_ids 必须是字符串数组")
    source_ids = [str(s) for s in source_ids]
    occurred_at = args.get("at") or args.get("occurred_at") or None
    emotional = bool(args.get("emotional", False))
    mention = bool(args.get("mention", False))
    pinned = bool(args.get("pinned", False))
    row, created = store_life.upsert_memory(
        user_id=uid, world_id=wid, branch_id=bid, resident_id=rid,
        event_id=event_id, summary=summary, importance=importance,
        occurred_at=occurred_at, source_ids=source_ids,
        emotional=emotional, mention=mention, pinned=pinned,
    )
    return _ok({"memory_id": row["memory_id"], "created": created, "event_id": event_id})


def forget(args: dict[str, Any]) -> dict[str, Any]:
    """按来源撤回记忆：action=trash/restore/purge。

    由第三组接收原系统删除信号并分发。删除立即停止召回，恢复只出现一次，
    过期（30天）不可恢复。
    """
    sc = _scope(args)
    if not sc:
        return _fail("invalid_scope", "user_id 必填")
    uid, wid, bid, rid = sc
    source_id = str(args.get("source_id") or "").strip()
    action = str(args.get("action") or "trash").strip()
    if not source_id or action not in ("trash", "restore", "purge"):
        return _fail("invalid_args", "source_id 必填，action 取 trash/restore/purge")
    affected = store_life.forget_by_source(
        user_id=uid, world_id=wid, branch_id=bid,
        resident_id=rid if rid else None, source_id=source_id, action=action,
    )
    return _ok({"affected": affected, "action": action, "source_id": source_id})


# ---------------- 页面联调辅助（供 03 鉴权下发 / 脱敏样例） ----------------
def resident_roster() -> dict[str, Any]:
    """16 人名单：稳定编号 -> 姓名、四区。公开只读，不含正文。"""
    items = []
    for rid in sorted(animals.BY_ID.keys()):
        c = animals.BY_ID[rid]
        items.append({"id": rid, "name": c.get("name_cn"), "region": c.get("region")})
    return {"count": len(items), "items": items}


def residents_by_region() -> dict[str, Any]:
    """四区筛选：每区 4 人。"""
    out: dict[str, list[dict[str, Any]]] = {r: [] for r in animals.REGION_KEYS}
    for rid, c in animals.BY_ID.items():
        r = c.get("region")
        if r in out:
            out[r].append({"id": rid, "name": c.get("name_cn")})
    return {"regions": out}


def public_nodes(args: dict[str, Any]) -> dict[str, Any]:
    """公开经历节点（可由附件草案单独读取，与私有书 ready 分开）。"""
    rid = str(args.get("resident_id") or "").strip()
    if not rid:
        return _fail("invalid_scope", "resident_id 必填")
    with store.db() as conn:
        rows = conn.execute(
            "SELECT stage,text FROM r12_life_public_node WHERE resident_id=? ORDER BY seq", (rid,)
        ).fetchall()
    return _ok({"resident_id": rid, "nodes": [{"stage": r["stage"], "text": r["text"]} for r in rows],
                "count": len(rows)})


def import_diff_preview(args: dict[str, Any]) -> dict[str, Any]:
    """初始化差异预览：overrides 相对共享基础书白名单字段的变化，不实际写入。"""
    sc = _scope(args)
    if not sc:
        return _fail("invalid_scope", "user_id 与 resident_id 必填")
    uid, wid, bid, rid = sc
    overrides = args.get("overrides") if isinstance(args.get("overrides"), dict) else {}
    card = animals.BY_ID.get(rid, {})
    base = {k: card.get(k) for k in _PROFILE_FIELDS}
    changes = []
    for k, v in overrides.items():
        if k in _PROFILE_FIELDS and base.get(k) != v:
            changes.append({"field": k, "from": base.get(k), "to": v})
    return _ok({"resident_id": rid, "changes": changes, "count": len(changes),
                "note": "入住后不一键重置；差异仅预览，写入只影响本人副本。"})


def init_status() -> dict[str, Any]:
    """独立可验证的初始化入口状态：导入了多少本、多少节点、未导入清单。"""
    with store.db() as conn:
        books = conn.execute("SELECT resident_id,name,han_count FROM r12_life_source_book").fetchall()
        nodes = conn.execute("SELECT COUNT(*) c FROM r12_life_public_node").fetchone()["c"]
        conflicts = conn.execute("SELECT COUNT(*) c FROM r12_life_conflict").fetchone()["c"]
    have = {b["resident_id"] for b in books}
    missing = [rid for rid in animals.BY_ID if rid not in have]
    return {
        "ready": len(books) >= 16,
        "imported_books": len(books),
        "total_han": sum(b["han_count"] for b in books),
        "public_nodes": nodes,
        "conflicts": conflicts,
        "missing_residents": missing,
        "note": "初始化状态来自本地已导入材料；未导入时明确提示，不在线生成。",
    }
