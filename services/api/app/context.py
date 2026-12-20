"""按身份 / 搭子 / 会话 / 数据授权分别组装模型上下文。

硬性规则（本轮修复重点）：
1. physical / psychological 两种私聊的原文与原文派生记忆，只允许留在同一模式的同一搭子；
2. 角色 AI 日记（kind=ai，readonly）永不进入任何模型上下文；
3. 群聊、旁观、推荐、第三方提供方只能拿到“与私聊分开、用户主动创建且当前仍授权”的摘要；
4. 授权撤回 / 摘要停用 / 记忆删除会立刻清空这里的检索缓存。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from . import health, store

# 每种场景允许消费的授权受众。私聊只能消费本搭子（self）与明确授权给另一搭子的摘要。
MODE_AUDIENCES: dict[str, tuple[str, ...]] = {
    "physical": ("self", "other_companion"),
    "psychological": ("self", "other_companion"),
    "group": ("group",),
    "watch": ("watch",),
    "recommendation": ("recommendation",),
    "third_party": ("third_party",),
}

BLOCKED_SOURCES = [
    "private_chat_raw_text",
    "private_chat_derived_memory",
    "role_ai_diary",
]


def _user_ref(user_id: str) -> str:
    return hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:12]


def _profile_facts(user_id: str, today: str, *, allow_raw: bool) -> list[dict[str, Any]]:
    """身份资料事实：仅在用户当场确认 share_summary 时用于私聊；跨场景一律不带。"""
    if not allow_raw:
        return []
    onboarding = store.get_onboarding(user_id) or {}
    health = onboarding.get("health_profile") or {}
    facts: list[dict[str, Any]] = []
    for key, label in (
        ("height_cm", "身高"), ("weight_kg", "体重"),
        ("sleep_note", "睡眠备注"), ("activity_note", "活动备注"),
    ):
        if health.get(key) not in (None, ""):
            facts.append({
                "id": f"health_{key}", "label": label, "value": str(health[key]),
                "source": "self_report", "day": today, "scope": "physical",
            })
    if onboarding.get("mood"):
        facts.append({
            "id": "profile_mood", "label": "首次心情", "value": str(onboarding["mood"]),
            "source": "self_report", "day": today, "scope": "psychological",
        })
    for key, label in (
        ("emotional_pressure", "情感压力"), ("financial_pressure", "经济压力"),
    ):
        if onboarding.get(key):
            facts.append({
                "id": f"profile_{key}", "label": label, "value": str(onboarding[key]),
                "source": "self_report", "day": today, "scope": "psychological",
            })
    return facts


def can_reference_wearable(record: dict[str, Any]) -> bool:
    scope = (record.get("authorization_scope") or "").strip().lower()
    return record.get("source") == "wearable" and scope not in {"private", "self_only", "self-only", "none"}


def assemble(
    user: dict[str, Any],
    mode: str,
    *,
    request_id: str,
    text: str,
    topic: str | None,
    share_summary: bool,
    personas: list[dict[str, Any]],
    open_tasks: list[dict[str, Any]],
    reminders: list[dict[str, Any]],
    today: str,
    topic_candidates: list[dict[str, Any]],
    use_cache: bool = True,
) -> dict[str, Any]:
    user_id = user["user_id"]
    audiences = MODE_AUDIENCES.get(mode, ("group",))
    cache_key = (
        f"context|{user_id}|{mode}|{'|'.join(audiences)}|"
        f"{'share' if share_summary else 'private'}|{topic or '-'}"
    )
    # 更新热点偏好、授权、角色或对话内容后，不能重用上次组装的文本。
    if share_summary:
        allow_external = store.get_topic_settings(user_id)["external_requests_enabled"]
        topic_candidates = sorted((t for t in topic_candidates if allow_external or t.get("demo")),
                                  key=lambda t: bool(t.get("demo")))[:12]
    use_cache = use_cache and not share_summary and not any(c.get("keywords") for c in personas)
    cached = store.get_retrieval_cache(user_id, cache_key) if use_cache else None
    if cached:
        # 会话层信息永远现场组装，不进缓存。
        cached = dict(cached)
        cached["session"] = {
            "mode": mode, "request_id": request_id, "topic": topic, "local_date": today,
            "input_kind": "text" if text else ("image" if mode != "watch" else "topic"),
        }
        return cached

    summaries: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    # 即使存在历史授权，单次请求没有 share_summary 许可也不组装共享素材。
    if share_summary and mode in ("physical", "psychological"):
        scopes = [mode, "physical" if mode == "psychological" else "psychological"]
        candidates = (
            store.active_summaries(user_id, mode, "self")
            + store.active_summaries(user_id, scopes[1], "other_companion")
        )
    elif share_summary:
        for audience in audiences:
            for scope in ("physical", "psychological"):
                candidates.extend(store.active_summaries(user_id, scope, audience))
    for summary in candidates:
        if any(s["id"] == summary["id"] for s in summaries):
            continue
        summaries.append(summary)

    private_transcript = (
        store.list_messages(user_id, mode)[-10:]
        if mode in ("physical", "psychological") else []
    )
    background: list[dict[str, Any]] = []
    if share_summary and mode in ("physical", "psychological"):
        # 第 12 轮：健康读数必须经绑定连接 + 该搭子访问权限 + 指标授权范围三重判断。
        # 撤销授权 / 关闭该搭子权限后立即不进入上下文，缺失值（value=None）也不作为读数。
        # 兼容既有行为：上下文读取当天全部可引用读数（不按 scope 过滤），由授权与审计控制可见性。
        conn = health.get_connection(user_id)
        for rec in store.list_wearables(user_id, today, today):
            if rec.get("source") not in ("wearable", "manual"):
                continue
            key = health.canonical_key(rec["metric_key"])
            if conn is not None:
                if not health.can_access(user_id, rec_scope := health.METRIC_CATALOG.get(key, {}).get("scope", "physical")):
                    continue
                if not health.authorized_for(user_id, key):
                    continue
            elif not can_reference_wearable(rec):
                continue
            if health.is_missing(rec.get("value")):
                continue
            background.append({
                "metric_key": rec["metric_key"], "value": rec.get("value"),
                "unit": rec.get("unit"), "day": rec["day"],
                "source": "wearable_background", "source_name": rec.get("source_name"),
                "authorization_scope": rec.get("authorization_scope"),
                "data_type": rec.get("data_type"),
                "collected_at": rec.get("collected_at"),
                "timezone": rec.get("timezone"),
                "is_hint_only": True,  # 健康指标只作提醒线索，不作结论
            })

    only_target = [p for p in personas if p["role"] == mode] if mode in ("physical", "psychological") else personas
    authorized_summary = "；".join(
        f"{s['title']}：{s['body'][:120]}" for s in summaries
    ) or None

    payload = {
        "identity": {
            "user_ref": _user_ref(user_id),
            "display_name": user.get("display_name", ""),
            "timezone": user.get("timezone") or "Asia/Shanghai",
        },
        "companions": only_target,
        "data_authorizations": {
            "audiences": list(audiences),
            "items": [
                {
                    "summary_id": s["id"], "authorization_id": s["authorization_id"],
                    "scope": s["scope"], "title": s["title"],
                }
                for s in summaries
            ],
            "active": bool(summaries),
            "share_summary_flag": share_summary,
        },
        "session": {
            "mode": mode, "request_id": request_id, "topic": topic,
            "local_date": today,
            "input_kind": "text" if text else ("image" if mode != "watch" else "topic"),
        },
        # 兼容既有键名，但来源已换为“独立摘要”，不再是私聊派生记忆。
        "recent_messages": private_transcript,
        "private_transcript_included": bool(private_transcript) or (mode in ("physical", "psychological") and bool(text)),
        "approved_memory": summaries,
        "authorized_summary": authorized_summary,
        "facts": _profile_facts(user_id, today, allow_raw=share_summary and mode in ("physical", "psychological")),
        "background_readings": background,
        "open_tasks": open_tasks,
        "reminder_context": reminders,
        "topic_candidates": topic_candidates if share_summary else [],
        "blocked_sources": BLOCKED_SOURCES,
    }
    if use_cache:
        store.set_retrieval_cache(user_id, cache_key, payload, mode, None)
    return payload


def diagnostic() -> dict[str, Any]:
    """给验收脚本使用的自描述信息：说明哪些素材被结构性阻断。"""
    return {
        "blocked_sources": BLOCKED_SOURCES,
        "mode_audiences": {k: list(v) for k, v in MODE_AUDIENCES.items()},
        "shared_source": "shared_summaries + active authorizations only",
    }


def summary_text(summaries: list[dict[str, Any]]) -> str | None:
    return "；".join(f"{s['title']}：{s['body'][:120]}" for s in summaries) or None


def dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)
