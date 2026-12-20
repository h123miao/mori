"""第十二轮：运动健康真实数据域。

设计原则（与 ROUND11 的穿戴基础一脉相承，绝不回退）：
1. 只读用户主动授权、且来自可溯源渠道的观测值；不编造设备测量结果。
2. 缺失（None / "missing"）与数值 0 严格区分：0 是真实读数，缺失是"没有数据"。
3. 日期归属统一按北京时间（Asia/Shanghai），与 collected_at 的时区无关。
4. 重复同步按 (user, external_id) 或 (user, day, metric, source) 去重；值变化才更新。
5. 用户撤销授权后，所有读取路径立即拒绝，聊天上下文与报告同步排除。
6. 生理搭子与心理搭子的数据访问分别开关，互不影响。
7. 华为官方未开放 / 个人开发者不可申请 / 需派生的指标，明确标注，允许用户手动补录。

数据来源分级（source）：
- wearable：真实设备/Health Kit 授权读数（external_id 非空、collected_at 可溯源）。
- manual：用户手动补录（本人自报，非设备测量）。
- demo：演示数据，永不参与真实统计，也不得作为同步成功证据。

注意：本模块不负责"假装同步成功"。真实华为接口在拿到凭据前不可用，
本模块只提供可扩展的接入点与严格的、可测试的数据管道。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import clock, store

# ---------------------------------------------------------------------------
# 指标目录：对齐华为 Health Service Kit 官方开放数据（2026 年文档）
# open_level: basic=个人/企业均可申请；advanced=仅企业（个人开发者不可申请）
# huawei_support: supported=官方直接开放；derived=需由官方原始数据派生；
#                 unsupported=官方未开放（如"元气值"）；manual_only=需用户主动授权或手动补录
# ---------------------------------------------------------------------------
METRIC_CATALOG: dict[str, dict[str, Any]] = {
    # ---- 生理：华为官方基础开放 ----
    "steps": {"label": "每日步数", "scope": "physical", "unit": "步", "huawei_type": "com.huawei.continuous.steps.delta", "open_level": "basic", "huawei_support": "supported"},
    "distance": {"label": "运动距离", "scope": "physical", "unit": "米", "huawei_type": "com.huawei.continuous.distance.delta", "open_level": "basic", "huawei_support": "supported"},
    "calories": {"label": "运动消耗热量", "scope": "physical", "unit": "千卡", "huawei_type": "com.huawei.continuous.calories.burnt.total", "open_level": "basic", "huawei_support": "supported"},
    "activity": {"label": "运动时长及类型", "scope": "physical", "unit": "分钟", "huawei_type": "com.huawei.health.record.activity", "open_level": "basic", "huawei_support": "supported"},
    "heart_rate": {"label": "最近心率", "scope": "physical", "unit": "次/分", "huawei_type": "com.huawei.instantaneous.heart_rate", "open_level": "basic", "huawei_support": "supported"},
    "resting_hr": {"label": "静息心率", "scope": "physical", "unit": "次/分", "huawei_type": "com.huawei.continuous.resting_heart_rate", "open_level": "basic", "huawei_support": "supported", "alias_of": "resting_hr_bpm"},
    "spo2": {"label": "血氧饱和度", "scope": "physical", "unit": "%", "huawei_type": "com.huawei.instantaneous.spo2", "open_level": "basic", "huawei_support": "supported", "alias_of": "spo2_percent"},
    "sleep": {"label": "睡眠时长", "scope": "physical", "unit": "分钟", "huawei_type": "com.huawei.health.record.sleep", "open_level": "basic", "huawei_support": "supported", "alias_of": "sleep_minutes"},
    "sleep_deep": {"label": "深睡时长", "scope": "physical", "unit": "分钟", "huawei_type": "sleep.stage.deep", "open_level": "basic", "huawei_support": "derived"},
    "sleep_light": {"label": "浅睡时长", "scope": "physical", "unit": "分钟", "huawei_type": "sleep.stage.light", "open_level": "basic", "huawei_support": "derived"},
    "sleep_awake": {"label": "清醒时长", "scope": "physical", "unit": "分钟", "huawei_type": "sleep.stage.awake", "open_level": "basic", "huawei_support": "derived"},
    "sleep_quality": {"label": "睡眠质量", "scope": "physical", "unit": "", "huawei_type": "derived.from.sleep.stage", "open_level": "basic", "huawei_support": "derived", "alias_of": "sleep_quality_label"},
    "height": {"label": "身高", "scope": "physical", "unit": "厘米", "huawei_type": "com.huawei.continuous.height", "open_level": "basic", "huawei_support": "supported"},
    "weight": {"label": "体重", "scope": "physical", "unit": "千克", "huawei_type": "com.huawei.continuous.body_weight", "open_level": "basic", "huawei_support": "supported"},
    "bmi": {"label": "BMI", "scope": "physical", "unit": "", "huawei_type": "derived.from.height.weight", "open_level": "basic", "huawei_support": "derived"},
    # ---- 生理：高阶 / 主动授权 ----
    "menstrual": {"label": "经期记录", "scope": "physical", "unit": "", "huawei_type": "com.huawei.health.record.menstrual", "open_level": "advanced", "huawei_support": "manual_only"},
    # ---- 心理：官方有开放或可派生 ----
    "stress": {"label": "压力指数", "scope": "psychological", "unit": "", "huawei_type": "com.huawei.continuous.stress", "open_level": "basic", "huawei_support": "supported", "alias_of": "stress_index"},
    "stress_trend": {"label": "压力变化趋势", "scope": "psychological", "unit": "", "huawei_type": "derived.from.stress", "open_level": "basic", "huawei_support": "derived"},
    "mood": {"label": "情绪健康记录", "scope": "psychological", "unit": "", "huawei_type": "com.huawei.continuous.emotion", "open_level": "basic", "huawei_support": "supported", "alias_of": "emotion_tag"},
    "mood_trend": {"label": "情绪变化趋势", "scope": "psychological", "unit": "", "huawei_type": "derived.from.emotion", "open_level": "basic", "huawei_support": "derived"},
    "vitality": {"label": "元气值", "scope": "psychological", "unit": "", "huawei_type": "none", "open_level": "basic", "huawei_support": "unsupported"},
}

# 报告/上下文沿用的历史 metric key -> 目录 key（保证与第 06/08/11 轮数据兼容）
LEGACY_ALIAS: dict[str, str] = {
    "sleep_minutes": "sleep", "spo2_percent": "spo2", "resting_hr_bpm": "resting_hr",
    "sleep_quality_label": "sleep_quality", "stress_index": "stress", "vitality_score": "vitality",
    "emotion_tag": "mood", "activity_minutes": "activity",
}

MISSING_TOKENS = {None, "", "missing", "null", "none", "暂无记录"}


def canonical_key(metric_key: str) -> str:
    """把历史 key / 目录别名归一到目录主键。"""
    if metric_key in METRIC_CATALOG:
        return metric_key
    if metric_key in LEGACY_ALIAS:
        return LEGACY_ALIAS[metric_key]
    for key, meta in METRIC_CATALOG.items():
        if meta.get("alias_of") == metric_key:
            return key
    return metric_key


def is_missing(value: Any) -> bool:
    """缺失判定：None/空串/缺失标记算缺失；0 与 '0' 不是缺失。"""
    if value is None:
        return True
    if isinstance(value, str) and value.strip().lower() in MISSING_TOKENS:
        return True
    return False


def beijing_day(collected_at: str | None, fallback_day: str) -> str:
    """按北京时间归属日期。collected_at 带时区时先转 Asia/Shanghai 再取日期。"""
    if not collected_at:
        return fallback_day
    text = collected_at[:-1] + "+00:00" if collected_at.endswith("Z") else collected_at
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return fallback_day
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(clock.zone_of("Asia/Shanghai")).date().isoformat()


def catalog_out() -> list[dict[str, Any]]:
    """给前端的指标能力清单：明确哪些可申请、哪些需手动补录。"""
    items = []
    for key, meta in METRIC_CATALOG.items():
        items.append({
            "metric_key": key, "label": meta["label"], "scope": meta["scope"],
            "unit": meta["unit"], "open_level": meta["open_level"],
            "huawei_support": meta["huawei_support"],
            "huawei_data_type": meta["huawei_type"],
            "manual_entry_allowed": meta["huawei_support"] in ("unsupported", "manual_only", "derived"),
        })
    return items


# ---------------------------------------------------------------------------
# 连接（绑定 / 授权）存储
# ---------------------------------------------------------------------------
def get_connection(user_id: str) -> dict[str, Any] | None:
    with store.db() as conn:
        row = conn.execute(
            "SELECT * FROM health_connections WHERE user_id=?", (user_id,)
        ).fetchone()
    if not row:
        return None
    result = dict(row)
    result["authorized_scopes"] = json.loads(result.get("authorized_scopes_json") or "[]")
    result["physical_access"] = bool(result.get("physical_access"))
    result["psychological_access"] = bool(result.get("psychological_access"))
    result.pop("authorized_scopes_json", None)
    return result


def _default_connection(user_id: str) -> dict[str, Any]:
    return {
        "user_id": user_id, "provider": "none", "status": "unbound",
        "authorized_scopes": [], "physical_access": True, "psychological_access": True,
        "source_name": None, "external_account": None, "last_sync_at": None,
        "last_sync_status": None, "revoked_at": None, "created_at": clock.now_iso(),
    }


def upsert_connection(user_id: str, **fields: Any) -> dict[str, Any]:
    """创建/更新绑定。返回最新连接状态。"""
    current = get_connection(user_id) or _default_connection(user_id)
    current.update(fields)
    with store.db() as conn:
        conn.execute(
            "INSERT INTO health_connections "
            "(user_id,provider,status,authorized_scopes_json,physical_access,psychological_access,"
            "source_name,external_account,last_sync_at,last_sync_status,revoked_at,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "provider=excluded.provider,status=excluded.status,"
            "authorized_scopes_json=excluded.authorized_scopes_json,"
            "physical_access=excluded.physical_access,psychological_access=excluded.psychological_access,"
            "source_name=excluded.source_name,external_account=excluded.external_account,"
            "last_sync_at=excluded.last_sync_at,last_sync_status=excluded.last_sync_status,"
            "revoked_at=excluded.revoked_at,updated_at=excluded.updated_at",
            (
                user_id, current["provider"], current["status"],
                json.dumps(current["authorized_scopes"], ensure_ascii=False),
                int(current["physical_access"]), int(current["psychological_access"]),
                current.get("source_name"), current.get("external_account"),
                current.get("last_sync_at"), current.get("last_sync_status"),
                current.get("revoked_at"), current["created_at"], clock.now_iso(),
            ),
        )
        store.bump_version(user_id, conn)
    return get_connection(user_id)  # type: ignore[return-value]


def revoke_connection(user_id: str) -> dict[str, Any]:
    """撤销授权：立即断开；读取路径据此拒绝访问。"""
    current = get_connection(user_id) or _default_connection(user_id)
    return upsert_connection(
        user_id, status="revoked", revoked_at=clock.now_iso(),
        authorized_scopes=[], physical_access=False, psychological_access=False,
        last_sync_status="revoked",
    )


def unbind_connection(user_id: str) -> dict[str, Any]:
    """解除绑定（保留撤销审计）：状态回退未绑定。"""
    current = get_connection(user_id) or _default_connection(user_id)
    return upsert_connection(
        user_id, status="unbound", provider="none", external_account=None,
        authorized_scopes=[], physical_access=True, psychological_access=True,
        last_sync_status="unbound",
    )


def can_access(user_id: str, scope: str) -> bool:
    """某搭子当前能否访问健康数据。

    向后兼容：从未建立过 R12 健康连接的账户（旧 /v1/wearables/import 路径）沿用旧规则，
    只要记录本身可引用即可；一旦建立连接（含撤销），则以连接状态/权限为准。
    这样旧测试与既有客户端不受影响，同时显式撤销能立即阻断。
    """
    conn = get_connection(user_id)
    if conn is None:
        return True  # 无 R12 连接记录：走旧规则，由记录级 scope 判断
    if conn["status"] != "connected":
        return False  # 已撤销/已解绑：一律拒绝
    if scope == "physical":
        return conn["physical_access"]
    if scope == "psychological":
        return conn["psychological_access"]
    return False


def authorized_for(user_id: str, metric_key: str) -> bool:
    """指标是否在授权范围（授权 scope 存的是 huawei 数据类型或 metric key）。"""
    conn = get_connection(user_id)
    if conn is None:
        return True  # 无 R12 连接：旧记录按记录级授权范围判断
    if conn["status"] != "connected":
        return False
    scopes = set(conn["authorized_scopes"])
    if not scopes:
        return True  # 未细分时按已连接整体授权处理
    key = canonical_key(metric_key)
    meta = METRIC_CATALOG.get(key, {})
    candidates = {key, meta.get("huawei_type", ""), meta.get("alias_of", "")}
    return bool(scopes & {c for c in candidates if c})


# ---------------------------------------------------------------------------
# 同步（增量 / 历史补同步 / 去重 / 溯源 / 缺失标记）
# ---------------------------------------------------------------------------
def record_sync_run(user_id: str, *, status: str, accepted: int, updated: int,
                    unchanged: int, mode: str, window_start: str | None,
                    window_end: str | None, note: str | None = None) -> str:
    run_id = store.new_id("sync")
    with store.db() as conn:
        conn.execute(
            "INSERT INTO health_sync_runs "
            "(id,user_id,status,accepted,updated,unchanged,mode,window_start,window_end,note,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, user_id, status, accepted, updated, unchanged, mode,
             window_start, window_end, note, clock.now_iso()),
        )
    return run_id


def list_sync_runs(user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    with store.db() as conn:
        rows = conn.execute(
            "SELECT * FROM health_sync_runs WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def sync_observations(user_id: str, records: list[dict[str, Any]], *,
                      mode: str = "incremental", require_connection: bool = True) -> dict[str, Any]:
    """写入健康观测。

    require_connection=True 时，未连接/已撤销的账户一律拒绝（不得绕过授权）。
    每条记录可带 missing=True 表示"设备未返回该项"，此时 value=None 但与"未同步"区分：
    缺失记录会落库并带 data_kind=missing，报告统计时排除但覆盖天数可知晓。
    """
    conn_state = get_connection(user_id)
    if require_connection and (not conn_state or conn_state["status"] != "connected"):
        return {"ok": False, "reason": "not_connected", "accepted": 0, "updated": 0, "unchanged": 0}

    today = store.user_today({"user_id": user_id, "timezone": (conn_state or {}).get("timezone") or "Asia/Shanghai"})
    start, end = store.wearable_window({"user_id": user_id, "timezone": "Asia/Shanghai"})
    clean: list[dict[str, Any]] = []
    for rec in records:
        day = rec.get("day") or beijing_day(rec.get("collected_at"), today.isoformat())
        # 历史补同步允许更早日期，但不得超出穿戴时间窗（默认 366 天）
        try:
            day_date = date.fromisoformat(day)
        except ValueError:
            continue
        if not (start <= day_date <= end):
            continue
        key = canonical_key(str(rec.get("metric_key", "")))
        if not key or key not in METRIC_CATALOG:
            continue
        scope = METRIC_CATALOG[key]["scope"]
        if not can_access(user_id, scope) or not authorized_for(user_id, key):
            continue
        if rec.get("source") not in ("wearable", "manual"):
            continue  # demo 永不进入真实同步
        clean.append({
            "day": day,
            "metric_key": key,
            "value": None if rec.get("missing") else rec.get("value"),
            "unit": rec.get("unit") or METRIC_CATALOG[key]["unit"],
            "source": rec["source"],
            "source_name": rec.get("source_name") or (conn_state or {}).get("source_name") or "Health Connect",
            "external_id": rec.get("external_id"),
            "collected_at": rec.get("collected_at"),
            "timezone": rec.get("timezone") or "Asia/Shanghai",
            "authorization_scope": rec.get("authorization_scope") or json.dumps(conn_state.get("authorized_scopes", []) if conn_state else []),
            "data_type": rec.get("data_type") or METRIC_CATALOG[key]["huawei_type"],
            "data_kind": "missing" if rec.get("missing") else "observed",
        })

    accepted, updated, unchanged = store.import_wearables(user_id, clean)
    status = "ok" if (accepted or updated) else "no_new_data"
    run_id = record_sync_run(
        user_id, status=status, accepted=accepted, updated=updated, unchanged=unchanged,
        mode=mode, window_start=start.isoformat(), window_end=end.isoformat(),
        note=f"mode={mode}; records={len(clean)}",
    )
    if conn_state:
        upsert_connection(
            user_id, last_sync_at=clock.now_iso(), last_sync_status=status,
        )
    return {"ok": True, "run_id": run_id, "accepted": accepted,
            "updated": updated, "unchanged": unchanged, "status": status}


def delete_synced_data(user_id: str, *, metric_key: str | None = None,
                       day: str | None = None) -> int:
    """删除已同步数据（可按指标/日期），带审计。返回删除条数。"""
    clauses = ["user_id=?", "source IN ('wearable','manual')"]
    params: list[Any] = [user_id]
    if metric_key:
        clauses.append("metric_key=?")
        params.append(canonical_key(metric_key))
    if day:
        clauses.append("day=?")
        params.append(day)
    where = " AND ".join(clauses)
    with store.db() as conn:
        cur = conn.execute(f"DELETE FROM wearable_records WHERE {where}", params)
        deleted = cur.rowcount
        conn.execute(
            "INSERT INTO health_sync_runs "
            "(id,user_id,status,accepted,updated,unchanged,mode,window_start,window_end,note,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (store.new_id("sync"), user_id, "data_deleted", 0, 0, deleted,
             "delete", None, None, f"metric={metric_key};day={day}", clock.now_iso()),
        )
    if deleted:
        store.bump_version(user_id)
    return deleted


# ---------------------------------------------------------------------------
# 读取聊天上下文 / 报告：统一走可访问性判断，撤销后立即为空
# ---------------------------------------------------------------------------
def readable_observations(user_id: str, scope: str, start: str, end: str) -> list[dict[str, Any]]:
    if not can_access(user_id, scope):
        return []
    from . import context as _ctx  # 局部导入避免循环依赖
    records = store.list_wearables(user_id, start, end)
    out = []
    for rec in records:
        if rec.get("source") not in ("wearable", "manual"):
            continue
        conn = get_connection(user_id)
        if conn is None:
            # 旧路径：沿用记录级判断是否可引用（authorization_scope 非 private）。
            if not _ctx.can_reference_wearable(rec):
                continue
        key = canonical_key(rec["metric_key"])
        if METRIC_CATALOG.get(key, {}).get("scope") != scope:
            continue
        if not authorized_for(user_id, key):
            continue
        item = dict(rec)
        # 保留原始 metric_key（基线契约与既有客户端依赖 stress_index 等历史键名）。
        item["canonical_metric_key"] = key
        out.append(item)
    return out


def latest_value(records: list[dict[str, Any]], metric_key: str) -> Any:
    key = canonical_key(metric_key)
    items = sorted((r for r in records if r["metric_key"] == key and not is_missing(r.get("value"))),
                   key=lambda r: r.get("collected_at") or r["day"])
    return items[-1].get("value") if items else None


def _number(value: Any) -> float | None:
    if is_missing(value) or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def exam_completion_hint(user_id: str, scope: str, today: str) -> dict[str, Any]:
    """健康指标只作提醒线索，不据此断言任务完成/情绪/疾病。

    触发条件（全部满足才给出线索）：
    - 当天（或临近）存在"考试"类任务且状态未完成；
    - 用户已授权且可读取心率/压力指标；
    - 观测到较前一日的"心率回落"或"压力降低"。
    返回 contains 建议询问的话术，调用方必须用户确认后才可完成任务。
    """
    result = {"eligible": False, "reason": None, "suggested_question": None, "signals": []}
    if scope != "psychological":
        # 主动询问由心理搭子发起（体验），生理搭子只做休息建议，不触发任务询问。
        return result
    if not can_access(user_id, "psychological"):
        result["reason"] = "health_access_denied"
        return result

    tasks = [t for t in store.list_tasks(user_id, "psychological")
             if t.get("status") == "pending" and "考" in str(t.get("title", ""))
             and str(t.get("due_date", "")) <= today]
    if not tasks:
        result["reason"] = "no_pending_exam_task"
        return result

    start = (date.fromisoformat(today) - timedelta(days=6)).isoformat()
    records = readable_observations(user_id, "psychological", start, today)
    signals: list[str] = []
    for key, label, lowering in (("heart_rate", "心率", True), ("stress", "压力", True)):
        by_day: dict[str, list[float]] = {}
        for r in records:
            if r["metric_key"] != key:
                continue
            n = _number(r.get("value"))
            if n is not None:
                by_day.setdefault(r["day"], []).append(n)
        days = sorted(by_day)
        if len(days) >= 2:
            recent = sum(by_day[days[-1]]) / len(by_day[days[-1]])
            earlier = sum(by_day[days[-2]]) / len(by_day[days[-2]])
            if lowering and recent < earlier:
                signals.append(label)
    if not signals:
        result["reason"] = "no_supporting_health_signal"
        return result
    result["eligible"] = True
    result["signals"] = signals
    result["suggested_question"] = "今天的高数考试是不是已经结束啦？"
    result["task_id"] = tasks[0]["id"]
    return result
