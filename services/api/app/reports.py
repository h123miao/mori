"""日报 / 月报 / 年报计算。

数值聚合完全由代码完成；模型只可选地写摘要，不参与统计。
演示记录（source=demo）单独展示，绝不和真实穿戴指标混算。
设备没有提供的情绪、压力、元气值一律保持 null，不补造。
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

from . import clock, health, meals, store

METRIC_LABELS = {
    "sleep_minutes": "睡眠时长",
    "sleep_quality_label": "睡眠质量",
    "steps": "步数", "distance": "距离", "calories": "活动热量",
    "activity_minutes": "活动时长",
    "heart_rate": "心率",
    "resting_hr_bpm": "静息心率",
    "spo2_percent": "血氧饱和度",
    "stress_index": "压力指数",
    "vitality_score": "元气值",
    "emotion_tag": "情绪标签",
}

MOOD_METRICS = ("emotion_tag", "stress_index", "vitality_score")


def period_bounds(period: str, anchor: date) -> tuple[date, date, date, date]:
    """返回 (start, end, previous_start, previous_end)。"""
    if period == "daily":
        start = end = anchor
        previous = anchor - timedelta(days=1)
        return start, end, previous, previous
    if period == "monthly":
        start = anchor.replace(day=1)
        if start.month == 12:
            end = start.replace(year=start.year + 1, month=1, day=1) - timedelta(days=1)
            prev_end = start - timedelta(days=1)
            prev_start = prev_end.replace(day=1)
        else:
            end = start.replace(month=start.month + 1, day=1) - timedelta(days=1)
            prev_end = start - timedelta(days=1)
            prev_start = prev_end.replace(day=1)
        return start, end, prev_start, prev_end
    start = date(anchor.year, 1, 1)
    end = date(anchor.year, 12, 31)
    return start, end, date(anchor.year - 1, 1, 1), date(anchor.year - 1, 12, 31)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        return None


def _display(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _row(
    label: str,
    value: Any,
    unit: str | None = None,
    source: str | None = None,
    observed_at: str | None = None,
    data_kind: str | None = None,
) -> dict[str, Any]:
    return {
        "label": label,
        "value": _display(value),
        "unit": unit,
        "source": source,
        "observed_at": observed_at,
        "data_kind": data_kind or source,
    }


def _section(section_id: str, title: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"id": section_id, "title": title, "rows": rows}


def _group(records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    legacy = {v:k for k,v in health.LEGACY_ALIAS.items()}
    for rec in records:
        key = rec["metric_key"]
        grouped.setdefault(legacy.get(key,key), []).append(rec)
    return grouped


def _avg(records: list[dict[str, Any]]) -> float | None:
    values = [n for r in records if (n := _number(r.get("value"))) is not None]
    return sum(values) / len(values) if values else None


def _sum(records: list[dict[str, Any]]) -> float | None:
    values = [n for r in records if (n := _number(r.get("value"))) is not None]
    return sum(values) if values else None


def _last(records: list[dict[str, Any]]) -> Any:
    if not records:
        return None
    return sorted(records, key=lambda r: r["day"])[-1].get("value")


def _coverage(records: list[dict[str, Any]], start: date, end: date) -> tuple[int, int, str | None]:
    total = (end - start).days + 1
    days = sorted({r["day"] for r in records})
    sources = sorted({r["source_name"] for r in records if r.get("source_name")})
    return len(days), total, "、".join(sources) if sources else None


def _physical_rows(grouped: dict[str, list[dict[str, Any]]], keys: list[str]) -> list[dict[str, Any]]:
    rows = []
    for key in keys:
        recs = grouped.get(key, [])
        if not recs:
            rows.append(_row(METRIC_LABELS.get(key, key), None))
            continue
        numeric = key not in ("sleep_quality_label", "emotion_tag")
        value = _avg(recs) if numeric else _last(recs)
        unit = recs[0].get("unit")
        observed = max(r["day"] for r in recs)
        rows.append(_row(METRIC_LABELS.get(key, key), value, unit, "wearable", observed))
    return rows


def _demo_rows(demo: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """仿真数据单独成行，带明确标记，不参与真实聚合。"""
    rows = []
    for rec in demo:
        rows.append(_row(
            f"【演示】{METRIC_LABELS.get(rec['metric_key'], rec['metric_key'])}",
            rec.get("value"), rec.get("unit"), "demo", rec["day"], "demo",
        ))
    return rows


def _diary_row(diary: dict[str, Any], limit: int = 120) -> dict[str, Any]:
    return _row(
        diary["title"], diary["body"][:limit], None, "self_report", diary["day"],
        "example" if diary.get("is_example") else "self_report",
    )


def _coverage_payload(real: list[dict[str, Any]], start: date, end: date) -> dict[str, Any]:
    covered, total, sources = _coverage(real, start, end)
    return {
        "covered_days": covered,
        "total_days": total,
        "sources": sources,
        "generated_at": clock.now_iso(),
    }


def _analysis_rows(
    real: list[dict[str, Any]], demo: list[dict[str, Any]], start: date, end: date, scope: str
) -> list[dict[str, Any]]:
    covered, total, sources = _coverage(real, start, end)
    source_tag = "wearable" if scope == "physical" else "self_report"
    return [
        _row("覆盖天数", f"{covered}/{total}", None, source_tag, end.isoformat(), "coverage"),
        _row("数据来源", sources or "暂无记录", None, source_tag, end.isoformat(), "coverage"),
        _row(
            "演示数据", "存在演示记录，未计入统计" if demo else "无", None,
            "demo" if demo else source_tag, end.isoformat(), "demo" if demo else "coverage",
        ),
    ]


def _diaries_in_period(user_id: str, start: date, end: date, kind: str) -> list[dict[str, Any]]:
    return [
        d for d in store.list_diaries(user_id, kind=kind)
        if d["origin"] == "user" and d["status"] == "confirmed" and start.isoformat() <= d["day"] <= end.isoformat()
    ]


def _journal_rows(journals: list[dict[str, Any]], limit: int = 160) -> list[dict[str, Any]]:
    """把账户内已保存的手账正文转成报告行。

    来源统一标注 self_report，data_kind=journal（区别于三类日记 diary 与示例数据）；
    mode_used 仅作可解释标注，Mock 生成但本人确认保存的手账仍是本人的自述记录。
    """
    rows: list[dict[str, Any]] = []
    if not journals:
        return [_row("已保存手账", None, None, "self_report", None, "journal")]
    for entry in journals:
        day = entry["day"]
        rows.append(_row(
            f"手账 · {day}（{entry['role']}）",
            entry.get("summary") or None, None, "self_report", day, "journal",
        ))
        if entry.get("feelings"):
            rows.append(_row(
                f"感受 · {day}", entry["feelings"][:limit], None, "self_report", day, "journal",
            ))
        todos = entry.get("todos") or []
        if todos:
            rows.append(_row(
                f"待办 · {day}",
                "、".join(f"{t.get('title', '')}{'✓' if t.get('done') else ''}" for t in todos),
                None, "self_report", day, "journal",
            ))
    return rows


def build_report(user: dict[str, Any], period: str, scope: str, anchor: date) -> dict[str, Any]:
    user_id = user["user_id"]
    start, end, prev_start, prev_end = period_bounds(period, anchor)
    start_s, end_s = start.isoformat(), end.isoformat()

    records = store.list_wearables(user_id, start_s, end_s)
    demo = [r for r in records if r["source"] == "demo"]
    # 第 12 轮：真实读数必须经绑定连接 + 该搭子访问权限 + 指标授权范围判断。
    # 未连接/已撤销时 real 为空，报告不会出现任何设备读数，也不会误算平均值。
    readable = health.readable_observations(user_id, scope, start_s, end_s)
    # 缺失记录（data_kind=missing）单独列出，不进入任何数值聚合；0 是真实读数保留。
    # 保留原始 metric_key（sleep_minutes 等历史键名是既有契约，基线测试依赖）。
    real = [r for r in readable if r.get("data_kind") != "missing" and not health.is_missing(r.get("value"))]
    missing_rows = [
        _row(METRIC_LABELS.get(r["metric_key"], r["metric_key"]),
             None, r.get("unit"), "wearable", r["day"], "missing")
        for r in readable if r.get("data_kind") == "missing" or health.is_missing(r.get("value"))
    ]
    grouped = _group(real)
    diaries = _diaries_in_period(user_id, start, end, "psychological")
    journals = store.journals_in_window(user_id, start_s, end_s) if scope == "psychological" else []

    sections: list[dict[str, Any]] = []
    if scope == "physical" and period == "daily":
        sections.append(_section("metrics", "身体指标", _physical_rows(grouped, list(METRIC_LABELS))))
        sections.append(_section("analysis", "分析", _analysis_rows(real, demo, start, end, scope)))
    elif scope == "physical" and period == "monthly":
        sections.append(_section(
            "sleep", "睡眠",
            [
                _row("平均睡眠时长", _avg(grouped.get("sleep_minutes", [])), "分钟", "wearable"),
                _row("最近睡眠质量", _last(grouped.get("sleep_quality_label", [])), None, "wearable"),
            ] + _analysis_rows(real, demo, start, end, scope),
        ))
        sections.append(_section(
            "heart_oxygen", "心率与血氧",
            [
                _row("平均心率", _avg(grouped.get("heart_rate", [])), "bpm", "wearable"),
                _row("平均静息心率", _avg(grouped.get("resting_hr_bpm", [])), "bpm", "wearable"),
                _row("平均血氧饱和度", _avg(grouped.get("spo2_percent", [])), "%", "wearable"),
            ],
        ))
        sections.append(_section(
            "activity", "运动",
            [
                _row("日均步数", _avg(grouped.get("steps", [])), "步", "wearable"),
                _row("日均活动时长", _avg(grouped.get("activity_minutes", [])), "分钟", "wearable"),
                _row("累计步数", _sum(grouped.get("steps", [])), "步", "wearable"),
            ],
        ))
        sections.append(_section("analysis", "分析", _analysis_rows(real, demo, start, end, scope)))
    elif scope == "physical" and period == "yearly":
        sections.append(_section("metrics", "年度指标", _physical_rows(grouped, list(METRIC_LABELS))))
        trends = []
        for month in range(1, 13):
            month_records = [r for r in real if r["day"][5:7] == f"{month:02d}"]
            sleep = _avg([r for r in month_records if health.canonical_key(r["metric_key"]) == "sleep"])
            trends.append(_row(f"{month}月", sleep, "分钟" if sleep is not None else None, "wearable" if month_records else None))
        trends.extend(_analysis_rows(real, demo, start, end, scope))
        sections.append(_section("trends", "趋势", trends))
    elif scope == "psychological" and period == "daily":
        mood_rows = _physical_rows(grouped, list(MOOD_METRICS))
        sections.append(_section("wearable_mood", "穿戴情绪与状态", mood_rows))
        day_rows = [
            _row("事情", "、".join(d["title"] for d in diaries) or None, None, "self_report"),
            _row(
                "人物",
                "、".join(d["title"] for d in diaries if d.get("archive_tag") == "people") or None,
                None, "self_report",
            ),
            _row(
                "本人表达的情绪变化",
                "；".join(d["body"][:80] for d in diaries) or None,
                None, "self_report",
            ),
        ]
        for diary in diaries:
            day_rows.append(_diary_row(diary))
            if diary.get("archive_tag"):
                day_rows.append(_row(
                    _archive_label(diary["archive_tag"]), diary["title"], None, "self_report",
                    diary["day"], "example" if diary.get("is_example") else "self_report",
                ))
        sections.append(_section("day_log", "当天记录", day_rows))
        if journals:
            sections.append(_section("journal_notes", "我的手账（已保存正文）", _journal_rows(journals)))
    elif scope == "psychological" and period == "monthly":
        sections.append(_section("wearable_mood", "穿戴情绪与状态", _physical_rows(grouped, list(MOOD_METRICS))))
        tag_counts = Counter(r["value"] for r in grouped.get("emotion_tag", []) if r.get("value") is not None)
        mood_text = "、".join(f"{k}×{v}" for k, v in tag_counts.most_common()) or None
        summary_rows = [
            _row("情绪标签分布", mood_text, None, "wearable" if mood_text else None),
            _row("确认日记数", f"{len(diaries)} 篇", None, "self_report"),
        ]
        for tag in ("milestone", "people", "book", "hobby"):
            tagged = [d for d in diaries if d.get("archive_tag") == tag]
            summary_rows.append(_row(_archive_label(tag), "、".join(d["title"] for d in tagged) or None, None, "self_report"))
        sections.append(_section("diary_summary", "日记汇总", summary_rows))
        if journals:
            sections.append(_section("journal_notes", "本月手账（已保存正文）", _journal_rows(journals)))
    else:  # psychological yearly
        sections.append(_section("wearable_mood", "穿戴情绪与状态", _physical_rows(grouped, list(MOOD_METRICS))))
        for tag in ("milestone", "people", "book", "hobby"):
            tagged = [d for d in diaries if d.get("archive_tag") == tag]
            rows = [_diary_row(d, 160) for d in tagged]
            if not rows:
                rows.append(_row("暂无记录", None, None, "self_report"))
            section_id = {"milestone": "milestones", "people": "people", "book": "books", "hobby": "hobbies"}[tag]
            label = {"people": "朋友", "book": "书", "hobby": "爱好", "milestone": "人生大事"}[tag]
            sections.append(_section(section_id, label, rows))
        if journals:
            sections.append(_section("journal_notes", "年度手账（已保存正文）", _journal_rows(journals)))

    if scope == "physical":
        entries = meals.rows(user_id,start_s,end_s)
        if entries:
            values = meals.totals(entries)
            sections.append(_section("nutrition","饮食与饮水（已确认，含估算）",[
                _row(label,values[k],unit,"self_report") for k,label,unit in (
                    ("water","饮水","ml"),("kcal","已记录热量","kcal"),("protein","蛋白质","g"),
                    ("carbs","碳水","g"),("fat","脂肪","g"),("missing","未填营养","份"))
            ]))
    example_rows = [_diary_row(d) for d in diaries if d.get("is_example")]
    tasks = store.tasks_in_window(user_id, start_s, end_s, scope)
    previous_tasks = store.tasks_in_window(user_id, prev_start.isoformat(), prev_end.isoformat(), scope)
    # 上一周期总结：日报总结昨日任务，月报总结上月计划，年报总结年度目标。
    if period == "daily":
        summary_label = "昨日任务回顾"
    elif period == "monthly":
        summary_label = "上月计划回顾"
    else:
        summary_label = "年度目标回顾"
    summary = _summary_rows(previous_tasks, summary_label)
    # 第 12 轮增强放在顶层字段，不改动 sections 列表（保持既有契约与既有客户端稳定）。
    # 下一阶段规划基于当前未完成任务，不编造健康结论。
    planning = _planning_rows(tasks)
    enhancements = {
        "goals": _section("goals", "目标完成情况", _goal_rows(tasks)),
        "previous_summary": _section("previous_summary", summary_label, summary),
        "next_plan": _section("next_plan", "下一阶段规划", planning),
        "missing_data": _section("missing_data", "暂无记录的指标（未参与平均值）", missing_rows),
    }
    return {
        "period": period,
        "scope": scope,
        "start_date": start_s,
        "end_date": end_s,
        "sections": sections,
        "tasks": tasks,
        "previous_tasks": previous_tasks,
        "has_demo_data": bool(demo),
        "generated_at": clock.now_iso(),
        "coverage": _coverage_payload(real, start, end),
        "demo_rows": _demo_rows(demo),
        "example_rows": example_rows,
        "has_example_data": bool(example_rows),
        "has_journal_data": bool(journals),
        "missing_data_count": len(missing_rows),
        "enhancements": enhancements,
    }


def _goal_rows(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    if not tasks:
        return [_row("本周期任务", None, None, "self_report")]
    for t in tasks:
        status = {"pending": "进行中", "completed": "已完成", "skipped": "已跳过"}.get(t.get("status"), t.get("status"))
        rows.append(_row(t.get("title", "任务"), status, None, "self_report", t.get("due_date"), "task"))
    done = sum(1 for t in tasks if t.get("status") == "completed")
    rows.append(_row("完成率", f"{done}/{len(tasks)}", None, "self_report", None, "coverage"))
    return rows


def _summary_rows(previous_tasks: list[dict[str, Any]], label: str) -> list[dict[str, Any]]:
    if not previous_tasks:
        return [_row(label, "上一周期暂无任务记录", None, "self_report", None, "coverage")]
    rows = []
    for t in previous_tasks:
        status = {"completed": "已完成", "skipped": "已跳过", "pending": "未完成"}.get(t.get("status"), t.get("status"))
        rows.append(_row(t.get("title", "任务"), status, None, "self_report", t.get("due_date"), "task"))
    return rows


def _planning_rows(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pending = [t for t in tasks if t.get("status") == "pending"]
    if not pending:
        return [_row("待规划", "当前没有未完成的任务", None, "self_report", None, "coverage")]
    return [_row("延续任务", t.get("title", "任务"), None, "self_report", t.get("due_date"), "task")
            for t in pending]


def _archive_label(tag: str) -> str:
    return {"milestone": "人生大事", "people": "人物", "book": "书", "hobby": "爱好"}.get(tag, tag)
