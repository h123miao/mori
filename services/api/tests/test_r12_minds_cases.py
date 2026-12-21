"""第十二轮三组共用合成验收用例（第二组视角）。

同一天北京时间 09:00：晴芽原野 e01（牙牙 06、橘跳 01）、泡泡水湾 e02（石崽 14、呱吉 15）；
另设不可见 e03；10:00 同一对居民再次相遇 e04；第二天 09:00 再测一次。
用实际 JSON 核对 e01/e02/e03/e04 四个编号，不按时分、昵称或显示顺序匹配。
合成数据只进测试，不写进新岛。
"""
from __future__ import annotations

import asyncio
import json

import pytest

from app.island_minds import facade, relations

NAMES = {"01": "橘跳", "06": "牙牙", "14": "石崽", "15": "呱吉"}
DAY1 = "2026-12-18"
DAY2 = "2026-12-19"


@pytest.fixture(autouse=True)
def _clean():
    facade.reset_diagnostics()
    yield
    facade.reset_diagnostics()


def make_case():
    return {
        "e01": {
            "event_id": "e01", "at": f"{DAY1}T09:00:00+08:00", "region": "晴芽原野",
            "place": "晴芽原野", "actors": ["06", "01"], "title": "晴芽原野的第一次相遇",
            "visibility": "public",
            "lines": [
                {"actor": "06", "text": "一起看看这块有层纹的石头？"},
                {"actor": "01", "text": "谢谢，好啊，我把它记进旅行手册。"},
            ],
        },
        "e02": {
            "event_id": "e02", "at": f"{DAY1}T09:00:00+08:00", "region": "泡泡水湾",
            "place": "泡泡水湾", "actors": ["14", "15"], "title": "泡泡水湾的私下约定",
            "visibility": "private", "private_to": ["14", "15"],
            "lines": [
                {"actor": "14", "text": "这件事只跟你说，别告诉别人。"},
                {"actor": "15", "text": "好，我记着。"},
            ],
        },
        "e03": {
            "event_id": "e03", "at": f"{DAY1}T09:00:00+08:00", "region": "星眠山谷",
            "place": "星眠山谷", "actors": ["03", "07"], "title": "不可见的夜间事件",
            "visibility": "private", "private_to": ["03", "07"],
            "lines": [{"actor": "03", "text": "只对当事人可见的内容"}],
        },
        "e04": {
            "event_id": "e04", "at": f"{DAY1}T10:00:00+08:00", "region": "晴芽原野",
            "place": "晴芽原野", "actors": ["06", "01"], "title": "一小时后再次相遇",
            "visibility": "public",
            "lines": [
                {"actor": "01", "text": "刚才那块石头，我还是没看懂。"},
                {"actor": "06", "text": "那下次带你看别的。"},
            ],
        },
        "e05": {
            "event_id": "e05", "at": f"{DAY2}T09:00:00+08:00", "region": "晴芽原野",
            "place": "晴芽原野", "actors": ["06", "01"], "title": "第二天再遇",
            "visibility": "public",
            "lines": [{"actor": "06", "text": "今天又见面了。"}],
        },
    }


def common(rid, req, *, at=None, user="usr_case", world="world_case", branch="live"):
    return {"user_id": user, "world_id": world, "branch_id": branch,
            "resident_id": rid, "at": at or f"{DAY1}T09:00:00+08:00", "request_id": req}


def reflect(rid, req, ev, **kw):
    return facade.reflect({**common(rid, req, at=ev["at"]), "event": ev,
                           "candidate_names": NAMES, **kw})


# ---------- 编号与关联 ----------

def test_shared_case_ids_are_stable_json_ids():
    c = make_case()
    assert set(c) >= {"e01", "e02", "e03", "e04"}
    assert c["e01"]["actors"] == ["06", "01"] and c["e01"]["place"] == "晴芽原野"
    assert c["e02"]["actors"] == ["14", "15"] and c["e02"]["place"] == "泡泡水湾"
    assert c["e01"]["at"] == c["e02"]["at"]  # 同分钟，不能按时间配对
    assert c["e04"]["actors"] == c["e01"]["actors"]  # 同一对多次
    assert c["e05"]["at"].startswith(DAY2)  # 跨日
    # 事件用 event_id 关联，不按时分或显示顺序
    assert [ev["event_id"] for ev in c.values()] == list(c.keys())


