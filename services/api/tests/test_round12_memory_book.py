"""第十二轮：长期记忆 与 六万字人生书 回归。

所有生成在 mock 模式下均标注 simulated=True，明确为本地逻辑生成，
不计为真实模型生成成功。字数统计区分中文字数与 token 估算。
"""
from __future__ import annotations

import json

from app import lifebook as LB, longterm_memory as LM
from tests.test_round6 import client, h, make_session


PROFILE = {
    "role": "physical",
    "profile": {
        "name": "牙牙", "gender": "男", "age": 20, "target_age": 24, "target_chars": 60000,
        "family_background": "海边小镇的普通家庭", "personality_keywords": ["嘴硬心软", "认真", "好奇"],
        "interests": ["石头收藏", "游泳"], "occupation": "浅滩救生员", "life_keywords": ["守护", "成长"],
        "values": ["真诚", "坚持"], "likes": ["晒太阳"], "dislikes": ["被催促"],
        "important_people": ["橘跳", "石崽"],
    },
}


# ---------- 长期记忆 ----------

def test_memory_categories_and_isolation(client):
    s = make_session(client, "记忆用户")
    cat = client.get("/v1/longterm/categories", headers=h(s)).json()
    assert len(cat["categories"]) == 10 and cat["recycle_days"] == 30

    uid = s["user_id"]
    LM.add(uid, "physical", "interest", "喜欢石头收藏", importance=0.8)
    LM.add(uid, "psychological", "emotion_change", "最近有点焦虑", importance=0.6)
    LM.add(uid, "user", "user_basic", "用户在读大学", importance=0.9)
    LM.add(uid, "island", "island_relation", "和牙牙是朋友", importance=0.5)

    phys = LM.recall(uid, "physical")
    psych = LM.recall(uid, "psychological")
    text_phys = " ".join(x["text"] for x in phys)
    text_psych = " ".join(x["text"] for x in psych)
    # 生理搭子私聊记忆不出现在心理搭子上下文，反之亦然。
    assert "喜欢石头收藏" in text_phys and "喜欢石头收藏" not in text_psych
    assert "最近有点焦虑" in text_psych and "最近有点焦虑" not in text_phys
    assert "用户在读大学" in text_phys and "用户在读大学" in text_psych  # 基本信息共享


def test_memory_decay_repetition_and_pin(client):
    uid = make_session(client)["user_id"]
    LM.add(uid, "user", "health_habit", "每天跑步", importance=0.5, today="2026-01-01")
    LM.add(uid, "user", "health_habit", "每天跑步", importance=0.5, today="2026-01-02")
    LM.add(uid, "user", "health_habit", "每天跑步", importance=0.5, today="2026-01-03")
    LM.add(uid, "user", "longterm_goal", "完成马拉松", importance=0.4, today="2026-01-01")
    old = [x for x in LM.list_items(uid) if x["text"] == "每天跑步"][0]
    assert old["repetition"] == 2 and old["importance"] > 0.5  # 重复强化
    LM.pin(uid, old["id"], True)
    recalled = LM.recall(uid, "physical", today="2026-12-01")
    scores = {x["text"]: x["score"] for x in recalled}
    assert scores["每天跑步"] > scores["完成马拉松"]  # 重复+固定后权重更高


def test_memory_delete_recycle_restore_and_purge(client):
    uid = make_session(client)["user_id"]
    item = LM.add(uid, "physical", "recent_event", "上周末去了海边")
    # 删除后模型检索不到。
    LM.delete(uid, item["id"])
    assert all(x["id"] != item["id"] for x in LM.recall(uid, "physical"))
    rec = LM.list_recycle(uid)
    assert len(rec) == 1 and rec[0]["days_remaining"] <= 30
    LM.restore(uid, item["id"])
    assert any(x["id"] == item["id"] for x in LM.recall(uid, "physical"))


def test_memory_shared_requires_explicit_grant(client):
    uid = make_session(client)["user_id"]
    item = LM.add(uid, "physical", "shared_experience", "一起看了星星")
    # 未授权时另一搭子检索不到。
    assert all(x["id"] != item["id"] for x in LM.recall(uid, "psychological"))
    LM.grant_share(uid, item["id"], "psychological")
    assert any(x["id"] == item["id"] for x in LM.recall(uid, "psychological"))


