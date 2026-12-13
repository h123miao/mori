"""第七轮「02 目标、提醒与六种报告」回归。

覆盖本协作包相对基线 d746665 的两项能力：
  1. 心理报告（日/月/年）聚合本人已保存的手账正文，来源/日期/账户隔离清楚可查；
  2. 手账待办加入计划的幂等入口——同一条待办只创建、完成、统计一次。
另核对验收项 3：健康读数变化只触发可选询问，任务完成只认本人确认。

每个测试使用独立 SQLite 文件；固定时钟 MORI_NOW（上海 2026-12-10 10:00）。
"""

from __future__ import annotations

from app import companion_client, store
from tests.test_round6 import client, h, make_session

ANCHOR_NOW = "2026-12-10T02:00:00Z"  # 上海 12-10 10:00
DAY = "2026-12-10"


def _make_psych_journal(client, owner, *, monkeypatch, summary="今天心绪平稳。", feelings="平静"):
    """通过真实聊天→结束语→generate 流程生成一篇当天心理手账。"""
    monkeypatch.setenv("MORI_NOW", ANCHOR_NOW)

    def summarize(payload):
        return {
            "summary": summary,
            "feelings": feelings,
            "todos": [{"title": "阅读论文", "category_id": "study"}],
            "companion_message": "今天先聊到这里。",
            "mode_used": "mock",
        }

    monkeypatch.setattr(companion_client, "journal", summarize)
    r = client.post(
        "/v1/chat/psychological/turn", headers=owner,
        json={"text": "今天状态不错，之后想读论文。", "request_id": "note-r7"},
    )
    assert r.status_code == 200, r.text
    r2 = client.post(
        "/v1/chat/psychological/turn", headers=owner,
        json={"text": "那我累了，拜拜", "request_id": "bye-r7"},
    )
    assert r2.status_code == 200, r2.text
    anchor = r2.json()["journal_anchor_id"]
    assert anchor, "结束语应返回 journal_anchor_id"
    generated = client.post(
        "/v1/journal/generate", headers=owner,
        json={"role": "psychological", "anchor_id": anchor},
    )
    assert generated.status_code == 200, generated.text
    return generated.json()


# ---------- 验收 4：心理报告聚合手账正文 + 账户归属 ----------

def test_psych_reports_aggregate_saved_journal_with_account_isolation(client, monkeypatch):
    owner = h(make_session(client, "报告归属甲"))
    other = h(make_session(client, "报告归属乙"))
    entry = _make_psych_journal(client, owner, monkeypatch=monkeypatch)
    assert entry["day"] == DAY

    # 心理日报出现手账 section，正文/感受/待办均来自本人已保存手账，来源标注清楚。
    daily = client.get(
        f"/v1/reports/daily?scope=psychological&anchor={DAY}", headers=owner
    ).json()
    assert daily["has_journal_data"] is True
    sections = {s["id"]: s for s in daily["sections"]}
    assert "journal_notes" in sections
    rows = sections["journal_notes"]["rows"]
    values = [r["value"] for r in rows if r["value"]]
    assert any("今天心绪平稳" in v for v in values)
    assert any("阅读论文" in v for v in values)
    assert all(r["data_kind"] == "journal" and r["source"] == "self_report" for r in rows)

    # 月报 / 年报同样聚合，且按周期使用不同 section 标题。
    monthly = client.get(
        f"/v1/reports/monthly?scope=psychological&anchor={DAY}", headers=owner
    ).json()
    yearly = client.get(
        f"/v1/reports/yearly?scope=psychological&anchor={DAY}", headers=owner
    ).json()
    assert monthly["has_journal_data"] is True and yearly["has_journal_data"] is True
    assert "journal_notes" in {s["id"] for s in monthly["sections"]}
    assert "journal_notes" in {s["id"] for s in yearly["sections"]}

    # 生理报告不掺入手账正文（正文属于心理总览聚合）。
    physical = client.get(
        f"/v1/reports/daily?scope=physical&anchor={DAY}", headers=owner
    ).json()
    assert "journal_notes" not in {s["id"] for s in physical["sections"]}

    # 账户隔离：第二账户看不到甲的手账聚合结果。
    other_report = client.get(
        f"/v1/reports/daily?scope=psychological&anchor={DAY}", headers=other
    ).json()
    assert other_report["has_journal_data"] is False
    assert "journal_notes" not in {s["id"] for s in other_report["sections"]}


def test_journal_edit_refreshes_report_cache(client, monkeypatch):
    owner = h(make_session(client, "缓存刷新"))
    entry = _make_psych_journal(client, owner, monkeypatch=monkeypatch)

    first = client.get(
        f"/v1/reports/daily?scope=psychological&anchor={DAY}", headers=owner
    ).json()
    assert any("今天心绪平稳" in (r["value"] or "") for r in first["sections"][-1]["rows"])

    # 编辑手账后版本递增，报告缓存失效，重新读到新正文。
    body = {
        "summary": "改后的正文：去图书馆自习。", "feelings": "专注",
        "todos": entry["todos"],
    }
    edited = client.patch(
        f"/v1/journal/entries/{entry['id']}", headers=owner, json=body
    )
    assert edited.status_code == 200, edited.text
    second = client.get(
        f"/v1/reports/daily?scope=psychological&anchor={DAY}", headers=owner
    ).json()
    values = [r["value"] or "" for s in second["sections"] if s["id"] == "journal_notes" for r in s["rows"]]
    assert any("改后的正文" in v for v in values)
    assert not any("今天心绪平稳" in v for v in values)


