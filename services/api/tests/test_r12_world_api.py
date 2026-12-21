"""第 12 轮第三组契约测试：/v1/island/v2 前端接口、共同验收用例、页面联调。

隔离测试账号 + 独立 tmp DB；合成数据只进测试，不写进新岛。
第一/二组 facade 未交付，显式注入局部测试替身（不写进其它组目录）。
所有跨天/模拟均为 simulated（注入时钟 + local 模式），不记为真实模型成功。
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import store as base_store
from app.island_world import config as cfg, facades, store as ws
from app.main import app

V2 = "/v1/island/v2"
SIM = "【模拟测试】"


# ---------------- 第一/二组局部测试替身（仅本组测试使用） ----------------

class StubLife:
    def __init__(self):
        self.remembered: dict[str, dict] = {}

    @staticmethod
    def bootstrap(payload):
        return {"ok": True, "data": {"profile": {"id": payload.get("resident_id"),
                                                "willingness": 0.9}, "revision": 1, "ready": True}}

    def recall(self, payload):
        return {"ok": True, "data": {"memories": []}}

    def remember(self, payload):
        key = payload["request_id"]
        created = key not in self.remembered
        self.remembered.setdefault(key, payload)
        return {"ok": True, "data": {"memory_id": f"mem-{len(self.remembered)}", "created": created}}

    @staticmethod
    def forget(payload):
        return {"ok": True, "data": {"affected": 0}}


class StubMinds:
    def __init__(self):
        self.calls = 0

    async def decide(self, payload):
        self.calls += 1
        return {"action": "speak", "target_ids": [],
                "text": f"我（{payload['resident_id']}）在{payload['place']}说一句。",
                "usage": {"input_tokens": 12, "output_tokens": 8}, "mode_used": "local"}

    @staticmethod
    def reflect(payload):
        return {"relationship": {"trust": 0.4, "closeness": 0.3, "caution": 0.1,
                                "nickname": "", "evidence_ids": [payload["event"]["event_id"]]},
                "memory": {"summary": "一次相遇", "importance": 0.4,
                           "source_ids": [payload["event"]["event_id"]]},
                "diary_excerpt": f"我今天在{payload['event']['place']}遇见了朋友。"}


STUB_LIFE = StubLife()
STUB_MINDS = StubMinds()


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "mori.sqlite3"))
    monkeypatch.setenv("MORI_NOW", "2026-12-20T23:59:00+08:00")
    base_store.init_db()
    facades.set_facades(life=STUB_LIFE, minds=STUB_MINDS, source="test_r12_world_api stub")
    with TestClient(app) as c:
        s = c.post("/v1/session", json={"display_name": "隔离测试账号", "timezone": "Asia/Shanghai"}).json()
        yield c, s, {"Authorization": f"Bearer {s['token']}"}
    facades.clear_facades()


def seed_event(c, s, event_id, day, at, region, place, actors, title, visibility,
               lines=None, positions=None, known_to=None, source="synthetic"):
    """合成事件直接落到隔离测试库；不进新岛 live 分支。"""
    world_id = cfg.world_id_of(s["user_id"])
    made, _ = ws.put_event({
        "event_id": event_id, "world_id": world_id, "branch_id": cfg.LIVE_BRANCH,
        "day": day, "at": at, "region": region, "place": place, "actors": actors,
        "title": title, "visibility": visibility, "lines": lines or [],
        "positions": positions or {}, "known_to": known_to or [],
        "public_bubble": None, "request_id": f"synthetic:{event_id}", "source": source,
        "mode_used": "local", "created_at": cfg.at_iso(),
    })
    assert made
    return event_id


def seed_common(c, s):
    """三组共用的合成验收用例：e01/e02/e03/e04 + 次日复测。"""
    d = "2026-12-20"
    e01 = seed_event(c, s, "e01", d, "2026-12-20T09:00:00+08:00", 0, "field", ["06", "01"],
                     "晴芽原野的问候", "public",
                     [{"actor": "06", "text": "早呀橘跳。"}, {"actor": "01", "text": "一起跑一圈？"}],
                     {"06": "field", "01": "field"}, ["17"])
    e02 = seed_event(c, s, "e02", d, "2026-12-20T09:00:00+08:00", 2, "pier", ["14", "15"],
                     "泡泡水湾的石子", "public",
                     [{"actor": "14", "text": "我捡到一颗白石子。"}, {"actor": "15", "text": "画下来吧。"}],
                     {"14": "pier", "15": "pier"}, ["17"])
    e03 = seed_event(c, s, "e03", d, "2026-12-20T09:00:00+08:00", 1, "greenhouse", ["05", "13"],
                     "不可见事件标题", "private", [{"actor": "05", "text": "只说给我们听的。"}],
                     {"05": "greenhouse", "13": "greenhouse"}, ["05", "13"])
    e04 = seed_event(c, s, "e04", d, "2026-12-20T10:00:00+08:00", 0, "field", ["06", "01"],
                     "同一对再次相遇", "public", [{"actor": "06", "text": "又见面啦。"}],
                     {"06": "field", "01": "field"}, ["17"])
    seed_event(c, s, "e05", "2026-12-21", "2026-12-21T09:00:00+08:00", 0, "field", ["06", "01"],
               "跨日再测一次", "public", [], {}, ["17"])
    world_id = cfg.world_id_of(s["user_id"])
    for eid, rid in (("e01", "06"), ("e01", "01"), ("e02", "14"), ("e02", "15"),
                     ("e04", "06"), ("e04", "01")):
        ws.put_diary(world_id, cfg.LIVE_BRANCH, eid, rid, "2026-12-20T09:00:00+08:00",
                     f"我（{rid}）在那一刻说了自己的感受。")
    ws.put_relationship(world_id, cfg.LIVE_BRANCH,
                        {"from_id": "06", "to_id": "01", "trust": 0.5, "closeness": 0.4,
                         "caution": 0.1, "nickname": "", "evidence_ids": ["e01", "e04"]},
                        "2026-12-20T09:00:00+08:00")
    return {"e01": e01, "e02": e02, "e03": e03, "e04": e04}


def grant_observer(s):
    ws.grant_view(cfg.world_id_of(s["user_id"]), s["user_id"], "observer", "test", cfg.at_iso())


# ---------------- 居民手册 ----------------

def test_residents_public_whitelist(world):
    c, s, h = world
    r = c.get(V2 + "/residents", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) == 16 and body["count"] == 16
    assert sum(len(x["nodes"]) for x in body["items"]) == 98
    assert body["user_resident_id"] == "17"
    assert body["private_material_imported"] is False  # 第一组 facade 未交付
    assert set(body["region_residents"]["晴芽原野"]) == {"01", "04", "09", "12"}
    assert len(body["places"]) == 9
    text = json.dumps(body, ensure_ascii=False)
    assert all("private_manuscript" not in x and "candidates" not in x for x in body["items"])
    assert all(set(n) == {"stage", "text"} for n in body["items"][0]["nodes"])
    one = c.get(V2 + "/residents/06", headers=h)
    assert one.status_code == 200 and one.json()["item"]["name"] == "牙牙"
    assert all(set(n) == {"stage", "text"} for n in one.json()["item"]["nodes"])
    assert c.get(V2 + "/residents/99", headers=h).status_code == 404


def test_initialize_reuses_selection_and_forbids_same_companion(world):
    c, s, h = world
    assert c.post(V2 + "/initialize", headers=h, json={"physical_id": "06", "psychological_id": "06"}).status_code == 400
    r = c.post(V2 + "/initialize", headers=h, json={"physical_id": "06", "psychological_id": "14"})
    assert r.status_code == 200 and r.json()["data"]["residents"] == 17
    # 两位专属搭子可换，人生不换：再次初始化不清空已落库事件。
    r2 = c.post(V2 + "/initialize", headers=h, json={"physical_id": "01", "psychological_id": "02"})
    assert r2.status_code == 200 and r2.json()["data"]["companions_changeable"] is True


# ---------------- 视图权限 ----------------

def test_view_cannot_escalate_and_cross_account_isolation(world):
    c, s, h = world
    seed_common(c, s)
    assert c.get(V2 + "/snapshot?view=observer", headers=h).status_code == 403
    other = c.post("/v1/session", json={"display_name": "另一个账号", "timezone": "Asia/Shanghai"}).json()
    h2 = {"Authorization": f"Bearer {other['token']}"}
    assert c.get(V2 + "/snapshot?view=observer", headers=h2).status_code == 403
    # 跨账号不回退到另一个人的缓存
    a = c.get(V2 + "/snapshot?day=2026-12-20", headers=h).json()
    b = c.get(V2 + "/snapshot?day=2026-12-20", headers=h2).json()
    assert len(a["events"]) == 3 and b["events"] == []
    assert a["branch_id"] == "live" and b["branch_id"] == "live"


# ---------------- 三组共用合成验收用例 ----------------

def test_common_case_e01_e04_same_source_and_e03_hidden(world, monkeypatch):
    c, s, h = world
    ids = seed_common(c, s)
    assert set(ids) == {"e01", "e02", "e03", "e04"}
    snap = c.get(V2 + "/snapshot?day=2026-12-20", headers=h).json()
    visible = {e["id"] for e in snap["events"]}
    assert visible == {"e01", "e02", "e04"}, "e03 对无权者不能暴露存在"
    assert "不可见事件标题" not in json.dumps(snap, ensure_ascii=False)
    # 同分钟（e01/e02）、同一对多次（e01/e04）、跨日（e05）不串篇
    a = [e for e in snap["events"] if e["at"] == "2026-12-20T09:00:00+08:00"]
    assert {e["id"] for e in a} == {"e01", "e02"}
    assert len([e for e in snap["events"] if e["actors"] == ["06", "01"]]) == 2
    # 次日的事件在真实分支到点前不能预览，到点后才出现在新一天。
    assert c.get(V2 + "/snapshot?day=2026-12-21", headers=h).json()["events"] == []
    assert c.get(V2 + "/events/e05", headers=h).status_code == 404
    monkeypatch.setenv("MORI_NOW", "2026-12-21T09:00:00+08:00")
    assert [e["id"] for e in c.get(V2 + "/snapshot?day=2026-12-21", headers=h).json()["events"]] == ["e05"]
    # 事件详情 diary_entries 与 diaries items 同源同格式
    det = c.get(V2 + "/events/e01", headers=h).json()["item"]
    assert {e["resident_id"] for e in det["diary_entries"]} == {"06", "01"}
    assert all(set(e) == {"event_id", "resident_id", "at", "excerpt"} for e in det["diary_entries"])
    d06 = c.get(V2 + "/diaries/06?day=2026-12-20&view=resident", headers=h).json()["items"]
    assert all(set(e) == {"event_id", "resident_id", "at", "excerpt"} for e in d06)
    assert {e["event_id"] for e in d06} == {"e01", "e04"}
    assert c.get(V2 + "/events/e03", headers=h).status_code == 404
    assert c.get(V2 + "/diaries/05?day=2026-12-20", headers=h).json()["items"] == []


def test_observer_readonly_and_evidence_consistency(world):
    c, s, h = world
    seed_common(c, s)
    grant_observer(s)
    before = ws.quota(cfg.world_id_of(s["user_id"]), "live", "2026-12-20")
    rels_before = ws.relationships(cfg.world_id_of(s["user_id"]), "live")
    calls_before = STUB_MINDS.calls
    r = c.get(V2 + "/snapshot?day=2026-12-20&view=observer", headers=h)
    assert r.status_code == 200
    assert {e["id"] for e in r.json()["events"]} == {"e01", "e02", "e03", "e04"}
    ev = c.get(V2 + "/relationships/evidence?event_id=e01&view=observer", headers=h).json()
    assert ev["event_id"] == "e01" and ev["items"][0]["evidence_ids"] == ["e01", "e04"]
    assert all(e["event_id"] == "e01" for e in ev["diary_entries"])
    cmp_ = c.get(V2 + "/diaries/06/compare?event_id=e01&view=observer", headers=h).json()
    assert len(cmp_["items"]) == 1 and len(cmp_["counterparts"]) == 1
    rep = c.get(V2 + "/events/e01/replay?view=observer", headers=h).json()
    assert rep["positions"] == {"06": "field", "01": "field"} and rep["readonly"] is True
    # 重复查看前后：事件数、记忆数、关系值、额度、模型调用数不变（旁观只读）
    c.get(V2 + "/snapshot?day=2026-12-20&view=observer", headers=h)
    c.get(V2 + "/encounters?day=2026-12-20&view=observer", headers=h)
    after = ws.quota(cfg.world_id_of(s["user_id"]), "live", "2026-12-20")
    assert before == after
    assert ws.relationships(cfg.world_id_of(s["user_id"]), "live") == rels_before
    assert STUB_MINDS.calls == calls_before
    assert len(ws.events(cfg.world_id_of(s["user_id"]), "live", "2026-12-20")) == 4


def test_page_entrypoints_requests_responses_and_empty_states(world):
    c, s, h = world
    seed_common(c, s)
    # 探索 → 居民手册 / 关系 / 时光
    assert c.get(V2 + "/residents", headers=h).status_code == 200
    assert c.get(V2 + "/relationships?day=2026-12-20", headers=h).status_code == 200
    assert c.get(V2 + "/simulations", headers=h).json()["preview"]["choices"][0]["max_events"] == 224
    # 小家 → 全岛足迹 → 相遇的地方
    enc = c.get(V2 + "/encounters?day=2026-12-20", headers=h).json()
    assert {x["event_id"] for x in enc["items"]} == {"e01", "e02", "e04"}
    assert c.get(V2 + "/encounters?day=2026-12-19", headers=h).json()["items"] == []
    # 日记 → 现有只读岛民日记本（按人按日）
    assert c.get(V2 + "/diaries/06?day=2026-12-20", headers=h).json()["readonly"] is True
    assert c.get(V2 + "/diaries/99?day=2026-12-20", headers=h).json()["items"] == []
    # 旧版足迹与地图快照接口保持兼容
    assert c.get("/v1/island?date=2026-12-20", headers=h).status_code == 200
    assert c.get("/v1/island-life/facts?day=2026-12-20", headers=h).status_code == 200


# ---------------- 模拟：上限、暂停恢复、清理 ----------------

def test_simulation_branches_pause_resume_cleanup_and_budget(world):
    c, s, h = world
    r = c.post(V2 + "/simulations", headers=h, json={"days": 7, "mode": "local", "token_limit": 0})
    assert r.status_code == 200
    sim = r.json()["data"]
    assert sim["status"] == "created" and sim["quota"]["max_events"] == 224
    # 未运行不可显示推演结果
    assert c.get(V2 + f"/simulations/{sim['id']}", headers=h).json()["event_count"] == 0
    assert c.post(V2 + f"/simulations/{sim['id']}/pause", headers=h).status_code == 200
    assert c.post(V2 + f"/simulations/{sim['id']}/run", headers=h, json={}).json()["error"]["code"] == "paused"
    assert c.post(V2 + f"/simulations/{sim['id']}/resume", headers=h).status_code == 200
    # 余额耗尽（token_limit=0）时不产生事件、不调模型
    run = c.post(V2 + f"/simulations/{sim['id']}/run", headers=h, json={"steps": 2}).json()
    assert run["ok"] is True and run["data"]["event_count"] == 0
    assert c.get(V2 + "/snapshot?day=2026-12-20", headers=h).json()["events"] == []
    assert c.delete(V2 + f"/simulations/{sim['id']}", headers=h).json()["data"]["live_branch_untouched"]
    assert c.get(V2 + f"/simulations/{sim['id']}", headers=h).status_code == 404
    # live 模式在上游未交付时关闭付费任务
    assert c.post(V2 + "/simulations", headers=h, json={"days": 30, "mode": "live"}).json()["error"]["code"] == "upstream_missing"
    assert c.post(V2 + "/simulations", headers=h, json={"days": 11}).status_code == 400


def test_status_old_island_isolation(world):
    c, s, h = world
    st = c.get(V2 + "/status", headers=h).json()
    assert st["schema_version"] == "1" and st["old_island_isolated"] is True
    assert st["facades"]["substitutes"] == ["app.island_life.facade", "app.island_minds.facade"]
    assert st["live_enabled"] is False
    assert st["sim_limits"] == {"7": 224, "30": 960, "365": 11680}
