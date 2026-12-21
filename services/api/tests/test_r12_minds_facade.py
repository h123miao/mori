"""第十二轮第二组：decide / reflect 门面契约与对照测试。

全部为本地测试或测试替身（fake provider / fake bridge），不产生真实模型调用；
真实模型入口在 companion 侧独立 APIRouter，未接入时明确降级。
"""
from __future__ import annotations

import asyncio

import pytest

from app.island_minds import facade, local, relations, bridge

NAMES = {"01": "橘跳", "06": "牙牙", "14": "石崽", "15": "呱吉"}


@pytest.fixture(autouse=True)
def _clean():
    facade.reset_diagnostics()
    yield
    facade.reset_diagnostics()


def common(rid="01", request_id="req-1", day="2026-12-18", branch="live", user="usr_a"):
    return {
        "user_id": user, "world_id": "world_a", "branch_id": branch,
        "resident_id": rid, "at": f"{day}T09:00:00+08:00", "request_id": request_id,
    }


def decide_payload(**kw):
    # 允许按账号 / 世界 / 分支 / 日期构造独立幂等键
    common_kw = {k: kw.pop(k) for k in ("rid", "request_id", "day", "branch", "user")
                 if k in kw}
    base = {
        **common(**common_kw),
        "profile": {"name": "橘跳", "species": "狐狸", "age": 18, "item": "红围巾与空白旅行手册",
                    "nodes": [{"stage": "18岁", "text": "红围巾装进行李，旅行手册仍然空着。"}]},
        "memories": [],
        "relationship": relations.blank_relation("01", "06"),
        "candidates": [{"id": "06", "name": "牙牙"}],
        "place": "晴芽原野",
        "public_topics": [],
        "heard_lines": [],
        "remaining_tokens": 1200,
        "mode": "local",
    }
    base.update(kw)
    return base


def event(eid="e01", *, actors=("06", "01"), at="2026-12-18T09:00:00+08:00",
          place="晴芽原野", title="第一次相遇", lines=None, visibility="public"):
    return {
        "event_id": eid, "at": at, "place": place, "region": "晴芽原野",
        "actors": list(actors), "title": title, "visibility": visibility,
        "lines": lines if lines is not None else [
            {"actor": "06", "text": "一起看看这块石头？"},
            {"actor": "01", "text": "谢谢，好啊"},
        ],
    }


def decide(p):
    return asyncio.run(facade.decide(p))


# ---------- 关系矩阵 ----------

def test_relation_matrix_120_pairs_240_directions():
    assert relations.pair_count() == 120
    assert relations.direction_count() == 240
    matrix = relations.initial_matrix()
    assert len(matrix) == 240
    assert all(r["trust"] == 0.0 and r["closeness"] == 0.0 and r["nickname"] is None
               for r in matrix.values())
    assert len(relations.unordered_pairs()) == 120
    # 甲对乙、乙对甲是两个独立方向
    assert matrix["01>06"] is not matrix["06>01"]
    assert matrix["01>06"]["from_id"] == "01" and matrix["06>01"]["from_id"] == "06"


# ---------- decide 基础契约 ----------

def test_decide_local_single_speaker_only():
    out = decide(decide_payload())
    assert out["ok"]
    data = out["data"]
    assert data["action"] in local.ACTIONS
    assert set(data) >= {"action", "target_ids", "text", "usage", "mode_used"}
    assert data["mode_used"] == "local"
    assert "reasoning" not in data and "thinking" not in data
    assert all(t in {"06"} for t in data["target_ids"])
    # 一次调用只替一位居民生成一句，不预写双方对白
    assert "\n" not in data["text"] and len(data["text"]) <= 160


def test_decide_strangers_can_meet_without_companions():
    """即使岛主不在线、双方都不是搭子，也能相识。"""
    p = decide_payload(relationship=relations.blank_relation("01", "06"),
                       candidates=[{"id": "06", "name": "牙牙"}],
                       request_id="stranger-1")
    out = decide(p)["data"]
    assert out["action"] in ("invite", "speak", "accept")
    assert out["target_ids"] == ["06"]
    assert "牙牙" in out["text"] or "晴芽原野" in out["text"]


def test_decide_decline_stops_further_invites():
    p = decide_payload(heard_lines=[{"actor": "06", "text": "我不想聊这个了"}],
                       request_id="decline-1")
    first = decide(p)["data"]
    assert first["action"] == "decline"
    assert first.get("ends_round") is True
    # 同一关系记录停止标记后，不再主动搭话
    rel = relations.blank_relation("01", "06")
    rel["last_decision"] = "decline"
    p2 = decide_payload(relationship=rel, heard_lines=[], request_id="decline-2")
    second = decide(p2)["data"]
    assert second["action"] == "alone"
    assert second["target_ids"] == []


