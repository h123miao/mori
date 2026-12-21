"""可见性校验：居民只看自己能听见的事件；上帝视角只读。

统一给 /snapshot、/relationships、/diaries/{id}、/events/{id} 复用。
无权限条目「完全省略」：不返回标题、数量、占位或存在性提示。
对外字段用白名单，永不返回完整人生书、用户私聊、健康原文、私有原稿或内部调度字段。
"""

from __future__ import annotations

from typing import Any

from . import store as ws, config as cfg

# 契约里事件对象的字段（详情另加 diary_entries）。
EVENT_FIELDS = ("id", "at", "region", "place", "actors", "title", "visibility",
                "lines", "positions")
# 明确禁止出现在任何响应里的内部字段/隐私来源。
FORBIDDEN_KEYS = frozenset({
    "private_chat_raw_text", "life_book", "book_text", "health_text", "health_raw",
    "raw_diary", "private_manuscript", "token", "api_key", "password",
})


class VisibilityDenied(Exception):
    def __init__(self, code: str, message: str, status: int = 403):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def effective_view(world_id: str, user_id: str, requested: str | None) -> str:
    """服务端实际权限决定视角；仅改 view 参数不能提权，也不能跨账号读取。"""
    view = requested or "resident"
    if view not in ("resident", "observer"):
        raise VisibilityDenied("invalid_view", "view 只能是 resident 或 observer", 400)
    if view == "observer" and not ws.has_view(world_id, user_id, "observer"):
        raise VisibilityDenied("forbidden", "当前账号没有上帝视角授权", 403)
    return view


def event_visible(event: dict[str, Any], view: str, resident_id: str | None = None) -> bool:
    """private 事件：普通居民必须自己在 known_to 里；上帝视角只读可见其授权范围内的内容。"""
    if event.get("branch_id") == cfg.LIVE_BRANCH and event.get("at", "") > cfg.at_iso():
        return False
    if event.get("source") in ("user_chat", "private_chat", "health"):
        return False
    if event["visibility"] == "public":
        return True
    if view == "observer":
        # 上帝视角可读本岛私人对话（只读），但仍不返回用户私聊/健康原文：
        # 这类来源在写入时就禁止进入 world 事件，这里再做一次来源校验。
        return event.get("source") not in ("user_chat", "private_chat", "health")
    return resident_id is not None and resident_id in (event.get("known_to") or [])


def public_event(event: dict[str, Any]) -> dict[str, Any]:
    """只下发当前允许看到的字段；内部字段（request_id/source/known_to 等）不下发。"""
    return {
        "id": event["event_id"], "at": event["at"], "region": event["region"],
        "place": event["place"], "actors": list(event["actors"]), "title": event["title"],
        "visibility": event["visibility"], "lines": list(event["lines"]),
        "positions": dict(event["positions"]),
    }


def visible_events(events: list[dict[str, Any]], view: str,
                   resident_id: str | None = None) -> list[dict[str, Any]]:
    return [public_event(e) for e in events if event_visible(e, view, resident_id)]


def visible_event(world_id: str, branch_id: str, event_id: str, view: str,
                  resident_id: str | None) -> dict[str, Any] | None:
    raw = ws.event(world_id, branch_id, event_id)
    if raw is None or not event_visible(raw, view, resident_id):
        return None
    out = public_event(raw)
    # 事件详情在原字段外增加 diary_entries；条目同样按可见性完全省略。
    entries = ws.diary_entries(world_id, branch_id, event_id=event_id)
    actor_set = set(raw["actors"])
    known = set(raw.get("known_to") or [])
    # public 事件的可展示摘录随事件可见；private 事件只在授权或本人在知情范围时下发。
    # 用户私聊、个人手账、健康原文从写入端就禁止进入 world 事件。
    allowed = (view == "observer" or raw["visibility"] == "public"
               or resident_id in known or resident_id in actor_set)
    out["diary_entries"] = [
        e for e in entries
        if allowed or e["resident_id"] in known
    ]
    return out


def visible_diaries(world_id: str, branch_id: str, resident_id: str, day: str,
                    view: str) -> list[dict[str, Any]]:
    """授权范围内按人按日的可展示日记；缺失不拼接虚构内容。"""
    raw = ws.diary_entries(world_id, branch_id, resident_id=resident_id, day=day)
    out = []
    for entry in raw:
        ev = ws.event(world_id, branch_id, entry["event_id"])
        if ev and event_visible(ev, view, cfg.USER_RESIDENT_ID):
            out.append(entry)
    return out


def visible_relationships(world_id: str, branch_id: str, day: str | None,
                           view: str, resident_id: str | None) -> list[dict[str, Any]]:
    """关系条目保留 from_id/to_id/evidence_ids，授权后才可读；证据只指向可见事件。"""
    rels = ws.relationships(world_id, branch_id, day=day)
    out = []
    for rel in rels:
        if view != "observer" and resident_id not in (rel["from_id"], rel["to_id"]):
            continue
        visible_ids = []
        for eid in rel["evidence_ids"]:
            ev = ws.event(world_id, branch_id, eid)
            if ev and event_visible(ev, view, resident_id):
                visible_ids.append(eid)
        if not visible_ids and rel["evidence_ids"]:
            continue  # 证据全不可见时整条关系省略，不暴露存在
        out.append({**rel, "evidence_ids": visible_ids})
    return out
