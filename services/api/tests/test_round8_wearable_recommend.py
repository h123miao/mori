"""第 08 轮「02 穿戴、计划和六种报告及兴趣推荐」回归。

相对基线 2f8a5fdf 的三项缺口：
  1. 穿戴来源溯源（采集时间/时区/授权范围/数据类型）+ 运动指标 + 心理指标「暂无记录」
     占位 + 健康数据供角色引用前的授权范围检查；
  2. 手账待办「加入计划」的幂等状态查询端点（按钮重启后显示「已加入」）与固定时钟任务闭环；
  3. 兴趣推荐理由、外部兴趣请求开关、同一外部来源去重、公开兴趣关键词作为检索输入。

每个测试使用独立 SQLite 文件；固定时钟 MORI_NOW（上海 2026-12-13 10:00）。
每个测试首行带 round/version/build 证据头，供测试日志汇总抓取。
"""

from __future__ import annotations

# round=round8/wearable-recommend version=1.5.0 build=2f8a5fd

import json

from app import companion_client, store
from tests.test_round6 import client, h, make_session
from tests.test_round7_tasks_reports import _make_psych_journal


def _capture_turn(monkeypatch):
    """记录发给模型服务的请求体，用来核验健康数据授权范围。"""
    calls: list[dict] = []

    def spy(payload: dict):
        calls.append(json.loads(json.dumps(payload, ensure_ascii=False)))
        return companion_client.mock_turn(payload)

    monkeypatch.setattr(companion_client, "turn", spy)
    return calls

ANCHOR_NOW = "2026-12-13T02:00:00Z"  # 上海 12-13 10:00
DAY = "2026-12-13"
NEXT_DAY = "2026-12-14"


# ---------- 验收 1：穿戴溯源 + 指标清单 + 授权范围 ----------