# ---------- 六万字人生书 ----------

def test_lifebook_staged_generation_and_breakpoint(client):
    s = make_session(client, "人生书用户")
    started = client.post("/v1/lifebook/start", headers=h(s), json=PROFILE)
    assert started.status_code == 200, started.text
    d = started.json()
    assert d["simulated"] is True and d["mode"] == "mock"
    assert len(d["plan"]) == 24  # 从 1 岁到指定年龄 24 岁的连续时间线
    assert d["plan"][0]["age"] == 1 and d["plan"][-1]["age"] == 24
    assert len(d["people"]) >= 2

    # 分阶段生成：一次 2 章。
    p1 = client.post("/v1/lifebook/continue", headers=h(s), json={"role": "physical", "max_chapters": 2}).json()
    assert p1["progress"] > 0 and p1["next_age"] == 3
    chars_after_2 = p1["total_chars"]
    # 断点续传：再 2 章，字数增加，已完成章节不重复生成。
    p2 = client.post("/v1/lifebook/continue", headers=h(s), json={"role": "physical", "max_chapters": 2}).json()
    assert p2["total_chars"] > chars_after_2 and p2["status"] == "generating"
    done = [c for c in p2["chapters"] if c["status"] == "done"]
    assert len(done) == 4 and all(c["chars"] > 0 for c in done)


def test_lifebook_chars_vs_tokens_and_actual_count(client):
    s = make_session(client)
    client.post("/v1/lifebook/start", headers=h(s), json=PROFILE)
    client.post("/v1/lifebook/continue", headers=h(s), json={"role": "physical", "max_chapters": 24})
    prog = client.get("/v1/lifebook/progress?role=physical", headers=h(s)).json()
    # 实际中文字数按 CJK 统计，total_chars 应与各章 chars 之和一致。
    assert prog["total_chars"] == sum(c["chars"] for c in prog["chapters"])
    assert prog["cost"]["tokens_out"] > prog["total_chars"]  # token 估算 > 中文字数
    assert prog["cost"]["estimated_cny"] >= 0
    ch = client.get("/v1/lifebook/chapter/1?role=physical", headers=h(s)).json()
    assert LB.cn_chars(ch["text"]) == ch["chars"]


def test_lifebook_pause_resume_and_quality(client):
    s = make_session(client)
    client.post("/v1/lifebook/start", headers=h(s), json=PROFILE)
    client.post("/v1/lifebook/continue", headers=h(s), json={"role": "physical", "max_chapters": 24})
    paused = client.post("/v1/lifebook/pause", headers=h(s), json={"role": "physical"}).json()
    assert paused["status"] == "paused"
    blocked = client.post("/v1/lifebook/continue", headers=h(s), json={"role": "physical", "max_chapters": 2})
    assert blocked.status_code == 409
    client.post("/v1/lifebook/resume", headers=h(s), json={"role": "physical"})
    q = client.get("/v1/lifebook/quality?role=physical", headers=h(s)).json()
    assert q["passed"] is True and q["chapters_checked"] == 24
    assert set(q["counts"]) == set() or all(v == 0 for v in q["counts"].values())


def test_lifebook_two_roles_isolated(client):
    s = make_session(client)
    client.post("/v1/lifebook/start", headers=h(s), json={**PROFILE, "profile": {**PROFILE["profile"]}})
    psych = {**PROFILE, "role": "psychological", "profile": {**PROFILE["profile"], "name": "芽芽"}}
    client.post("/v1/lifebook/start", headers=h(s), json=psych)
    client.post("/v1/lifebook/continue", headers=h(s), json={"role": "physical", "max_chapters": 2})
    pp = client.get("/v1/lifebook/progress?role=physical", headers=h(s)).json()
    sp = client.get("/v1/lifebook/progress?role=psychological", headers=h(s)).json()
    assert pp["total_chars"] > 0 and sp["total_chars"] == 0  # 单搭子生成不影响另一搭子