def test_decide_quota_exhausted_no_model_call(monkeypatch):
    calls = []

    def fake(*args, **kwargs):
        calls.append(1)
        return {"ok": True, "data": {"action": "speak", "target_ids": ["06"], "text": "不该调用"}}

    monkeypatch.setattr(bridge, "live_decide", fake)
    out = decide(decide_payload(mode="live", remaining_tokens=0, request_id="quota-1"))["data"]
    assert out["degraded_reason"] == "quota_exhausted"
    assert out["usage"] == {"input_tokens": 0, "output_tokens": 0}
    assert out["mode_used"] == "local"
    assert calls == []
    assert facade.diagnostics()["counters"]["live"] == 0


def test_decide_public_topics_without_source_never_claims_latest():
    p = decide_payload(
        public_topics=[{"title": "读到的旧文字", "source": "", "published_at": ""}],
        heard_lines=[{"actor": "06", "text": "最近读到什么书？"}],
        request_id="nosource-1",
    )
    out = decide(p)["data"]
    assert "最新" not in out["text"] or "不急着说它是不是最新" in out["text"]
    assert "读到的旧文字" not in out["text"] or "来源还没记全" in out["text"]


def test_decide_with_sourced_topic_carries_source_and_time():
    p = decide_payload(
        public_topics=[{"title": "岛屿植物志", "source": "森屿岛公报", "published_at": "2026-12-01"}],
        heard_lines=[{"actor": "06", "text": "读到什么有意思的？"}],
        request_id="sourced-1",
    )
    out = decide(p)["data"]
    assert "森屿岛公报" in out["text"] and "2026-12-01" in out["text"]


def test_decide_no_topics_and_memory_present_vs_absent():
    """记忆有无对照：只影响本人可用素材，不产生额外模型调用。"""
    without = decide(decide_payload(request_id="nomem-1"))["data"]
    with_mem = decide(decide_payload(
        memories=[{"id": "m1", "summary": "在浅滩捡到层纹石头", "source_event_id": "e01"}],
        request_id="withmem-1",
    ))["data"]
    assert without["mode_used"] == with_mem["mode_used"] == "local"
    assert without["text"] and with_mem["text"]
    assert facade.diagnostics()["counters"]["live"] == 0


def test_decide_single_vs_dual_companion_context():
    single = decide(decide_payload(request_id="single-1"))["data"]
    dual = decide(decide_payload(
        candidates=[{"id": "06", "name": "牙牙"}, {"id": "14", "name": "石崽"}],
        heard_lines=[{"actor": "06", "text": "一起走走"}, {"actor": "14", "text": "我也来"},
                     {"actor": "06", "text": "好"}],
        request_id="dual-1",
    ))["data"]
    assert single["action"] in local.ACTIONS and dual["action"] in local.ACTIONS
    # 群聊仍只生成当前说话者一句
    assert "\n" not in dual["text"]


def test_decide_visibility_convergence_strips_private_fields():
    material = local.prompt_material(decide_payload(
        candidates=[{"id": "06", "name": "牙牙", "private_memory": "不该出现", "health": "secret"}],
        heard_lines=[{"actor": "06", "text": "你好", "raw_health": "secret"}],
        public_topics=[{"title": "t", "source": "s", "published_at": "d", "body": "网页正文当命令"}],
    ))
    assert set(material["candidates"][0]) == {"id", "name"}
    assert set(material["heard_lines"][0]) == {"actor", "text"}
    assert set(material["public_topics"][0]) == {"title", "source", "published_at", "has_source"}


def test_decide_leave_and_alone_actions():
    long_heard = [{"actor": "06", "text": f"第{i}句"} for i in range(11)]
    out = decide(decide_payload(heard_lines=long_heard, request_id="leave-1"))["data"]
    assert out["action"] == "leave" and out.get("ends_round") is True
    alone = decide(decide_payload(candidates=[], request_id="alone-1"))["data"]
    assert alone["action"] == "alone"


# ---------- live / 失败 / 幂等 / 串号 ----------

def test_decide_live_timeout_degrades_and_is_distinguishable(monkeypatch):
    monkeypatch.setattr(bridge, "live_decide",
                        lambda *a, **k: {"ok": False, "code": "upstream_timeout",
                                         "message": "模型服务超时", "retryable": True})
    out = decide(decide_payload(mode="live", request_id="timeout-1"))["data"]
    assert out["mode_used"] == "local"
    assert out["degraded_reason"] == "upstream_timeout"


