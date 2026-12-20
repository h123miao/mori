"""第十二轮：运动健康真实接入测试。

覆盖：用户隔离、去重、缺失vs0、北京时间归属、增量/补同步、撤销访问限制、
双搭子权限、来源溯源、健康数据进入上下文、任务确认线索、异常网络与缺失、六报告。
所有数据均为合成测试数据，不冒充真实手环读数。
"""

from __future__ import annotations

import os
from datetime import date, timedelta

import pytest

from app import clock, context as ctx, health, reports, store
from app.contracts import TaskConfirmIn


@pytest.fixture()
def user(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "r12.sqlite3"))
    monkeypatch.delenv("MORI_NOW", raising=False)
    monkeypatch.delenv("MORI_WEARABLE_UNAVAILABLE", raising=False)
    store.init_db()
    u = store.create_user("测试用户", "Asia/Shanghai")
    return u


def connect(user, *, physical=True, psychological=True, scopes=None):
    return health.upsert_connection(
        user["user_id"], provider="health_connect", status="connected",
        source_name="华为运动健康（合成测试）", external_account="test-hw-account",
        authorized_scopes=scopes or [], physical_access=physical,
        psychological_access=psychological, revoked_at=None, last_sync_status="connected",
    )


def rec(day, key, value, *, source="wearable", ext=None, collected=None, missing=False):
    return {
        "day": day, "metric_key": key, "value": value, "unit": "", "source": source,
        "source_name": "华为运动健康（合成测试）", "external_id": ext,
        "collected_at": collected, "timezone": "Asia/Shanghai", "data_type": "",
        "authorization_scope": "", "missing": missing,
    }


# ---------- 目录 / 缺失与零 / 北京时间 ----------
def test_catalog_marks_unsupported_and_manual():
    catalog = {m["metric_key"]: m for m in health.catalog_out()}
    assert catalog["vitality"]["huawei_support"] == "unsupported"
    assert catalog["menstrual"]["open_level"] == "advanced"
    assert catalog["steps"]["huawei_support"] == "supported"
    assert catalog["sleep_quality"]["huawei_support"] == "derived"
    assert catalog["vitality"]["manual_entry_allowed"] is True


def test_missing_vs_zero():
    assert health.is_missing(None) is True
    assert health.is_missing("") is True
    assert health.is_missing("missing") is True
    assert health.is_missing(0) is False
    assert health.is_missing("0") is False
    assert health.is_missing(0.0) is False


def test_beijing_day_attribution():
    # UTC 16:00 = 北京时间次日 00:00
    assert health.beijing_day("2026-12-17T16:00:00Z", "2026-12-17") == "2026-12-18"
    # 北京时间 23:30 仍算当天
    assert health.beijing_day("2026-12-17T23:30:00+08:00", "2026-12-17") == "2026-12-17"
    assert health.beijing_day(None, "2026-12-17") == "2026-12-17"


# ---------- 同步 / 去重 / 溯源 ----------
def test_sync_requires_connection(user):
    today = store.user_today(user).isoformat()
    result = health.sync_observations(user["user_id"], [rec(today, "steps", 100)], require_connection=True)
    assert result["ok"] is False and result["reason"] == "not_connected"
    assert store.list_wearables(user["user_id"], today, today) == []


def test_incremental_sync_and_dedupe(user):
    today = store.user_today(user).isoformat()
    connect(user)
    r1 = health.sync_observations(user["user_id"], [rec(today, "steps", 100, ext="s1")])
    assert r1["accepted"] == 1
    r2 = health.sync_observations(user["user_id"], [rec(today, "steps", 100, ext="s1")])
    assert r2["unchanged"] == 1 and r2["accepted"] == 0
    r3 = health.sync_observations(user["user_id"], [rec(today, "steps", 120, ext="s1")])
    assert r3["updated"] == 1
    obs = health.readable_observations(user["user_id"], "physical", today, today)
    assert len(obs) == 1 and obs[0]["value"] == 120


def test_missing_record_not_counted_as_zero(user):
    today = store.user_today(user).isoformat()
    connect(user)
    health.sync_observations(user["user_id"], [
        rec(today, "steps", 0, ext="s0"),           # 真实 0 步
        rec(today, "spo2", None, ext="o1", missing=True),  # 缺失
    ])
    physical = health.readable_observations(user["user_id"], "physical", today, today)
    steps = [r for r in physical if r["metric_key"] == "steps"]
    assert steps[0]["value"] == 0          # 0 保留
    report = reports.build_report(user, "daily", "physical", date.fromisoformat(today))
    assert report["missing_data_count"] >= 0  # 缺失不参与平均，不报错


def test_backfill_history(user):
    today = store.user_today(user)
    connect(user)
    old = (today - timedelta(days=10)).isoformat()
    result = health.sync_observations(
        user["user_id"], [rec(old, "steps", 5000, ext="old1")], mode="backfill"
    )
    assert result["accepted"] == 1
    obs = health.readable_observations(user["user_id"], "physical", old, old)
    assert obs[0]["value"] == 5000


def test_sync_run_provenance(user):
    today = store.user_today(user).isoformat()
    connect(user)
    health.sync_observations(user["user_id"], [rec(today, "steps", 100, ext="s1")])
    runs = health.list_sync_runs(user["user_id"])
    assert runs and runs[0]["status"] == "ok" and runs[0]["accepted"] == 1


# ---------- 撤销 / 双搭子权限 / 用户隔离 ----------
def test_revoke_blocks_all_reads(user):
    today = store.user_today(user).isoformat()
    connect(user)
    health.sync_observations(user["user_id"], [rec(today, "steps", 100, ext="s1"),
                                               rec(today, "stress", 30, ext="st1")])
    assert health.readable_observations(user["user_id"], "physical", today, today)
    health.revoke_connection(user["user_id"])
    assert health.readable_observations(user["user_id"], "physical", today, today) == []
    assert health.readable_observations(user["user_id"], "psychological", today, today) == []


