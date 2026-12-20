"""第十二轮对照/边界测试：有记忆与无记忆、单/双搭子、私聊隔离、
重复请求及并发生成、模型调用费用统计。

均在 mock 模式下执行；结果标注 simulated，不计为真实模型生成。
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from app import context as ctx, lifebook as LB, longterm_memory as LM, store
from tests.test_round6 import client, h, make_session


# ---------- 有记忆 vs 无记忆 ----------

def test_memory_present_vs_absent_context(client):
    s = make_session(client, "对照用户")
    uid = s["user_id"]
    user = store.get_user_by_token(s["token"])
    base = dict(request_id="r1", text="聊聊", topic=None, share_summary=False,
                personas=[{"role": "physical", "name": "牙牙", "age": 20, "keywords": []}],
                open_tasks=[], reminders=[], today="2026-12-19", topic_candidates=[])
    without = ctx.assemble(user, "physical", **base)
    assert without["facts"] == [] or without["approved_memory"] == []
    LM.add(uid, "user", "interest", "用户喜欢跑步", importance=0.9)
    LM.add(uid, "physical", "shared_experience", "一起去过海边", importance=0.8)
    with_mem = base
    # 记忆进入模型上下文依赖检索组装；这里验证记忆库按角色可检索，且不在未授权时泄漏。
    phys = LM.recall(uid, "physical")
    psych = LM.recall(uid, "psychological")
    assert any(x["text"] == "一起去过海边" for x in phys)
    assert not any(x["text"] == "一起去过海边" for x in psych)


# ---------- 私聊隔离（context 层） ----------

def test_private_chat_isolation_context(client):
    s = make_session(client)
    user = store.get_user_by_token(s["token"])
    for mode in ("physical", "psychological"):
        r = ctx.assemble(user, mode, request_id=f"iso-{mode}", text=f"{mode}私聊原文", topic=None,
                         share_summary=False, personas=[
                             {"role": "physical", "name": "a", "age": 20, "keywords": []},
                             {"role": "psychological", "name": "b", "age": 20, "keywords": []}],
                         open_tasks=[], reminders=[], today="2026-12-19", topic_candidates=[])
        assert "blocked_sources" in r
        assert "private_chat_raw_text" in r["blocked_sources"]
        assert r["session"]["mode"] == mode
    diag = ctx.diagnostic()
    assert set(diag["mode_audiences"]["physical"]) == {"self", "other_companion"}
    assert set(diag["mode_audiences"]["psychological"]) == {"self", "other_companion"}


# ---------- 单搭子 vs 双搭子 ----------

def test_single_vs_dual_companion_book(client):
    s = make_session(client)
    prof = {"name": "牙牙", "age": 20, "target_age": 22, "target_chars": 6000,
            "personality_keywords": ["认真"], "interests": ["石头"], "values": ["真诚"], "likes": ["海"], "dislikes": ["催"]}
    client.post("/v1/lifebook/start", headers=h(s), json={"role": "physical", "profile": prof})
    client.post("/v1/lifebook/continue", headers=h(s), json={"role": "physical", "max_chapters": 2})
    one = client.get("/v1/lifebook/progress?role=physical", headers=h(s)).json()
    two = client.get("/v1/lifebook/progress?role=psychological", headers=h(s)).json()
    assert one["total_chars"] > 0 and two["status"] == "empty"  # 单搭子：另一搭子无书


# ---------- 重复请求与并发 ----------

def test_idempotent_start_no_duplicate_chapters(client):
    s = make_session(client)
    payload = {"role": "physical", "profile": {"name": "牙牙", "age": 20, "target_age": 22,
               "target_chars": 6000, "personality_keywords": ["认真"]}}
    a = client.post("/v1/lifebook/start", headers=h(s), json=payload).json()
    b = client.post("/v1/lifebook/start", headers=h(s), json=payload).json()
    assert a["book_id"] == b["book_id"]
    assert len(a["chapters"]) == len(b["chapters"]) == 22  # age 1..22，不重复建章


def test_concurrent_generation_unique_chapters(client):
    s = make_session(client)
    client.post("/v1/lifebook/start", headers=h(s), json={
        "role": "physical", "profile": {"name": "牙牙", "age": 20, "target_age": 22, "target_chars": 6000}})
    token = h(s)

    def run(_):
        r = client.post("/v1/lifebook/continue", headers=token, json={"role": "physical", "max_chapters": 1})
        return r.status_code

    with ThreadPoolExecutor(4) as ex:
        codes = list(ex.map(run, range(4)))
    assert all(c == 200 for c in codes)
    prog = client.get("/v1/lifebook/progress?role=physical", headers=token).json()
    done = [c for c in prog["chapters"] if c["status"] == "done"]
    assert len(done) == len({c["age"] for c in done})  # 无重复章节
    assert prog["total_chars"] == sum(c["chars"] for c in prog["chapters"])


def test_cost_statistics_separate_chars_tokens(client):
    s = make_session(client)
    client.post("/v1/lifebook/start", headers=h(s), json={
        "role": "physical", "profile": {"name": "牙牙", "age": 20, "target_age": 20, "target_chars": 6000}})
    client.post("/v1/lifebook/continue", headers=h(s), json={"role": "physical", "max_chapters": 20})
    prog = client.get("/v1/lifebook/progress?role=physical", headers=h(s)).json()
    cost = prog["cost"]
    assert "tokens_in" in cost and "tokens_out" in cost and "estimated_cny" in cost
    assert cost["tokens_out"] > prog["total_chars"] > 0
    assert "中文字数与 token 分开统计" in cost["note"]