def test_e01_points_to_same_encounter_in_relationship_and_diary():
    c = make_case()
    a = reflect("01", "e01-ref-01", c["e01"], relationship=relations.blank_relation("01", "06"))["data"]
    b = reflect("06", "e01-ref-06", c["e01"], relationship=relations.blank_relation("06", "01"))["data"]
    assert a["objective_facts"]["event_id"] == b["objective_facts"]["event_id"] == "e01"
    assert a["sources"]["evidence_ids"] == b["sources"]["evidence_ids"] == ["e01"]
    assert a["memory"]["source_ids"] == b["memory"]["source_ids"] == ["e01"]
    assert a["diary_excerpt"].startswith("我") and b["diary_excerpt"].startswith("我")
    assert a["objective_facts"]["place"] == b["objective_facts"]["place"] == "晴芽原野"
    assert a["objective_facts"]["at"] == b["objective_facts"]["at"]


def test_e02_resident_does_not_know_e01_private_content():
    """e02 的人不会知道 e01 的私有内容；未参与者无个人反思。"""
    c = make_case()
    ev01 = make_case()["e01"]
    ev02 = c["e02"]
    # e02 参与者拿到的是 e02 投影，不含 e01 的任何行
    r = reflect("14", "e02-ref-14", ev02)
    assert r["ok"]
    assert r["data"]["sources"]["line_actors"] == ["14", "15"]
    assert "层纹" not in r["data"]["diary_excerpt"]
    assert "旅行手册" not in r["data"]["diary_excerpt"]
    assert r["data"]["objective_facts"]["event_id"] == "e02"
    # 用 e01 的事件给 e02 的人做反思 -> 拒绝，且不暴露标题/数量/存在
    denied = reflect("14", "e02-denied", ev01)
    assert denied["ok"] is False and denied["error"]["code"] == "not_participant"
    assert ev01["title"] not in json.dumps(denied, ensure_ascii=False)


def test_e03_hidden_from_unauthorized():
    c = make_case()
    denied = reflect("01", "e03-denied", c["e03"])
    assert denied["ok"] is False
    body = json.dumps(denied, ensure_ascii=False)
    assert "不可见" not in body and "只对当事人" not in body and "星眠山谷" not in body


def test_e04_does_not_overwrite_e01():
    c = make_case()
    r1 = reflect("01", "e01-keep", c["e01"])["data"]
    r4 = reflect("01", "e04-new", c["e04"])["data"]
    assert r1["sources"]["evidence_ids"] == ["e01"]
    assert r4["sources"]["evidence_ids"] == ["e04"]
    assert r4["objective_facts"]["at"] != r1["objective_facts"]["at"]
    assert r4["objective_facts"]["place"] == r1["objective_facts"]["place"]  # 同一地点
    assert r4["memory"]["source_ids"] != r1["memory"]["source_ids"]


def test_cross_day_and_same_minute_no_mixing():
    c = make_case()
    r1 = reflect("01", "d1", c["e01"])["data"]
    r2 = reflect("01", "d2", c["e05"])["data"]
    assert r1["objective_facts"]["at"].startswith(DAY1)
    assert r2["objective_facts"]["at"].startswith(DAY2)
    assert r1["sources"]["evidence_ids"] == ["e01"] and r2["sources"]["evidence_ids"] == ["e05"]


def test_cross_account_and_simulation_branch_no_mixing():
    c = make_case()
    live = facade.reflect({**common("01", "branch-1", user="usr_a", branch="live"),
                           "event": c["e01"]})["data"]
    sim = facade.reflect({**common("01", "branch-1", user="usr_a", branch="sim-uuid"),
                          "event": c["e01"]})["data"]
    other = facade.reflect({**common("01", "branch-1", user="usr_b", branch="live"),
                            "event": c["e01"]})["data"]
    assert live["objective_facts"] == sim["objective_facts"] == other["objective_facts"]
    # 三者是独立调用，不回退到另一个人的缓存
    assert facade.diagnostics()["counters"]["reflect"] == 3