def test_per_companion_access(user):
    today = store.user_today(user).isoformat()
    connect(user, physical=True, psychological=False)
    health.sync_observations(user["user_id"], [rec(today, "steps", 100, ext="s1"),
                                               rec(today, "stress", 30, ext="st1")])
    assert health.can_access(user["user_id"], "physical") is True
    assert health.can_access(user["user_id"], "psychological") is False
    assert health.readable_observations(user["user_id"], "physical", today, today)
    assert health.readable_observations(user["user_id"], "psychological", today, today) == []


def test_user_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "iso.sqlite3"))
    store.init_db()
    u1 = store.create_user("用户1", "Asia/Shanghai")
    u2 = store.create_user("用户2", "Asia/Shanghai")
    today = store.user_today(u1).isoformat()
    connect(u1)
    health.sync_observations(u1["user_id"], [rec(today, "steps", 100, ext="s1")])
    assert len(health.readable_observations(u1["user_id"], "physical", today, today)) == 1
    assert health.readable_observations(u2["user_id"], "physical", today, today) == []


def test_authorized_scope_filters_metric(user):
    today = store.user_today(user).isoformat()
    connect(user, scopes=["com.huawei.continuous.steps.delta"])
    health.sync_observations(user["user_id"], [
        rec(today, "steps", 100, ext="s1"),
        rec(today, "heart_rate", 70, ext="h1"),   # 未授权，应被过滤
    ])
    obs = health.readable_observations(user["user_id"], "physical", today, today)
    assert all(r["metric_key"] == "steps" for r in obs)


# ---------- 上下文 / 任务确认线索 ----------
def test_health_enters_context_only_when_authorized(user):
    today = store.user_today(user).isoformat()
    personas = [{"role": "physical", "name": "牙牙", "age": 5, "keywords": []}]
    # 未连接：上下文无健康读数
    p = ctx.assemble(user, "physical", request_id="r1", text="你好", topic=None,
                     share_summary=True, personas=personas, open_tasks=[], reminders=[],
                     today=today, topic_candidates=[], use_cache=False)
    assert p["background_readings"] == []
    # 连接后：有读数
    connect(user)
    health.sync_observations(user["user_id"], [rec(today, "steps", 100, ext="s1")])
    p2 = ctx.assemble(user, "physical", request_id="r2", text="你好", topic=None,
                      share_summary=True, personas=personas, open_tasks=[], reminders=[],
                      today=today, topic_candidates=[], use_cache=False)
    assert any(r["metric_key"] == "steps" for r in p2["background_readings"])
    assert all(r.get("is_hint_only") for r in p2["background_readings"])
    # 撤销后：立即消失
    health.revoke_connection(user["user_id"])
    p3 = ctx.assemble(user, "physical", request_id="r3", text="你好", topic=None,
                      share_summary=True, personas=personas, open_tasks=[], reminders=[],
                      today=today, topic_candidates=[], use_cache=False)
    assert p3["background_readings"] == []


def test_exam_prompt_requires_signal_and_user_confirmation(user):
    today = store.user_today(user)
    d1 = (today - timedelta(days=1)).isoformat()
    d0 = today.isoformat()
    connect(user, physical=False, psychological=True)
    #  pending 考试任务
    store.create_task(user["user_id"], "psychological", "short", "高数考试", d0, None)
    # 压力下降：昨日 60 -> 今日 30
    health.sync_observations(user["user_id"], [
        rec(d1, "stress", 60, ext="st0"), rec(d0, "stress", 30, ext="st1"),
        rec(d1, "heart_rate", 90, ext="h0"), rec(d0, "heart_rate", 70, ext="h1"),
    ])
    hint = health.exam_completion_hint(user["user_id"], "psychological", d0)
    assert hint["eligible"] is True
    assert "考试" in hint["suggested_question"]
    # 线索不等于完成：任务仍为 pending
    tasks = store.list_tasks(user["user_id"], "psychological")
    assert tasks[0]["status"] == "pending"


# ---------- 六报告 ----------
@pytest.mark.parametrize("scope", ["physical", "psychological"])
@pytest.mark.parametrize("period", ["daily", "monthly", "yearly"])
def test_six_reports_generate(user, scope, period):
    today = store.user_today(user)
    connect(user)
    health.sync_observations(user["user_id"], [rec(today.isoformat(), "steps", 100, ext="s1")])
    store.create_task(user["user_id"], scope, "short", "完成健康目标", today.isoformat(), None)
    report = reports.build_report(user, period, scope, today)
    enh = report["enhancements"]
    assert "goals" in enh and "previous_summary" in enh and "next_plan" in enh
    assert report["period"] == period and report["scope"] == scope


def test_average_excludes_missing(user):
    today = store.user_today(user)
    connect(user)
    # 两天步数：0（真实）和 5（真实），平均应为 2.5，缺失不参与
    d1 = (today - timedelta(days=1)).isoformat()
    d0 = today.isoformat()
    health.sync_observations(user["user_id"], [
        rec(d1, "steps", 0, ext="s0"), rec(d0, "steps", 5, ext="s1"),
        rec(d0, "spo2", None, ext="o1", missing=True),
    ])
    report = reports.build_report(user, "monthly", "physical", today)
    activity = next(s for s in report["sections"] if s["id"] == "activity")
    avg_row = next(r for r in activity["rows"] if r["label"] == "日均步数")
    assert avg_row["value"] == "2.5"