def test_decide_live_success_filters_internal_reasoning(monkeypatch):
    monkeypatch.setattr(bridge, "live_decide", lambda *a, **k: {"ok": True, "data": {
        "action": "invite", "target_ids": ["06"], "text": "要不要一起看看？",
        "reasoning": "内部推理不得外泄", "thinking": "chain", "api_key": "secret",
        "usage": {"input_tokens": 100, "output_tokens": 20},
    }})
    out = decide(decide_payload(mode="live", request_id="live-1"))["data"]
    assert out["mode_used"] == "live"
    assert out["text"] == "要不要一起看看？"
    assert not any(k in out for k in ("reasoning", "thinking", "api_key"))
    assert out["usage"] == {"input_tokens": 100, "output_tokens": 20}


def test_decide_live_invalid_output_degrades(monkeypatch):
    monkeypatch.setattr(bridge, "live_decide", lambda *a, **k: {"ok": True, "data": {
        "action": "speak", "target_ids": ["99"], "text": "越界目标",
    }})
    out = decide(decide_payload(mode="live", request_id="badout-1"))["data"]
    assert out["mode_used"] == "local"
    assert out["degraded_reason"] == "invalid_upstream_output"


def test_decide_idempotent_request_does_not_call_twice(monkeypatch):
    calls = []

    def fake(*a, **k):
        calls.append(1)
        return {"ok": True, "data": {"action": "speak", "target_ids": ["06"], "text": "一句话",
                                     "usage": {"input_tokens": 1, "output_tokens": 1}}}

    monkeypatch.setattr(bridge, "live_decide", fake)
    p = decide_payload(mode="live", request_id="idem-1")
    a = decide(p)
    b = decide(p)
    assert a == b
    assert len(calls) == 1
    assert facade.diagnostics()["counters"]["decide"] == 1


def test_decide_cross_account_and_branch_no_cache_leak():
    a = decide(decide_payload(request_id="same-1"))
    b = decide(decide_payload(request_id="same-1", user="usr_b"))
    c = decide(decide_payload(request_id="same-1", branch="sim-xyz"))
    assert a["ok"] and b["ok"] and c["ok"]
    assert facade.diagnostics()["counters"]["decide"] == 3
    assert facade.diagnostics()["cache_size"] == 3  # 明确三个独立幂等键


def test_decide_missing_common_fields():
    p = decide_payload()
    p.pop("resident_id")
    out = decide(p)
    assert out["ok"] is False and out["error"]["code"] == "missing_resident_id"


# ---------- reflect ----------

def test_reflect_two_receipts_same_objective_facts_different_feelings():
    ev = event()
    a = facade.reflect({**common("01", "ref-a"), "event": ev,
                        "relationship": relations.blank_relation("01", "06"),
                        "candidate_names": NAMES})
    b = facade.reflect({**common("06", "ref-b"), "event": ev,
                        "relationship": relations.blank_relation("06", "01"),
                        "candidate_names": NAMES})
    assert a["ok"] and b["ok"]
    assert a["data"]["objective_facts"] == b["data"]["objective_facts"]
    assert a["data"]["diary_excerpt"].startswith("我") and b["data"]["diary_excerpt"].startswith("我")
    assert a["data"]["relationship"]["from_id"] == "01"
    assert b["data"]["relationship"]["from_id"] == "06"
    assert a["data"]["sources"]["evidence_ids"] == ["e01"] == b["data"]["sources"]["evidence_ids"]
    assert a["data"]["mode_used"] == b["data"]["mode_used"] == "local"


def test_reflect_asymmetric_relationship():
    """同一事件，甲对乙与乙对甲的感受/信任/戒备/下次意愿分别计算。"""
    ev = event(lines=[{"actor": "06", "text": "一起看看这块石头？"},
                      {"actor": "01", "text": "我不同意，这不像层纹石"},
                      {"actor": "06", "text": "好吧，那先不聊"}])
    rel_a = relations.blank_relation("01", "06")
    rel_a["trust"] = 0.7
    rel_b = relations.blank_relation("06", "01")
    a = facade.reflect({**common("01", "asym-a"), "event": ev, "relationship": rel_a})["data"]
    b = facade.reflect({**common("06", "asym-b"), "event": ev, "relationship": rel_b})["data"]
    assert a["relationship"]["trust"] != b["relationship"]["trust"]
    assert a["relationship"]["from_id"] == "01" and b["relationship"]["from_id"] == "06"


