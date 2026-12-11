"""第一轮修复回归：授权隔离、提醒事件、报告可信度、穿戴与记忆生命周期。"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import companion_client, store
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "round1.sqlite3"))
    monkeypatch.delenv("MORI_COMPANION_URL", raising=False)
    monkeypatch.delenv("MORI_NOW", raising=False)
    monkeypatch.delenv("MORI_WEARABLE_UNAVAILABLE", raising=False)
    store.init_db()
    with TestClient(app) as test_client:
        yield test_client


def session(client: TestClient, name: str = "修复验证") -> dict:
    response = client.post("/v1/session", json={"display_name": name, "timezone": "Asia/Shanghai"})
    assert response.status_code == 200, response.text
    return response.json()


def auth(s: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {s['token']}"}


def capture(client: TestClient, monkeypatch) -> list[dict]:
    """记录发给 8001 模型服务的请求体，用来核验上下文里没有违禁素材。"""
    calls: list[dict] = []

    def spy(payload: dict):
        calls.append(json.loads(json.dumps(payload, ensure_ascii=False)))
        return companion_client.mock_turn(payload)

    monkeypatch.setattr(companion_client, "turn", spy)
    return calls


def text_of(calls: list[dict]) -> str:
    return json.dumps(calls, ensure_ascii=False)


# ---------- 授权与上下文隔离 ----------

def test_private_text_never_shared_and_authorization_is_actionable(client, monkeypatch):
    s = session(client)
    h = auth(s)
    calls = capture(client, monkeypatch)

    client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "private-1", "text": "私密高数笔记A", "share_summary": False},
        headers=h,
    )
    private = calls[-1]["context"]
    assert "私密高数笔记A" in text_of(calls[-1:])
    assert private["private_transcript_included"] is True
    assert set(private["blocked_sources"]) == {
        "private_chat_raw_text", "private_chat_derived_memory", "role_ai_diary"
    }

    # 没有独立摘要 + 没有授权：群聊/旁观拿不到任何私聊素材。
    client.post(
        "/v1/chat/group/turn",
        json={"request_id": "group-no-auth", "text": "群里聊聊", "share_summary": True},
        headers=h,
    )
    assert "私密高数笔记A" not in text_of(calls[-1:])

    summary = client.post(
        "/v1/shared-summaries",
        json={
            "scope": "physical", "title": "公开摘要B", "body": "这是用户单独整理并授权的内容",
            "audiences": ["group", "watch", "other_companion"],
        },
        headers=h,
    ).json()
    grants = {a["audience"]: a["id"] for a in summary["authorizations"]}

    client.post(
        "/v1/chat/group/turn",
        json={"request_id": "group-auth", "text": "群里聊聊", "share_summary": True},
        headers=h,
    )
    group_ctx = calls[-1]["context"]
    assert "公开摘要B" in text_of(calls[-1:])
    assert "私密高数笔记A" not in text_of(calls[-1:])
    assert group_ctx["data_authorizations"]["active"] is True

    client.post(
        "/v1/chat/watch/turn",
        json={"request_id": "watch-auth", "topic": "wellbeing", "share_summary": True},
        headers=h,
    )
    assert "公开摘要B" in text_of(calls[-1:])
    assert "私密高数笔记A" not in text_of(calls[-1:])

    client.post(
        "/v1/chat/psychological/turn",
        json={"request_id": "other-companion", "text": "另一搭子", "share_summary": True},
        headers=h,
    )
    assert "公开摘要B" in text_of(calls[-1:])

    # 单次请求未点分享许可时，即使存在授权也不组装共享素材。
    client.post(
        "/v1/chat/group/turn",
        json={"request_id": "group-no-flag", "text": "群里聊聊", "share_summary": False},
        headers=h,
    )
    assert "公开摘要B" not in text_of(calls[-1:])

    # 角色 AI 日记只读且不进入上下文
    role_diary = next(
        d for d in client.get("/v1/diaries/ai", headers=h).json()["items"]
        if d["kind"] == "ai"
    )
    assert client.patch(
        f"/v1/diaries/{role_diary['id']}", json={"body": "篡改"}, headers=h
    ).status_code == 403
    assert role_diary["body"] not in text_of(calls)

    # 撤销一条授权：立刻清理检索缓存，后续请求不再带该受众素材。
    before = client.get("/v1/retrieval-cache", headers=h).json()["count"]
    assert before > 0
    revoked = client.delete(f"/v1/authorizations/{grants['group']}", headers=h)
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert client.get("/v1/retrieval-cache", headers=h).json()["count"] == 0
    client.post(
        "/v1/chat/group/turn",
        json={"request_id": "group-revoked", "text": "群里聊聊", "share_summary": True},
        headers=h,
    )
    assert "公开摘要B" not in text_of(calls[-1:])

    # 拒绝授权：显式接口 + 不生效
    standalone = client.post(
        "/v1/authorizations",
        json={
            "scope": "physical", "audience": "recommendation",
            "summary_id": summary["id"], "note": "推荐位候选授权",
        },
        headers=h,
    ).json()
    rejected = client.post(f"/v1/authorizations/{standalone['id']}/reject", headers=h)
    assert rejected.json()["status"] == "rejected"
    assert all(
        a["status"] != "active"
        for a in client.get("/v1/authorizations?status=active", headers=h).json()["items"]
        if a["id"] == standalone["id"]
    )


def test_account_isolation_for_authorizations_and_cache(client):
    a, b = session(client, "A"), session(client, "B")
    ha, hb = auth(a), auth(b)
    summary = client.post(
        "/v1/shared-summaries",
        json={
            "scope": "physical", "title": "A 的摘要", "body": "仅 A 可见",
            "audiences": ["group"],
        },
        headers=ha,
    ).json()
    auth_id = summary["authorizations"][0]["id"]
    assert client.get("/v1/shared-summaries", headers=hb).json()["items"] == []
    assert client.delete(f"/v1/authorizations/{auth_id}", headers=hb).status_code == 404
    assert client.get("/v1/authorizations", headers=ha).json()["items"][0]["status"] == "active"


# ---------- 一次性提醒 ----------

def test_exam_reminder_event_idempotency_and_cross_day(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-10T02:00:00Z")  # 上海 12-10 10:00
    s = session(client)
    h = auth(s)
    calls = capture(client, monkeypatch)

    parent = client.post(
        "/v1/tasks",
        json={
            "scope": "physical", "horizon": "long", "title": "通过高数课程",
            "due_date": "2026-12-20",
        },
        headers=h,
    ).json()
    exam = client.post(
        "/v1/tasks",
        json={
            "scope": "physical", "horizon": "short", "title": "高数考试",
            "due_date": "2026-12-09", "parent_id": parent["id"],
        },
        headers=h,
    ).json()
    no_consent = client.post(
        "/v1/reminders",
        json={
            "task_id": exam["id"], "title": "高数考完了吗",
            "trigger_at": "2026-12-10T09:00", "consent": False,
        },
        headers=h,
    )
    assert no_consent.status_code == 400
    assert no_consent.json()["error"]["code"] == "consent_required"

    reminder = client.post(
        "/v1/reminders",
        json={
            "task_id": exam["id"], "title": "高数考完了吗",
            "trigger_at": "2026-12-10T09:00", "consent": True,
            "frequency": "once",
        },
        headers=h,
    ).json()
    assert reminder["consent"] is True

    # 穿戴读数只作为背景，不触发提醒，也不改变任务状态。
    client.post(
        "/v1/wearables/import",
        json={"records": [{
            "day": "2026-12-10", "metric_key": "stress_index", "value": 72,
            "unit": "指数", "source": "wearable", "source_name": "手环A",
        }]},
        headers=h,
    )
    first = client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "exam-turn-1", "text": "今天状态一般", "share_summary": True},
        headers=h,
    ).json()
    assert any(p["text"] == "高数考完了吗" for p in first["reminder_prompts"])
    background = calls[-1]["context"]["background_readings"]
    assert any(r["metric_key"] == "stress_index" and r["source"] == "wearable_background" for r in background)
    assert all(t["id"] != exam["id"] for t in first["task_prompts"])  # 到期日不同，只由提醒触发

    second = client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "exam-turn-2", "text": "再聊聊", "share_summary": True},
        headers=h,
    ).json()
    assert second["reminder_prompts"] == []
    assert [
        t for t in client.get("/v1/tasks", headers=h).json()["items"] if t["id"] == exam["id"]
    ][0]["status"] == "pending"

    confirm_body = {
        "event_id": "exam-event-1", "status": "completed", "confirmed_on": "2026-12-10",
    }
    done = client.post(f"/v1/tasks/{exam['id']}/confirm", json=confirm_body, headers=h)
    replay = client.post(
        f"/v1/tasks/{exam['id']}/confirm",
        json={**confirm_body, "status": "skipped", "confirmed_on": "2026-12-11"}, headers=h,
    )
    assert done.status_code == replay.status_code == 200
    assert done.json() == replay.json()

    # 跨日复核：次日报告的 previous_tasks 含该考试，长期父任务仍待处理。
    monkeypatch.setenv("MORI_NOW", "2026-12-11T02:00:00Z")
    report = client.get(
        "/v1/reports/daily?scope=physical&anchor=2026-12-11", headers=h
    ).json()
    previous = [t for t in report["previous_tasks"] if t["id"] == exam["id"]]
    assert len(previous) == 1 and previous[0]["confirmed_on"] == "2026-12-10"
    tasks = client.get("/v1/tasks", headers=h).json()["items"]
    assert [t for t in tasks if t["id"] == parent["id"]][0]["status"] == "pending"


def test_reminder_frequency_close_skip_reschedule_events(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-10T02:00:00Z")
    s = session(client)
    h = auth(s)
    task = client.post(
        "/v1/tasks",
        json={
            "scope": "psychological", "horizon": "short", "title": "整理笔记",
            "due_date": "2026-12-12",
        },
        headers=h,
    ).json()
    reminder = client.post(
        "/v1/reminders",
        json={
            "task_id": task["id"], "title": "笔记整理了吗",
            "trigger_at": "2026-12-12T09:00", "consent": True,
        },
        headers=h,
    ).json()
    rid = reminder["id"]

    moved = client.post(
        f"/v1/reminders/{rid}/reschedule",
        json={"trigger_at": "2026-12-13T09:00"}, headers=h,
    ).json()
    assert moved["trigger_at"] == "2026-12-13T09:00"
    freq = client.post(
        f"/v1/reminders/{rid}/frequency", json={"frequency": "weekly"}, headers=h
    ).json()
    assert freq["frequency"] == "weekly"
    skipped = client.post(f"/v1/reminders/{rid}/skip", headers=h).json()
    assert skipped["status"] == "skipped"
    closed = client.post(f"/v1/reminders/{rid}/close", headers=h).json()
    assert closed["status"] == "closed"

    types = {e["event_type"] for e in client.get(f"/v1/reminders/{rid}", headers=h).json()["events"]}
    assert {"created", "rescheduled", "frequency_changed", "skipped", "closed"} <= types


# ---------- 报告与草稿 ----------

def test_six_reports_keep_section_ids_and_track_sources(client):
    s = session(client)
    h = auth(s)
    expected = {
        ("physical", "daily"): ["metrics", "analysis"],
        ("physical", "monthly"): ["sleep", "heart_oxygen", "activity", "analysis"],
        ("physical", "yearly"): ["metrics", "trends"],
        ("psychological", "daily"): ["wearable_mood", "day_log"],
        ("psychological", "monthly"): ["wearable_mood", "diary_summary"],
        ("psychological", "yearly"): [
            "wearable_mood", "milestones", "people", "books", "hobbies"
        ],
    }
    for (scope, period), section_ids in expected.items():
        body = client.get(
            f"/v1/reports/{period}?scope={scope}&anchor=2026-12-11", headers=h
        ).json()
        assert [sec["id"] for sec in body["sections"]] == section_ids
        assert body["generated_at"]
        assert body["coverage"]["total_days"] >= 1
        assert all(
            "source" in row and "observed_at" in row and "data_kind" in row
            for sec in body["sections"] for row in sec["rows"]
        )


def test_example_history_review_previous_month_year_and_footprint(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2027-01-15T02:00:00Z")
    s = session(client)
    h = auth(s)
    seeded = client.post("/v1/examples/seed", headers=h).json()
    assert seeded["seeded"] == 2

    previous_month = client.get(
        "/v1/reports/monthly?scope=psychological&anchor=2026-12-15", headers=h
    ).json()
    assert previous_month["start_date"] == "2026-12-01"
    assert any(r["data_kind"] == "example" for r in previous_month["example_rows"])
    assert any(
        r["value"] == "【示例历史】上月读完一本书"
        for sec in previous_month["sections"] for r in sec["rows"]
    )

    previous_year = client.get(
        "/v1/reports/yearly?scope=psychological&anchor=2026-12-11", headers=h
    ).json()
    assert previous_year["has_example_data"] is True
    assert any(r["data_kind"] == "example" for r in previous_year["example_rows"])

    footprint = client.get(
        "/v1/reports/yearly?scope=psychological&anchor=2026-12-11", headers=h
    ).json()
    by_id = {sec["id"]: sec for sec in footprint["sections"]}
    assert any(r["data_kind"] == "example" for r in by_id["people"]["rows"])


def test_ai_drafts_editable_but_role_diary_readonly(client):
    s = session(client)
    h = auth(s)
    for scope in ("physical", "psychological"):
        body = client.post(
            f"/v1/chat/{scope}/turn",
            json={"request_id": f"draft-{scope}", "text": "写点东西"}, headers=h,
        ).json()
        draft = next(d for d in body["drafts"] if d["kind"] == scope)
        edited = client.patch(
            f"/v1/diaries/{draft['id']}",
            json={"title": f"我编辑的{scope}草稿", "status": "confirmed"}, headers=h,
        )
        assert edited.status_code == 200
        assert edited.json()["status"] == "confirmed"

    group = client.post(
        "/v1/chat/group/turn",
        json={"request_id": "draft-group", "text": "一起写"}, headers=h,
    ).json()
    role = next(d for d in group["drafts"] if d["kind"] == "ai")
    assert client.patch(
        f"/v1/diaries/{role['id']}", json={"status": "confirmed"}, headers=h
    ).status_code == 403


# ---------- 穿戴 / 记忆 / 话题 ----------

def test_wearable_source_window_dedupe_and_unavailable(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-10T02:00:00Z")
    s = session(client)
    h = auth(s)
    bad_source = client.post(
        "/v1/wearables/import",
        json={"records": [{
            "day": "2026-12-10", "metric_key": "steps", "value": 10,
            "source": "wearable", "source_name": "演示数据",
        }]},
        headers=h,
    )
    assert bad_source.status_code == 400
    assert bad_source.json()["error"]["code"] == "unsupported_source"

    old_day = client.post(
        "/v1/wearables/import",
        json={"records": [{
            "day": "2020-01-01", "metric_key": "steps", "value": 10,
            "source": "wearable", "source_name": "手环A",
        }]},
        headers=h,
    )
    assert old_day.status_code == 400
    assert old_day.json()["error"]["code"] == "outside_time_window"

    record = {
        "day": "2026-12-10", "metric_key": "steps", "value": 8000,
        "unit": "步", "source": "wearable", "source_name": "手环A",
        "external_id": "steps-1",
    }
    assert client.post("/v1/wearables/import", json={"records": [record]}, headers=h).json() == {
        "accepted": 1, "updated": 0, "unchanged": 0
    }
    assert client.post("/v1/wearables/import", json={"records": [record]}, headers=h).json() == {
        "accepted": 0, "updated": 0, "unchanged": 1
    }
    changed = client.post(
        "/v1/wearables/import",
        json={"records": [{**record, "value": 9000}]}, headers=h,
    ).json()
    assert changed == {"accepted": 0, "updated": 1, "unchanged": 0}

    status = client.get("/v1/wearables/status", headers=h).json()
    assert status["available"] is True and status["source_name"] == "手环A"

    monkeypatch.setenv("MORI_WEARABLE_UNAVAILABLE", "1")
    assert client.get("/v1/wearables/status", headers=h).json()["reason"] == "device_unavailable"
    blocked = client.post("/v1/wearables/import", json={"records": [record]}, headers=h)
    assert blocked.status_code == 503
    assert blocked.json()["error"]["code"] == "wearable_unavailable"


def test_memory_recycle_restore_recheck_and_purge(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-10T02:00:00Z")
    s = session(client)
    h = auth(s)
    summary = client.post(
        "/v1/shared-summaries",
        json={
            "scope": "physical", "title": "待删摘要", "body": "临时内容",
            "audiences": ["group"],
        },
        headers=h,
    ).json()
    deleted = client.request(
        "DELETE", "/v1/memory",
        json={"kind": "summary", "ref_id": summary["id"], "label": "待删摘要"},
        headers=h,
    ).json()
    assert deleted["purge_after"].startswith("2027-01-09")

    recycle = client.get("/v1/memory/recycle", headers=h).json()["items"]
    assert len(recycle) == 1 and recycle[0]["days_remaining"] == 30
    assert client.get("/v1/shared-summaries", headers=h).json()["items"][0]["revoked"] is True
    assert client.get("/v1/retrieval-cache", headers=h).json()["count"] == 0

    # 恢复前复核授权：没有新的有效授权则拒绝，并给出可执行动作。
    restore = client.post(
        f"/v1/memory/recycle/{deleted['id']}/restore", json={}, headers=h
    )
    assert restore.status_code == 200
    result = restore.json()
    assert result["state"] == "authorization_required"
    assert result["action"] == "POST /v1/authorizations"

    fresh = client.post(
        "/v1/authorizations",
        json={
            "scope": "physical", "audience": "group",
            "summary_id": summary["id"], "note": "恢复前重新授权",
        },
        headers=h,
    ).json()
    restored = client.post(
        f"/v1/memory/recycle/{deleted['id']}/restore",
        json={"authorization_id": fresh["id"]}, headers=h,
    )
    assert restored.json()["state"] == "restored"
    assert client.get("/v1/shared-summaries", headers=h).json()["items"][0]["revoked"] is False

    # 可控时钟推进到 30 天后：清理与过期保护。
    diary = client.post(
        "/v1/diaries/physical",
        json={"title": "过期条目", "body": "内容", "day": "2026-12-10"}, headers=h,
    ).json()
    expired = client.request(
        "DELETE", "/v1/memory",
        json={"kind": "diary", "ref_id": diary["id"], "label": "过期条目"}, headers=h,
    ).json()
    monkeypatch.setenv("MORI_NOW", "2027-01-11T02:00:00Z")
    assert client.get("/v1/memory/recycle", headers=h).json()["items"][0]["days_remaining"] == 0
    assert client.post(
        f"/v1/memory/recycle/{expired['id']}/restore", json={}, headers=h
    ).json()["state"] == "expired"
    assert client.post("/v1/memory/purge", headers=h).json() == {"purged": 1}
    assert client.get("/v1/memory/recycle", headers=h).json()["items"] == []


def test_topics_github_original_link_news_example_and_not_interested(client):
    s = session(client)
    h = auth(s)
    github = client.post(
        "/v1/topics",
        json={
            "id": "topic-gh-1", "title": "健康记录工具", "summary": "候选项目",
            "source": "github", "source_name": "GitHub",
            "url": "https://github.com/example/health-log",
            "published_at": "2026-12-09", "demo": True,
        },
        headers=h,
    )
    assert github.status_code == 200
    assert github.json()["url"] == "https://github.com/example/health-log"
    assert github.json()["demo"] is True

    news = client.post(
        "/v1/topics",
        json={
            "id": "topic-news-1", "title": "一条新闻", "summary": "示例内容",
            "source": "news", "source_name": "示例",
        },
        headers=h,
    ).json()
    assert news["demo"] is True and news["title"].startswith("【示例新闻】")

    bad_link = client.post(
        "/v1/topics",
        json={
            "id": "topic-gh-bad", "title": "x", "summary": "y",
            "source": "github", "source_name": "GitHub",
            "url": "https://example.com/not-github",
        },
        headers=h,
    )
    assert bad_link.status_code == 400

    client.post("/v1/topics/topic-gh-1/not-interested", headers=h)
    ids = [t["id"] for t in client.get("/v1/topics", headers=h).json()["items"]]
    assert "topic-gh-1" not in ids
    assert "topic-news-1" in ids


def test_model_only_suggests_goals(client):
    s = session(client)
    h = auth(s)
    body = client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "suggest-only", "text": "想开始运动"}, headers=h,
    ).json()
    assert body["goal_suggestions"]
    assert client.get("/v1/tasks", headers=h).json()["items"] == []
    assert client.get("/v1/account", headers=h).json()["onboarding_complete"] is False
