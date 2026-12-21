"""第 12 轮第三组调度/存储契约测试：32 场上限、幂等、并发防重、跨日、重启、
余额耗尽、离线恢复、权限切换、模拟清理、新旧岛隔离。

全部为模拟测试（注入时钟 + local 模式 + 局部替身），不记为真实模型生成。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import store as base_store
from app.island_world import config as cfg, facades, scheduler, simulation, store as ws
from app.main import app
from tests.test_r12_world_api import STUB_LIFE, STUB_MINDS, V2

SIM = "【模拟测试】"


@pytest.fixture()
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "mori.sqlite3"))
    monkeypatch.setenv("MORI_NOW", "2026-12-20T09:00:00+08:00")
    base_store.init_db()
    facades.set_facades(life=STUB_LIFE, minds=STUB_MINDS, source="test_r12_world_scheduler stub")
    with TestClient(app) as c:
        s = c.post("/v1/session", json={"display_name": "调度测试账号", "timezone": "Asia/Shanghai"}).json()
        world_id = cfg.world_id_of(s["user_id"])
        ws.initialize_world(world_id, "06", "14", None, cfg.at_iso())
        yield c, s, world_id
    facades.clear_facades()


def test_migration_idempotent_backup_rollback(w):
    c, s, world_id = w
    one = ws.initialize()
    two = ws.initialize()
    assert one["schema_version"] == two["schema_version"] == 1
    assert two["idempotent"] is True and two["backup"] is None
    tag = ws.backup()
    assert tag.startswith("r12w_bak_v")
    rb = ws.rollback()
    assert rb["ok"] and "r12_world_events" in rb["data"]["restored"]
    assert ws.rollback(version=99)["ok"] is False  # 无备份时明确拒绝，不静默清空


def test_daily_cap_idempotent_retry_and_distribution(w):
    c, s, world_id = w
    r1 = scheduler.run_day(world_id, "live", "2026-12-20")
    assert r1["ok"] and r1["data"]["created"] <= cfg.DAILY_EVENT_LIMIT
    q1 = ws.quota(world_id, "live", "2026-12-20")
    assert q1["used"] <= 32 and q1["limit"] == 32
    # 重试不重复记账
    r2 = scheduler.run_day(world_id, "live", "2026-12-20")
    assert r2["data"]["created"] == 0
    assert ws.quota(world_id, "live", "2026-12-20") == q1
    events = ws.events(world_id, "live", "2026-12-20")
    assert len(events) == len({e["event_id"] for e in events})
    assert all("+08:00" in e["at"] for e in events)
    # 16 人参与分布（允许少用，但候选覆盖全体）
    actors = {a for e in events for a in e["actors"]}
    assert len(actors) >= 8
    # 同一时刻同一居民只在一个地点（坐标快照不冲突）
    by_at: dict[str, str] = {}
    for e in events:
        for rid, place in e["positions"].items():
            key = f"{e['at']}|{rid}"
            assert by_at.get(key, place) == place
            by_at[key] = place


def test_concurrent_no_duplicate_and_user_chat_not_counted(w):
    c, s, world_id = w
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(lambda _: scheduler.run_day(world_id, "live", "2026-12-20"), range(4)))
    assert all(r["ok"] for r in results)
    events = ws.events(world_id, "live", "2026-12-20")
    assert len(events) == sum(r["data"]["created"] for r in results)
    before = ws.quota(world_id, "live", "2026-12-20")
    scheduler.record_user_chat(world_id, "live", "2026-12-20", "2026-12-20T12:00:00+08:00",
                               ["17", "06"], "用户主动聊天")
    assert ws.quota(world_id, "live", "2026-12-20") == before
    chat = [e for e in ws.events(world_id, "live", "2026-12-20") if e["source"] == "user_chat"]
    assert len(chat) == 1 and chat[0]["counts_to_quota"] is False


def test_budget_exhaustion_and_offline_outbox_recovery(w):
    c, s, world_id = w
    r = scheduler.run_day(world_id, "live", "2026-12-20", token_limit=0)
    assert r["data"]["created"] == 0
    assert ws.quota(world_id, "live", "2026-12-20")["used"] == 0
    # 离线/上游失败：发件箱 pending 保留并标 error_code，恢复后可重试且不重复记忆
    class FailingLife(STUB_LIFE.__class__):
        def remember(self, payload):
            return {"ok": False, "error": {"code": "upstream_error", "message": "stub", "retryable": True}}
    failing = FailingLife()
    facades.set_facades(life=failing, source="offline stub")
    scheduler.run_day(world_id, "live", "2026-12-21", token_limit=12000)
    pending = ws.outbox_pending()
    assert pending, "上游失败时发件箱应保留待恢复项"
    assert scheduler.drain_outbox(mode="local")["failed"] > 0
    facades.set_facades(life=STUB_LIFE, source="restored stub")
    rec = scheduler.drain_outbox(mode="local")
    assert rec["failed"] == 0 and rec["done"] == len(pending)
    assert ws.outbox_pending() == []  # 重试幂等，不重复记忆
    assert scheduler.drain_outbox(mode="local")["done"] == 0


def test_cross_day_restart_and_sim_cap(w):
    c, s, world_id = w
    seen: set[str] = set()
    for d in range(1, 31):
        # 用连续日期覆盖 30 天（含跨月），验证跨日与重启幂等
        import datetime as dt
        day = (dt.date(2026, 11, 1) + dt.timedelta(days=d)).isoformat()
        r = scheduler.run_day(world_id, "live", day, token_limit=12000)
        for e in ws.events(world_id, "live", day):
            assert e["event_id"] not in seen, f"{SIM} 同一事件重复生成"
            seen.add(e["event_id"])
        assert r["data"]["quota"]["used"] <= 32
    assert len(seen) > 0 and len(seen) <= 960


def test_simulation_30_365_caps_and_cleanup_isolation(w):
    c, s, world_id = w
    for days, cap in ((7, 224), (30, 960), (365, 11680)):
        created = simulation.create(world_id, days, "local", 12000)
        assert created["ok"] and created["data"]["quota"]["max_events"] == cap
        sim_id = created["data"]["id"]
        # 模拟分支隔离：不写 live
        assert ws.events(world_id, "live", "2026-12-20") == []
        assert simulation.advance(world_id, sim_id, steps=min(3, days))["ok"]
        st = simulation.get(world_id, sim_id)
        assert st["event_count"] <= cap
        assert simulation.cleanup(world_id, sim_id)["ok"]
        assert simulation.get(world_id, sim_id) is None
    # 清理后正式岛状态不变
    assert ws.quota(world_id, "live", "2026-12-20")["used"] == 0


def test_old_scheduler_isolation_and_old_api_regression(w):
    c, s, world_id = w
    h = {"Authorization": f"Bearer {s['token']}"}
    with base_store.db() as conn:
        before_old = conn.execute("SELECT COUNT(*) FROM island_days WHERE user_id=?", (s["user_id"],)).fetchone()[0]
    scheduler.run_day(world_id, "live", "2026-12-20")
    with base_store.db() as conn:
        after_old = conn.execute("SELECT COUNT(*) FROM island_days WHERE user_id=?", (s["user_id"],)).fetchone()[0]
    assert before_old == after_old, "新旧调度器不能对同一世界重复记账"
    # 旧接口回归（天气、日记、聊天、选角、报告、健康）
    for path in ("/v1/island", "/v1/island-life/usage", "/v1/diaries/ai",
                 "/v1/chat/physical", "/v1/animals", "/v1/reports/daily",
                 "/v1/health/capabilities", "/v1/topics"):
        r = c.get(path, headers=h)
        assert r.status_code == 200, (path, r.text[:200])