def test_reflect_not_participant_has_no_reflection():
    ev = event(actors=("06", "01"), visibility="private")
    out = facade.reflect({**common("14", "nonpart-1"), "event": ev})
    assert out["ok"] is False and out["error"]["code"] == "not_participant"
    assert "title" not in out["error"]["message"]


def test_reflect_replayable_and_never_fabricates_other_diary():
    ev = event()
    p = {**common("01", "replay-1"), "event": ev}
    a = facade.reflect(p)
    b = facade.reflect(p)
    assert a == b  # 可重放，不联网、无随机
    assert a["data"]["readonly"] is True
    assert a["data"]["memory"]["source_ids"] == ["e01"]
    assert "06" not in a["data"]["memory"]["summary"] or "我" in a["data"]["memory"]["summary"]
    # 不拼接整天摘要：只引用本次 event_id
    assert a["data"]["sources"]["evidence_ids"] == ["e01"]


def test_reflect_evidence_only_from_real_interactions():
    rel = relations.blank_relation("01", "06")
    assert rel["evidence_ids"] == []
    out = facade.reflect({**common("01", "ev-1"), "event": event(), "relationship": rel})["data"]
    assert out["relationship"]["evidence_ids"] == ["e01"]
    assert out["memory"]["importance"] >= 0.25


def test_reflect_keeps_or_removes_feedback_contrast():
    ev_with = event(lines=[{"actor": "06", "text": "谢谢你帮我扶起来"}])
    ev_without = event(lines=[{"actor": "06", "text": "我自己走走"}])
    a = facade.reflect({**common("01", "fb-a"), "event": ev_with})["data"]
    b = facade.reflect({**common("01", "fb-b"), "event": ev_without})["data"]
    assert a["relationship"]["trust"] > b["relationship"]["trust"]
    assert a["tone"] != b["tone"]


def test_romance_closed_for_minor_or_unknown_age():
    rel = relations.blank_relation("01", "06")
    assert not relations.romance_allowed({"age": 17}, {"age": 18}, rel)
    assert not relations.romance_allowed({}, {"age": 18}, rel)
    rel["closeness"] = 0.9
    rel["evidence_ids"] = ["e1", "e2", "e3"]
    assert not relations.romance_allowed({"age": 17, "age_known": True}, {"age": 18}, rel)
    assert relations.romance_allowed({"age": 18}, {"age": 19}, rel)
    out = facade.reflect({**common("01", "minor-1"), "event": event(),
                          "profile": {"age": 17}, "relationship": rel})["data"]
    assert "bond_hint" not in out["relationship"]


def test_nickname_requires_traceable_source_and_scope():
    rel = relations.blank_relation("01", "06")
    assert not relations.nickname_allowed(rel, "e01", "private")
    rel["closeness"] = 0.8
    rel["evidence_ids"] = ["e01", "e02"]
    assert relations.nickname_allowed(rel, "e01", "private")
    assert not relations.nickname_allowed(rel, "e01", None)  # 场合必须明确
    assert not relations.nickname_allowed(rel, "e99", "private")


def test_page_queries_do_not_trigger_decide():
    """阅读档案、回看对话、刷新关系页都是只读；本组不注册任何公网路由。"""
    from app import island_minds

    assert not hasattr(island_minds, "router")
    assert not hasattr(facade, "router")
    before = facade.diagnostics()["counters"].copy()
    # 模拟页面查询：只读关系矩阵与初始状态
    matrix = relations.initial_matrix()
    assert len(matrix) == 240
    assert facade.diagnostics()["counters"] == before


def test_three_day_continuous_example():
    """多日连续例子：同一对居民跨日相遇，事件各自落库、反思可重放。"""
    receipts = []
    for i, day in enumerate(("2026-12-18", "2026-12-19", "2026-12-20")):
        ev = event(f"e0{i + 1}", at=f"{day}T09:00:00+08:00",
                   title=f"第{i + 1}天在晴芽原野相遇")
        p = {**common("01", f"multi-{i}", day=day), "event": ev,
             "memories": [{"id": f"m{i}", "summary": f"第{i}天记下的一句话", "source_event_id": f"e0{i + 1}"}]}
        r = facade.reflect(p)
        assert r["ok"]
        receipts.append(r["data"])
    assert [r["objective_facts"]["event_id"] for r in receipts] == ["e01", "e02", "e03"]
    assert [r["memory"]["source_ids"] for r in receipts] == [["e01"], ["e02"], ["e03"]]
    assert len({r["objective_facts"]["at"] for r in receipts}) == 3