# ---------- 手账待办加入计划：只创建、完成、统计一次 ----------

def test_plan_from_todo_idempotent_create_confirm_and_report_once(client, monkeypatch):
    owner = h(make_session(client, "待办转计划"))
    other = h(make_session(client, "越权账户"))
    entry = _make_psych_journal(client, owner, monkeypatch=monkeypatch)
    todo_id = entry["todos"][0]["id"]
    url = f"/v1/journal/entries/{entry['id']}/todos/{todo_id}/plan"

    # 越权：他人手账的待办不能加入计划。
    assert client.post(url, headers=other).status_code == 404
    # 不存在的待办。
    assert client.post(
        f"/v1/journal/entries/{entry['id']}/todos/todo_missing/plan", headers=owner
    ).status_code == 404

    first = client.post(url, headers=owner)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["created"] is True
    task = body["task"]
    assert task["horizon"] == "short" and task["scope"] == "psychological"
    assert task["title"] == "阅读论文" and task["due_date"] == DAY

    # 重复加入：返回同一条任务，created=false，未新增。
    second = client.post(url, headers=owner).json()
    assert second["created"] is False and second["task"]["id"] == task["id"]
    tasks = client.get("/v1/tasks", headers=owner).json()["items"]
    assert len([t for t in tasks if t["title"] == "阅读论文"]) == 1

    # 完成只经本人确认；event_id 幂等，重试不改状态、不改确认日。
    confirm = {
        "event_id": "evt-plan-r7", "status": "completed", "confirmed_on": DAY,
    }
    done = client.post(f"/v1/tasks/{task['id']}/confirm", headers=owner, json=confirm)
    assert done.status_code == 200, done.text
    replay = client.post(
        f"/v1/tasks/{task['id']}/confirm", headers=owner,
        json={**confirm, "status": "skipped", "confirmed_on": "2026-12-11"},
    )
    assert replay.json() == done.json()
    assert client.post(
        f"/v1/tasks/{task['id']}/confirm", headers=other, json=confirm
    ).status_code == 404

    # 报告统计一次：当期与次日回顾都只出现这一条，且确认日不被重试改写。
    report = client.get(
        f"/v1/reports/daily?scope=psychological&anchor={DAY}", headers=owner
    ).json()
    assert len([t for t in report["tasks"] if t["id"] == task["id"]]) == 1
    next_day = client.get(
        "/v1/reports/daily?scope=psychological&anchor=2026-12-11", headers=owner
    ).json()
    prev = [t for t in next_day["previous_tasks"] if t["id"] == task["id"]]
    assert len(prev) == 1
    assert prev[0]["status"] == "completed" and prev[0]["confirmed_on"] == DAY


# ---------- 验收 3：读数变化只触发可选询问，不自动完成任务 ----------

def test_wearable_readings_do_not_complete_task(client, monkeypatch):
    owner = h(make_session(client, "读数不代确认"))
    monkeypatch.setenv("MORI_NOW", ANCHOR_NOW)
    task = client.post(
        "/v1/tasks", headers=owner,
        json={"scope": "physical", "horizon": "short", "title": "高数考试", "due_date": DAY},
    ).json()
    assert task["status"] == "pending"

    # 导入健康读数（心率/血氧/步数/情绪标签）——即使显示“考完了”相关的生理指标，
    # 也不能作为考试已完成的证据，任务状态保持 pending。
    imported = client.post(
        "/v1/wearables/import", headers=owner,
        json={"records": [
            {"day": DAY, "metric_key": "resting_hr_bpm", "value": 68, "unit": "bpm",
             "source": "wearable", "source_name": "测试手环", "external_id": "hr-1"},
            {"day": DAY, "metric_key": "spo2_percent", "value": 98, "unit": "%",
             "source": "wearable", "source_name": "测试手环", "external_id": "spo2-1"},
            {"day": DAY, "metric_key": "emotion_tag", "value": "平静",
             "source": "wearable", "source_name": "测试手环", "external_id": "emo-1"},
        ]},
    )
    assert imported.status_code == 200, imported.text
    after = [t for t in client.get("/v1/tasks", headers=owner).json()["items"] if t["id"] == task["id"]][0]
    assert after["status"] == "pending" and after["confirmed_on"] is None

    # 聊天里只给出可选询问（task_prompts），不是自动完成。
    turn = client.post(
        "/v1/chat/physical/turn", headers=owner,
        json={"text": "我今天考试感觉怎么样", "request_id": "ask-r7"},
    ).json()
    prompt_ids = [t["id"] for t in turn.get("task_prompts", [])]
    assert task["id"] in prompt_ids
    assert "reminder_prompts" in turn  # 提醒是可选询问，需要本人确认



def test_concurrent_todo_plan_retries_return_same_task(client):
    from concurrent.futures import ThreadPoolExecutor

    account = store.create_user("并发回归", "Asia/Shanghai")
    params = (account["user_id"], "test-entry", "test-todo", "physical", "散步", "2026-12-13")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: store.create_plan_from_todo(*params), range(4)))
    assert len({task["id"] for task, _ in results}) == 1
    assert sum(created for _, created in results) == 1