def test_wearable_provenance_metrics_inventory_and_privacy_scope(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", ANCHOR_NOW)
    owner = h(make_session(client, "穿戴溯源甲"))
    other = h(make_session(client, "穿戴溯源乙"))

    records = [
        {"day": DAY, "metric_key": "steps", "value": 8123, "unit": "步",
         "source": "wearable", "source_name": "测试手环 A", "external_id": "hc-steps-1213",
         "collected_at": "2026-12-13T09:55:00+08:00", "timezone": "Asia/Shanghai",
         "authorization_scope": "companion_reference", "data_type": "steps_count"},
        {"day": DAY, "metric_key": "blood_oxygen", "value": 97, "unit": "%",
         "source": "wearable", "source_name": "测试手环 A", "external_id": "hc-o2-1213",
         "collected_at": "2026-12-13T09:56:00+08:00", "timezone": "Asia/Shanghai",
         "authorization_scope": "private", "data_type": "oxygen_saturation"},
        {"day": DAY, "metric_key": "mood", "value": 88, "unit": "",
         "source": "demo", "source_name": "演示穿戴（虚拟数据）", "external_id": "demo-mood-1213"},
    ]
    imported = client.post("/v1/wearables/import", json={"records": records}, headers=owner)
    assert imported.status_code == 200, imported.text
    assert imported.json()["accepted"] == 3

    # 同一条记录（相同 external_id）重复导入不重复计数。
    again = client.post("/v1/wearables/import", json={"records": records}, headers=owner).json()
    assert again["accepted"] == 0 and again["unchanged"] == 3

    status = client.get("/v1/wearables/state", headers=owner).json()
    metrics = {m["metric_key"]: m for m in status["metrics"]}
    # 生理指标带完整溯源字段。
    steps = metrics["steps"]
    assert steps["available"] is True and steps["value"] == 8123
    assert steps["collected_at"] == "2026-12-13T09:55:00+08:00"
    assert steps["timezone"] == "Asia/Shanghai"
    assert steps["authorization_scope"] == "companion_reference"
    assert steps["data_type"] == "steps_count"
    assert "activity" in metrics and metrics["activity"]["label"] == "运动"
    assert metrics["activity"]["scope"] == "physical" and metrics["activity"]["display"] == "暂无记录"
    # 心理指标只有 demo 来源：真实穿戴无来源 → 暂无记录，且不混入 demo。
    assert metrics["mood"]["available"] is False
    assert metrics["mood"]["display"] == "暂无记录"
    assert metrics["stress"]["display"] == "暂无记录"
    assert metrics["vitality"]["display"] == "暂无记录"

    # 账号隔离：另一账户看不到溯源记录。
    other_status = client.get("/v1/wearables/state", headers=other).json()
    assert all(not m["available"] for m in other_status["metrics"])

    # 健康数据供角色引用：private 范围的血氧不进入模型上下文，共享的步数进入。
    calls = _capture_turn(monkeypatch)
    client.post("/v1/chat/physical/turn", headers=owner, json={
        "request_id": "r8-ctx", "text": "今天状态一般", "share_summary": True,
    })
    background = calls[-1]["context"]["background_readings"]
    keys = [b.get("metric_key") for b in background if isinstance(b, dict)]
    assert "steps" in keys
    assert "blood_oxygen" not in keys, "授权范围 private 的血氧不应进入搭子上下文"


# ---------- 验收 2：手账加入计划幂等状态 + 固定时钟任务闭环 ----------

def test_plan_from_todo_status_and_fixed_clock_review(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", ANCHOR_NOW)
    owner = h(make_session(client, "计划闭环甲"))

    # 生成一条带待办的心理手账（复用上一轮辅助，注入固定日期与待办）。
    def summarize(payload):
        return {
            "summary": "今天整理计划。", "feelings": "平稳",
            "todos": [{"id": "todo-a", "title": "背 30 个单词", "category_id": "study"}],
            "companion_message": "先聊到这里。", "mode_used": "mock",
        }
    monkeypatch.setattr(companion_client, "journal", summarize)
    turn = client.post("/v1/chat/psychological/turn", headers=owner,
                       json={"text": "我之后想背单词。", "request_id": "r8-note"}).json()
    farewell = client.post("/v1/chat/psychological/turn", headers=owner,
                           json={"text": "那我累了，拜拜", "request_id": "r8-bye"}).json()
    anchor = farewell["journal_anchor_id"]
    entry = client.post("/v1/journal/generate", headers=owner,
                        json={"role": "psychological", "anchor_id": anchor}).json()
    entry_id = entry["id"]
    todo_id = entry["todos"][0]["id"]  # 生成流程会重排待办 id，取实际落库 id

    # 加入计划前：未加入。
    before = client.get(f"/v1/journal/entries/{entry_id}/todos/{todo_id}/plan", headers=owner).json()
    assert before["joined"] is False

    # 重复点击（网络重试）：第一次 created=true，第二次 created=false 且同一 task id。
    first = client.post(f"/v1/journal/entries/{entry_id}/todos/{todo_id}/plan", headers=owner).json()
    second = client.post(f"/v1/journal/entries/{entry_id}/todos/{todo_id}/plan", headers=owner).json()
    assert first["created"] is True and second["created"] is False
    assert first["task"]["id"] == second["task"]["id"]

    # 查询状态显示已加入，按钮据此置灰。
    after = client.get(f"/v1/journal/entries/{entry_id}/todos/{todo_id}/plan", headers=owner).json()
    assert after["joined"] is True and after["task"]["id"] == first["task"]["id"]

    # 固定时钟：12-13 本人确认完成，12-14 日报昨日回顾恰好一条。
    confirm = client.post(f"/v1/tasks/{first['task']['id']}/confirm", headers=owner, json={
        "event_id": "r8-confirm-once", "status": "completed", "confirmed_on": DAY,
    })
    assert confirm.status_code == 200, confirm.text
    # 同 event_id 幂等：再确认不改状态。
    client.post(f"/v1/tasks/{first['task']['id']}/confirm", headers=owner, json={
        "event_id": "r8-confirm-once", "status": "completed", "confirmed_on": DAY,
    })
    next_day = client.get(f"/v1/reports/daily?scope=psychological&anchor={NEXT_DAY}", headers=owner).json()
    review = [t for t in next_day["previous_tasks"] if t["title"] == "背 30 个单词"]
    assert len(review) == 1, f"昨日回顾应恰好一条，实际 {len(review)}"

    # 改期后从新日期提醒：reschedule 改截止日，任务仍在且日期更新。
    moved = client.post(f"/v1/tasks/{first['task']['id']}", headers=owner,
                        json={"due_date": "2026-12-15"}).json()
    assert moved["due_date"] == "2026-12-15"


# ---------- 验收 3：兴趣推荐理由 / 开关 / 去重 / 公开关键词检索 ----------

def test_topic_reason_switch_dedup_and_public_interest_input(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", ANCHOR_NOW)
    owner = h(make_session(client, "兴趣推荐甲"))

    # 首次问答写入已授权的公开兴趣关键词。
    client.post("/v1/onboarding", headers=owner, json={
        "mood": "good", "interests": ["科幻", "跑步"], "research_topics": ["机器学习"],
        "concerns": [], "health_profile": {},
    })

    base = {"source": "github", "source_name": "GitHub Trending", "url": "https://github.com/org/sci-fi",
            "published_at": DAY, "demo": False, "topic": "科幻"}
    t1 = client.post("/v1/topics", headers=owner, json={**base, "id": "r8-topic-1",
                     "title": "科幻开源项目", "summary": "一个科幻主题的开源项目",
                     "external_id": "gh:org/sci-fi", "reason": "匹配你的兴趣：科幻"}).json()
    assert t1["reason"] == "匹配你的兴趣：科幻"
    # 同一外部来源换 id 重推：去重回原条目。
    t2 = client.post("/v1/topics", headers=owner, json={**base, "id": "r8-topic-1-dup",
                     "title": "科幻开源项目（重复）", "summary": "重复推送",
                     "external_id": "gh:org/sci-fi", "reason": "重复"}).json()
    assert t2["id"] == "r8-topic-1", "同一外部来源不应产生新条目"

    # 组一：科幻兴趣；组二：搭子偏好关键词。两组都能列出并带理由。
    items = client.get("/v1/topics?interest=科幻", headers=owner).json()
    assert any(i["id"] == "r8-topic-1" and i["reason"] for i in items["items"])

    # 未显式传 interest 时，用首次问答的公开兴趣作为检索输入（不含私聊/健康/密钥）。
    auto = client.get("/v1/topics", headers=owner).json()
    assert "科幻" in (auto.get("interest_input") or "")

    # 关闭外部兴趣请求后，外部来源不再展示；重开恢复。
    off = client.post("/v1/topics/settings", headers=owner,
                      json={"external_requests_enabled": False}).json()
    assert off["external_requests_enabled"] is False
    hidden = client.get("/v1/topics", headers=owner).json()["items"]
    assert "r8-topic-1" not in [i["id"] for i in hidden]
    client.post("/v1/topics/settings", headers=owner,
                json={"external_requests_enabled": True})
    restored = client.get("/v1/topics", headers=owner).json()["items"]
    assert "r8-topic-1" in [i["id"] for i in restored]

    # 账号隔离：另一账户关闭开关不影响本账户。
    other = h(make_session(client, "兴趣推荐乙"))
    client.post("/v1/topics/settings", headers=other,
                json={"external_requests_enabled": False})
    assert client.get("/v1/topics/settings", headers=owner).json()["external_requests_enabled"] is True