# ---------- 页面只读 ----------

def test_readonly_queries_do_not_change_counts_or_generate():
    c = make_case()
    a = reflect("01", "readonly-1", c["e01"])["data"]
    before = facade.diagnostics()["counters"].copy()
    # 模拟「阅读档案 / 回看对话 / 刷新关系页」：只读结构，不调 decide / reflect
    _ = relations.initial_matrix()
    _ = json.dumps(a["objective_facts"], ensure_ascii=False)
    _ = [x["actor"] for x in c["e01"]["lines"]]
    after = facade.diagnostics()["counters"]
    assert after == before
    assert after["decide"] == 0 and after["live"] == 0


def test_decide_not_called_by_reflect():
    c = make_case()
    reflect("01", "no-decide", c["e01"])
    assert facade.diagnostics()["counters"]["decide"] == 0


# ---------- 给第三组组装日记条目的示例 ----------

def test_third_group_diary_assembly_example():
    """两份 reflect 回执 + 双向关系变化 + 来源事件 + 日记条目示例。"""
    c = make_case()
    ev = c["e01"]
    a = reflect("01", "asm-01", ev, relationship=relations.blank_relation("01", "06"))["data"]
    b = reflect("06", "asm-06", ev, relationship=relations.blank_relation("06", "01"))["data"]
    entries = []
    for r in (a, b):
        entries.append({
            "event_id": r["objective_facts"]["event_id"],
            "resident_id": r["resident_id"],
            "at": r["objective_facts"]["at"],
            "excerpt": r["diary_excerpt"],
        })
    assert len(entries) == 2
    assert {e["resident_id"] for e in entries} == {"01", "06"}
    assert {e["event_id"] for e in entries} == {"e01"}
    assert all(e["excerpt"].startswith("我") for e in entries)
    # 不拼接整天摘要、不按第一条同时间文本配对、不伪造另一人的日记
    assert a["sources"]["heard_count"] == len(ev["lines"])
    assert b["sources"]["heard_count"] == len(ev["lines"])
    assert a["diary_excerpt"] != b["diary_excerpt"] or a["tone"] != b["tone"]
    receipt = {
        "reflect_receipts": [a, b],
        "relationship_changes": [a["relationship"], b["relationship"]],
        "source_event_id": "e01",
        "diary_entries_sample": entries,
    }
    assert receipt["relationship_changes"][0]["from_id"] == "01"
    assert receipt["relationship_changes"][1]["from_id"] == "06"


# ---------- 多日连续例子（分清测试替身与真实模型） ----------

def test_multi_day_continuous_example_with_local_substitute():
    """本地替身连续三天；mode_used 一律 local，不伪装真实模型。"""
    c = make_case()
    chain = []
    for i, (eid, day) in enumerate((("e01", DAY1), ("e04", DAY1), ("e05", DAY2))):
        ev = c[eid]
        p = {**common("01", f"chain-{i}", at=ev["at"]),
             "profile": {"name": "橘跳", "species": "狐狸", "age": 18},
             "memories": chain[-1]["memory"]["summary"] and [{
                 "id": f"m{i}", "summary": chain[-1]["memory"]["summary"],
                 "source_event_id": chain[-1]["objective_facts"]["event_id"]}] if chain else [],
             "relationship": relations.blank_relation("01", "06"),
             "candidates": [{"id": "06", "name": "牙牙"}],
             "place": ev["place"], "public_topics": [],
             "heard_lines": ev["lines"], "remaining_tokens": 1000, "mode": "local"}
        decision = asyncio.run(facade.decide(p))
        receipt = reflect("01", f"chain-reflect-{i}", ev)
        assert decision["ok"] and receipt["ok"]
        assert decision["data"]["mode_used"] == "local"
        chain.append(receipt["data"])
    assert [x["objective_facts"]["event_id"] for x in chain] == ["e01", "e04", "e05"]
    assert chain[0]["objective_facts"]["at"].startswith(DAY1)
    assert chain[2]["objective_facts"]["at"].startswith(DAY2)
    assert facade.diagnostics()["counters"]["live"] == 0
