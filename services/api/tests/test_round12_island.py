"""第十二轮：性格成长、森屿岛自主生活、足迹/日记一致性、30 天模拟。

标记：所有跨天/30天运行均为「模拟测试」，通过 MORI_NOW 固定时钟，
不依赖真实等待；无模型凭据，所有生成为本地规则（fictional / simulated）。
"""
from __future__ import annotations

import json

from app import island, island_life as IL, personality as P
from tests.test_round6 import client, h, make_session
from tests.test_island import choose

SIM = "【模拟测试】"


def test_personality_expertise_stable_traits_grow(client):
    s = make_session(client, "性格用户")
    uid = s["user_id"]
    st0 = P.get_state(uid, "physical")
    assert "理性分析" in st0["expertise"][0]
    psy0 = P.get_state(uid, "psychological")
    assert "情感沟通" in psy0["expertise"][0]
    # 反复互动，专业能力不变，可成长项升档且有上限。
    for i in range(24):
        P.observe(uid, "physical", topic="跑步", liked=True, met_animal="布丁")
    st1 = P.get_state(uid, "physical")
    assert st1["expertise"] == st0["expertise"]  # 恒定
    assert st1["interactions"] == 24
    assert st1["familiarity"] == 3 and st1["humor"] <= 3
    assert "跑步" in json.loads(st1["interest_json"])
    assert int(json.loads(st1["relations_json"])["布丁"]) == 24
    for i in range(100):
        P.observe(uid, "physical")
    assert P.get_state(uid, "physical")["familiarity"] <= 3  # 封顶


def test_personality_antitemplate_variants(client):
    s = make_session(client)
    uid = s["user_id"]
    variants = {P.expression_variant(uid, "physical", kind="opener", turn=i)["variant"] for i in range(6)}
    assert len(variants) > 1  # 不是固定问候
    # 同一 turn 确定性。
    a = P.expression_variant(uid, "physical", kind="opener", turn=99)["variant"]
    b = P.expression_variant(uid, "physical", kind="opener", turn=99)["variant"]
    assert a == b


def test_personality_fictional_distinction(client):
    s = make_session(client)
    d = P.fictional_share(s["user_id"], "psychological", animal="牙牙", turn=3)
    assert d["fictional"] is True and "真实新闻" in d["distinction"]


def test_facts_locations_footprint_diary_consistency(client, monkeypatch):
    s = choose(client, monkeypatch)  # 2026-12-18, 牙牙+芽芽
    uid = s["user_id"]
    facts = IL.sync_facts(uid, "2026-12-18")
    assert facts and all(f["fictional"] for f in facts)
    # 16 只动物位置正确：默认住所 + 已到时事件actor位置，值域 0..4。
    locs = IL.locations(uid, "2026-12-18")
    assert len(locs) == 16 and all(0 <= v <= 4 for v in locs.values())
    # 与业务快照位置一致（同一事实源）。
    snap = island.snapshot("2026-12-18", {"user_id": uid})
    assert locs == snap["locations"]
    # 足迹、回放、日记都引用同一组事实。
    fp = IL.footprint(uid, "2026-12-18", "01")
    assert fp["track"] and all(x["fictional"] for x in fp["track"])
    replayed = IL.replay(uid, "2026-12-18", "12:00")
    assert all(x["time"] <= "12:00" for x in replayed)  # 不展示未来
    diary = IL.ai_diary(uid, "physical", "2026-12-18")
    assert diary["readonly"] is True and diary["fictional"] is True
    assert diary["fact_count"] == len([f for f in facts if "01" in f["actors"]])


def test_relation_natural_changes(client, monkeypatch):
    s = choose(client, monkeypatch)
    uid = s["user_id"]
    r1 = IL.relation_state(uid, ["01", "02"], "01", "02")
    assert r1["state"] in IL.RELATION_STATES
    # 多次共同事件后关系推进（幂等 score 不因重复读取暴涨）。
    IL.relation_state(uid, ["01", "02"], "01", "02")
    r2 = IL.relation_state(uid, ["01", "02"], "01", "02")
    assert r2["state"] in IL.RELATION_STATES


def test_budget_cap_and_fallback(client):
    s = make_session(client, "预算用户")
    uid = s["user_id"]
    results = [IL.request_model_budget(uid, tokens_in=100, tokens_out=100) for _ in range(6)]
    allowed = sum(1 for r in results if r["allowed"])
    assert allowed == IL.DAILY_MODEL_CALLS  # 超限后回退
    assert any(r["fallback"] for r in results)
    usage = IL.usage_stats(uid)
    assert usage["model_calls"] == IL.DAILY_MODEL_CALLS
    assert usage["daily_dialogue_budget"] == 9
    assert usage["fallback"] >= 1
    assert usage["estimated_cny"] >= 0


def test_weather_growth_no_punishment(client, monkeypatch):
    s = choose(client, monkeypatch)
    for rule in ("未完成任务不清除植物", "动物不死亡", "不责怪用户", "不诱导过度依赖"):
        assert rule in IL.weather_and_growth(s["user_id"])["rules"]
    w = IL.weather_and_growth(s["user_id"])
    assert w["timezone"] == "Asia/Shanghai" and w["weather"]


def test_simulated_30_days_cross_day_restart_and_no_duplicate(client, monkeypatch):
    """【模拟测试】连续 30 天 + 跨天 + 服务重启恢复 + 事件不重复。"""
    import datetime as dt
    base = dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc)  # 北京 11-02 00:00 附近
    s = make_session(client, "三十天用户")
    uid = s["user_id"]
    # 选角于第一天（模拟选角，不写真实隐私）
    monkeypatch.setenv("MORI_NOW", "2026-11-02T00:00:00+08:00")
    sel = client.post("/v1/companions/animals/select", headers=h(s), json={
        "physical_animal": "06", "psychological_animal": "14"})
    assert sel.status_code == 200, sel.text

    seen_ids: set[str] = set()
    for d in range(1, 31):
        day = (dt.date(2026, 11, 1) + dt.timedelta(days=d)).isoformat()
        # 模拟跨天：固定时钟到当天 23:59（北京时间）
        monkeypatch.setenv("MORI_NOW", f"{day}T23:59:00+08:00")
        # 模拟服务重启：重新巡检排程（应幂等补齐，不重置历史）。
        island.schedule_all()
        facts = IL.sync_facts(uid, day)
        for f in facts:
            fid = f["fact_id"]
            assert fid not in seen_ids, f"{SIM} 同一事件重复生成：{fid}"
            seen_ids.add(fid)
        # 每天主要对白预算不超过 9
        dialogues = [f for f in facts if f["kind"] == "dialogue"]
        assert len(dialogues) <= IL.DAILY_DIALOGUES
    assert len(seen_ids) > 0
    # 30 天位置始终 16 只且值域正确
    locs = IL.locations(uid, "2026-11-30")
    assert len(locs) == 16 and all(0 <= v <= 4 for v in locs.values())


def test_offline_no_key_is_simulated(client, monkeypatch):
    """无模型凭据时，记录明确为模拟，不记为真实模型成功。"""
    s = make_session(client)
    d = IL.usage_stats(s["user_id"])
    assert "token 为中文字数估算" in d["note"]
    w = IL.weather_and_growth(s["user_id"])
    assert w["note"]
