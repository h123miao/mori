"""MORI 业务服务验收测试。

运行：python -m pytest -q
每个测试使用独立 SQLite 文件，互不污染。
"""

from __future__ import annotations

import base64
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import companion_client, store
from app.main import app

TINY_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "mori.sqlite3"))
    monkeypatch.delenv("MORI_COMPANION_URL", raising=False)
    store.init_db()
    with TestClient(app) as test_client:
        yield test_client


def make_session(client: TestClient, name: str = "演示用户") -> dict:
    response = client.post("/v1/session", json={"display_name": name, "timezone": "Asia/Shanghai"})
    assert response.status_code == 200, response.text
    return response.json()


def headers(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


def today_str() -> str:
    return date.today().isoformat()


def current_user(session: dict) -> dict:
    user = store.get_user_by_id(session["user_id"])
    assert user is not None
    return user


# ---------- 1. 健康检查 / 会话 / 认证 ----------

def test_healthz_session_account_and_auth(client: TestClient):
    assert client.get("/healthz").json() == {"status": "ok"}

    session = make_session(client)
    assert session["onboarding_complete"] is False
    assert session["timezone"] == "Asia/Shanghai"
    assert session["token"]

    account = client.get("/v1/account", headers=headers(session))
    assert account.status_code == 200
    assert account.json()["user_id"] == session["user_id"]

    no_token = client.get("/v1/account")
    assert no_token.status_code == 401
    assert no_token.json()["error"]["code"] == "unauthorized"

    bad_token = client.get("/v1/account", headers={"Authorization": "Bearer wrong"})
    assert bad_token.status_code == 401
    assert bad_token.json()["error"]["code"] == "invalid_token"

    companions = client.get("/v1/companions", headers=headers(session)).json()["items"]
    names = {c["role"]: c["name"] for c in companions}
    assert names == {"physical": "阿衡", "psychological": "小栖"}


# ---------- 2. 首次问答 / 草稿确认 / 档案分离 ----------

def test_onboarding_draft_edit_confirm_and_separate_profiles(client: TestClient):
    session = make_session(client)
    auth = headers(session)
    payload = {
        "mood": "平静",
        "interests": ["睡眠", "散步"],
        "research_topics": ["情绪"],
        "concerns": ["熬夜"],
        "emotional_pressure": "考试前容易紧张",
        "financial_pressure": "生活费紧张",
        "health_profile": {
            "favorite_sports": ["散步"],
            "height_cm": 170,
            "weight_kg": 60,
            "sleep_note": "入睡慢",
            "activity_note": "晚饭后散步",
        },
    }
    response = client.post("/v1/onboarding", json=payload, headers=auth)
    assert response.status_code == 200, response.text
    draft = response.json()["draft"]
    assert draft["kind"] == "psychological"
    assert draft["status"] == "draft"
    assert draft["readonly"] is False
    assert draft["use_in_chat"] is False

    # 未确认不能标记为可用于对话
    early = client.patch(
        f"/v1/diaries/{draft['id']}", json={"use_in_chat": True}, headers=auth
    )
    assert early.status_code == 400
    assert early.json()["error"]["code"] == "diary_not_confirmed"

    edited = client.patch(
        f"/v1/diaries/{draft['id']}",
        json={"title": "我的心理第一章", "status": "confirmed", "use_in_chat": True},
        headers=auth,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == "我的心理第一章"
    assert edited.json()["status"] == "confirmed"
    assert edited.json()["use_in_chat"] is True

    # 生理档案独立保存，心理第一章只是用户日记草稿
    onboarding = store.get_onboarding(session["user_id"])
    assert onboarding["mood"] == "平静"
    assert onboarding["emotional_pressure"] == "考试前容易紧张"
    assert onboarding["financial_pressure"] == "生活费紧张"
    assert onboarding["health_profile"]["height_cm"] == 170
    assert onboarding["health_profile"]["favorite_sports"] == ["散步"]
    assert onboarding["health_profile"]["sleep_note"] == "入睡慢"
    assert client.get("/v1/account", headers=auth).json()["onboarding_complete"] is True


def test_share_summary_controls_model_context(client: TestClient, monkeypatch):
    session = make_session(client)
    auth = headers(session)
    onboard = client.post(
        "/v1/onboarding",
        json={
            "mood": "低落",
            "emotional_pressure": "最近和同学相处有压力",
            "financial_pressure": "兼职收入不稳定",
            "health_profile": {"height_cm": 168, "sleep_note": "睡眠浅"},
        },
        headers=auth,
    ).json()
    draft_id = onboard["draft"]["id"]
    client.patch(
        f"/v1/diaries/{draft_id}",
        json={"status": "confirmed", "use_in_chat": True},
        headers=auth,
    )
    summary = client.post(
        "/v1/shared-summaries",
        json={
            "scope": "physical", "title": "授权摘要",
            "body": "用户主动整理的可分享摘要", "audiences": ["self"],
        },
        headers=auth,
    ).json()
    assert summary["authorizations"][0]["status"] == "active"
    captured: dict = {}

    def spy(payload: dict):
        captured.update(payload)
        return companion_client.mock_turn(payload)

    monkeypatch.setattr(companion_client, "turn", spy)

    client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "r-no-share", "text": "你好", "share_summary": False},
        headers=auth,
    )
    assert captured["context"]["facts"] == []
    assert captured["context"]["authorized_summary"] is None
    assert captured["context"]["approved_memory"] == []
    assert captured["context"]["topic_candidates"] == []

    client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "r-share", "text": "你好", "share_summary": True},
        headers=auth,
    )
    labels = {f["label"] for f in captured["context"]["facts"]}
    assert {"身高", "情感压力", "经济压力"} <= labels
    assert "授权摘要" in (captured["context"]["authorized_summary"] or "")


# ---------- 3. 搭子 / 年表 / 模型配置 ----------

def test_companions_book_and_model_config(client: TestClient):
    session = make_session(client)
    auth = headers(session)

    companions = client.get("/v1/companions", headers=auth).json()["items"]
    assert {c["role"] for c in companions} == {"physical", "psychological"}
    assert all(c["can_edit"] is True for c in companions)

    updated = client.put(
        "/v1/companions/physical",
        json={"name": "健健", "age": 26, "keywords": ["跑步", "睡眠"]},
        headers=auth,
    )
    assert updated.status_code == 200
    assert updated.json()["keywords"] == ["跑步", "睡眠"]

    invalid_book = client.post(
        "/v1/companions/physical/book", json={"max_age": 17}, headers=auth
    )
    assert invalid_book.status_code == 400
    assert invalid_book.json()["error"]["code"] == "invalid_request"

    book = client.post("/v1/companions/physical/book", json={"max_age": 60}, headers=auth)
    assert book.status_code == 200
    assert book.json()["status"] == "ready"
    assert book.json()["chapters"]
    assert book.json()["chapters"][0]["age"] == 1
    assert book.json()["chapters"][-1]["age"] == 60
    assert all(ch["age"] <= 60 for ch in book.json()["chapters"])
    assert client.get("/v1/companions/physical/book", headers=auth).json()["status"] == "ready"

    model = client.put(
        "/v1/companions/psychological/model",
        json={"provider_id": "server_configured", "model": "demo-model", "api_key": "TOP-SECRET"},
        headers=auth,
    )
    assert model.status_code == 200
    assert "TOP-SECRET" not in model.text
    assert model.json()["model_status"] == "not_tested"

    probe = client.post("/v1/companions/psychological/model/test", headers=auth)
    assert probe.status_code == 200
    assert "TOP-SECRET" not in probe.text
    assert "TOP-SECRET" not in json.dumps(client.get("/v1/companions", headers=auth).json())


# ---------- 4. 四种聊天 / 去重 / watch / 图片 / AI 日记只读 ----------

def test_chat_modes_dedupe_watch_and_image(client: TestClient):
    session = make_session(client)
    auth = headers(session)

    for mode in ("physical", "psychological", "group"):
        response = client.post(
            f"/v1/chat/{mode}/turn",
            json={"request_id": f"req-{mode}", "text": "今天有点累"},
            headers=auth,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["mode_used"] == "mock"
        assert body["messages"]
        assert all(m["speaker"] in ("user", "physical", "psychological") for m in body["messages"])
        assert body["drafts"]
        assert all(d["origin"] == "ai" for d in body["drafts"])
        # 生理/心理 AI 草稿可由本人编辑；角色 AI 日记只读。
        assert all(
            (d["kind"] == "ai" and d["readonly"]) or
            (d["kind"] in ("physical", "psychological") and not d["readonly"])
            for d in body["drafts"]
        )

    watch = client.post(
        "/v1/chat/watch/turn", json={"request_id": "req-watch", "topic": "news"}, headers=auth
    )
    assert watch.status_code == 200
    assert all(m["speaker"] != "user" for m in watch.json()["messages"])

    # 项目书：旁观支持暂停 / 恢复，换主题后再触发新一轮。
    paused = client.post("/v1/chat/watch/pause", json={"paused": True}, headers=auth)
    assert paused.status_code == 200
    assert paused.json() == {"mode": "watch", "paused": True}
    blocked = client.post(
        "/v1/chat/watch/turn", json={"request_id": "req-watch-paused", "topic": "fiction"}, headers=auth
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "watch_paused"
    assert client.get("/v1/chat/watch/state", headers=auth).json()["paused"] is True
    client.post("/v1/chat/watch/pause", json={"paused": False}, headers=auth)
    resumed = client.post(
        "/v1/chat/watch/turn", json={"request_id": "req-watch-resumed", "topic": "fiction"}, headers=auth
    )
    assert resumed.status_code == 200

    rejected = client.post(
        "/v1/chat/watch/turn",
        json={"request_id": "req-watch-text", "topic": "news", "text": "不能发正文"},
        headers=auth,
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "watch_rejects_text"

    first = client.post(
        "/v1/chat/physical/turn", json={"request_id": "dup", "text": "第一次"}, headers=auth
    ).json()
    second = client.post(
        "/v1/chat/physical/turn", json={"request_id": "dup", "text": "第二次"}, headers=auth
    ).json()
    assert first == second

    bad_image = client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "img-bad", "image_base64": "abc", "image_mime": "image/png"},
        headers=auth,
    )
    assert bad_image.status_code == 400
    assert bad_image.json()["error"]["code"] == "invalid_image"

    good_image = client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "img-ok", "image_base64": TINY_PNG, "image_mime": "image/png"},
        headers=auth,
    )
    assert good_image.status_code == 200, good_image.text
    assert "[图片" in good_image.json()["messages"][0]["text"]

    # 生理/心理 AI 草稿可编辑、可确认
    editable = client.patch(
        f"/v1/diaries/{first['drafts'][0]['id']}",
        json={"title": "我编辑的草稿", "status": "confirmed"}, headers=auth,
    )
    assert editable.status_code == 200
    assert editable.json()["title"] == "我编辑的草稿"

    group_body = client.post(
        "/v1/chat/group/turn",
        json={"request_id": "req-group-diary", "text": "一起聊聊"}, headers=auth,
    ).json()
    role_diary = next(d for d in group_body["drafts"] if d["kind"] == "ai")
    readonly = client.patch(
        f"/v1/diaries/{role_diary['id']}", json={"title": "改不了"}, headers=auth
    )
    assert readonly.status_code == 403
    assert readonly.json()["error"]["code"] == "ai_diary_readonly"

    history = client.get("/v1/chat/physical", headers=auth).json()["items"]
    assert any(m["text"] == "第一次" for m in history)


def test_diary_origin_tabs_and_mood_preview(client: TestClient):
    session = make_session(client)
    auth = headers(session)

    own = client.post(
        "/v1/diaries/psychological",
        json={"title": "我的记录", "body": "今天状态稳定", "day": "2026-12-10"},
        headers=auth,
    )
    assert own.status_code == 200
    client.post(
        "/v1/chat/psychological/turn",
        json={"request_id": "mood-happy", "text": "今天完成了作业，挺开心"},
        headers=auth,
    )
    client.post(
        "/v1/chat/psychological/turn",
        json={"request_id": "mood-angry", "text": "事情有点让人心烦"},
        headers=auth,
    )

    mine = client.get("/v1/diaries/psychological?origin=user", headers=auth).json()["items"]
    ai = client.get("/v1/diaries/psychological?origin=ai", headers=auth).json()["items"]
    assert [d["title"] for d in mine] == ["我的记录"]
    assert len(ai) == 2
    assert all(d["origin"] == "ai" and not d["readonly"] for d in ai)

    moods = {
        m["mood"]
        for m in client.get("/v1/chat/psychological", headers=auth).json()["items"]
    }
    assert {"neutral", "happy", "angry"} <= moods

    bad_origin = client.get("/v1/diaries/psychological?origin=other", headers=auth)
    assert bad_origin.status_code == 400


# ---------- 5. 任务 / 幂等 / 跨日回顾 ----------

def test_tasks_parent_child_idempotency_and_yesterday_report(client: TestClient):
    session = make_session(client)
    auth = headers(session)

    parent = client.post(
        "/v1/tasks",
        json={
            "scope": "physical", "horizon": "long", "title": "坚持运动",
            "due_date": "2026-12-10",
        },
        headers=auth,
    ).json()
    child = client.post(
        "/v1/tasks",
        json={
            "scope": "physical", "horizon": "short", "title": "晚饭后散步 20 分钟",
            "due_date": "2026-12-10", "parent_id": parent["id"],
        },
        headers=auth,
    ).json()
    assert child["parent_id"] == parent["id"]

    today = today_str()
    due_today = client.post(
        "/v1/tasks",
        json={
            "scope": "physical", "horizon": "short", "title": "今日提醒任务",
            "due_date": today,
        },
        headers=auth,
    ).json()
    reminder = client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "task-reminder", "text": "今天做什么"},
        headers=auth,
    ).json()["task_prompts"]
    # 固定夹具日期 2026-12-10 恰好等于运行当天，因此这些任务也属于“今日待处理”。
    assert due_today["id"] in [t["id"] for t in reminder]
    assert all(t["due_date"] == today for t in reminder)

    confirm_body = {
        "event_id": "evt-walk-1", "status": "completed", "confirmed_on": "2026-12-10",
    }
    confirmed = client.post(f"/v1/tasks/{child['id']}/confirm", json=confirm_body, headers=auth)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "completed"
    assert confirmed.json()["confirmed_on"] == "2026-12-10"

    replay = client.post(
        f"/v1/tasks/{child['id']}/confirm",
        json={**confirm_body, "status": "skipped", "confirmed_on": "2026-12-11"},
        headers=auth,
    )
    assert replay.status_code == 200
    assert replay.json() == confirmed.json()
    all_tasks = client.get("/v1/tasks", headers=auth).json()["items"]
    assert [t for t in all_tasks if t["id"] == child["id"]][0]["status"] == "completed"

    # 长期父任务不因子任务完成而自动达成
    remaining = client.get("/v1/tasks", headers=auth).json()["items"]
    assert [t for t in remaining if t["id"] == parent["id"]][0]["status"] == "pending"

    report = client.get(
        "/v1/reports/daily?scope=physical&anchor=2026-12-11", headers=auth
    )
    assert report.status_code == 200
    body = report.json()
    assert body["start_date"] == body["end_date"] == "2026-12-11"
    previous = [t for t in body["previous_tasks"] if t["id"] == child["id"]]
    assert len(previous) == 1
    assert previous[0]["status"] == "completed"
    assert previous[0]["confirmed_on"] == "2026-12-10"

    # 同一 event_id 在另一个账号使用会冲突；跨账号访问对方任务则是 404。
    other = make_session(client, "另一个账号")
    other_auth = headers(other)
    assert client.post(
        f"/v1/tasks/{parent['id']}/confirm", json=confirm_body, headers=other_auth
    ).status_code == 404
    other_task = client.post(
        "/v1/tasks",
        json={
            "scope": "psychological", "horizon": "short", "title": "B 的任务",
            "due_date": "2026-12-10",
        },
        headers=other_auth,
    ).json()
    conflict = client.post(
        f"/v1/tasks/{other_task['id']}/confirm", json=confirm_body, headers=other_auth
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "event_id_conflict"


# ---------- 6. 穿戴 / 报告 / 演示数据 / 空值 ----------

def test_wearables_reports_and_demo_separation(client: TestClient):
    session = make_session(client)
    auth = headers(session)
    imported = client.post(
        "/v1/wearables/import",
        json={
            "records": [
                {
                    "day": "2026-12-11", "metric_key": "sleep_minutes", "value": 480,
                    "unit": "分钟", "source": "wearable", "source_name": "手环A",
                    "external_id": "sleep-1",
                },
                {
                    "day": "2026-12-11", "metric_key": "sleep_minutes", "value": 999,
                    "unit": "分钟", "source": "demo", "source_name": "演示数据",
                },
            ]
        },
        headers=auth,
    )
    assert imported.status_code == 200
    assert imported.json() == {"accepted": 2, "updated": 0, "unchanged": 0}

    repeated = client.post(
        "/v1/wearables/import",
        json={
            "records": [{
                "day": "2026-12-11", "metric_key": "sleep_minutes", "value": 500,
                "unit": "分钟", "source": "wearable", "source_name": "手环A",
                "external_id": "sleep-1",
            }]
        },
        headers=auth,
    ).json()
    assert repeated == {"accepted": 0, "updated": 1, "unchanged": 0}

    daily = client.get(
        "/v1/reports/daily?scope=physical&anchor=2026-12-11", headers=auth
    ).json()
    assert daily["has_demo_data"] is True
    assert [s["id"] for s in daily["sections"]] == ["metrics", "analysis"]
    sleep_row = [r for r in daily["sections"][0]["rows"] if r["label"] == "睡眠时长"][0]
    assert sleep_row["value"] in ("500", "500.0")
    assert sleep_row["source"] == "wearable"
    assert demo_row_value(daily) == "存在演示记录，未计入统计"
    analysis_source = [r for r in daily["sections"][1]["rows"] if r["label"] == "数据来源"][0]
    assert analysis_source["value"] == "手环A"

    monthly = client.get(
        "/v1/reports/monthly?scope=physical&anchor=2026-12-11", headers=auth
    ).json()
    assert [s["id"] for s in monthly["sections"]] == [
        "sleep", "heart_oxygen", "activity", "analysis"
    ]
    assert monthly["start_date"] == "2026-12-01"
    assert monthly["end_date"] == "2026-12-31"

    mood = client.get(
        "/v1/reports/daily?scope=psychological&anchor=2026-12-11", headers=auth
    ).json()
    assert [s["id"] for s in mood["sections"]] == ["wearable_mood", "day_log"]
    mood_rows = {r["label"]: r["value"] for r in mood["sections"][0]["rows"]}
    # 设备没有提供情绪/压力/元气，不能补造
    assert mood_rows["情绪标签"] is None
    assert mood_rows["压力指数"] is None
    assert mood_rows["元气值"] is None

    yearly = client.get(
        "/v1/reports/yearly?scope=psychological&anchor=2026-12-11", headers=auth
    ).json()
    assert [s["id"] for s in yearly["sections"]] == [
        "wearable_mood", "milestones", "people", "books", "hobbies"
    ]
    assert yearly["start_date"] == "2026-01-01"
    assert yearly["end_date"] == "2026-12-31"


def demo_row_value(report: dict) -> str | None:
    for section in report["sections"]:
        for row in section["rows"]:
            if row["label"] == "演示数据":
                return row["value"]
    return None


def test_yearly_categories_from_confirmed_diaries(client: TestClient):
    session = make_session(client)
    auth = headers(session)
    for tag, title in (
        ("milestone", "搬到新城市"),
        ("people", "认识一位朋友"),
        ("book", "读完一本书"),
        ("hobby", "开始跑步"),
    ):
        response = client.post(
            "/v1/diaries/psychological",
            json={
                "title": title, "body": f"记录：{title}", "day": "2026-06-01",
                "archive_tag": tag,
            },
            headers=auth,
        )
        assert response.status_code == 200
    report = client.get(
        "/v1/reports/yearly?scope=psychological&anchor=2026-12-11", headers=auth
    ).json()
    by_id = {s["id"]: s for s in report["sections"]}
    assert by_id["milestones"]["rows"][0]["value"] == "记录：搬到新城市"
    assert by_id["people"]["rows"][0]["label"] == "认识一位朋友"
    assert by_id["books"]["rows"][0]["label"] == "读完一本书"
    assert by_id["hobbies"]["rows"][0]["label"] == "开始跑步"


# ---------- 7. 账号隔离 ----------

def test_account_isolation(client: TestClient):
    a = make_session(client, "账号A")
    b = make_session(client, "账号B")
    auth_a, auth_b = headers(a), headers(b)

    diary = client.post(
        "/v1/diaries/psychological",
        json={"title": "私密日记", "body": "不可给 B 看", "day": "2026-12-10"},
        headers=auth_a,
    ).json()
    task = client.post(
        "/v1/tasks",
        json={
            "scope": "physical", "horizon": "short", "title": "A 的任务",
            "due_date": "2026-12-10",
        },
        headers=auth_a,
    ).json()
    client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "a-only", "text": "A 的聊天"},
        headers=auth_a,
    )

    assert client.get("/v1/diaries/psychological", headers=auth_b).json()["items"] == []
    assert client.get("/v1/tasks", headers=auth_b).json()["items"] == []
    assert client.get("/v1/chat/physical", headers=auth_b).json()["items"] == []
    assert client.patch(
        f"/v1/diaries/{diary['id']}", json={"title": "篡改"}, headers=auth_b
    ).status_code == 404
    assert client.post(
        f"/v1/tasks/{task['id']}/confirm",
        json={
            "event_id": "b-evt", "status": "completed", "confirmed_on": "2026-12-10",
        },
        headers=auth_b,
    ).status_code == 404
    assert client.get(
        "/v1/reports/daily?scope=physical&anchor=2026-12-10", headers=auth_b
    ).json()["tasks"] == []


# ---------- 8. 无模型降级 ----------

def test_no_model_fallback(client: TestClient, monkeypatch):
    session = make_session(client)
    auth = headers(session)
    monkeypatch.setenv("MORI_COMPANION_URL", "http://127.0.0.1:9")

    turn = client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "fallback-1", "text": "你好"},
        headers=auth,
    )
    assert turn.status_code == 200
    assert turn.json()["mode_used"] == "mock"
    assert "降级" in (turn.json()["notice"] or "")

    probe = client.post("/v1/companions/physical/model/test", headers=auth)
    assert probe.status_code == 200
    assert probe.json()["model_status"] == "offline"
    assert "个人信息" in probe.json()["message"]


def test_model_key_required_degrades_without_network(client: TestClient, monkeypatch):
    session = make_session(client)
    auth = headers(session)
    client.put(
        "/v1/companions/physical/model",
        json={"provider_id": "server_configured", "model": "real", "api_key": "k"},
        headers=auth,
    )
    # 模拟重启：进程内密钥丢失
    from app import store as store_module

    store_module._MEMORY_SECRETS.clear()
    monkeypatch.setenv("MORI_COMPANION_URL", "http://127.0.0.1:9")
    turn = client.post(
        "/v1/chat/physical/turn",
        json={"request_id": "no-key", "text": "你好"},
        headers=auth,
    )
    assert turn.status_code == 200
    assert turn.json()["mode_used"] == "mock"
    assert "重填" in (turn.json()["notice"] or "")


# ---------- 9. 话题 / 小家 / 空字段 ----------

def test_topics_room_and_empty_fields(client: TestClient):
    session = make_session(client, "")
    auth = headers(session)
    assert session["display_name"] == "演示用户"

    topics = client.get("/v1/topics", headers=auth).json()["items"]
    assert topics
    assert all(t["demo"] is True for t in topics)

    room = client.put(
        "/v1/room",
        json={"physical_outfit": "运动服", "psychological_outfit": "暖色外套"},
        headers=auth,
    )
    assert room.status_code == 200
    assert client.get("/v1/room", headers=auth).json() == {
        "physical_outfit": "运动服", "psychological_outfit": "暖色外套"
    }

    empty_import = client.post("/v1/wearables/import", json={"records": []}, headers=auth)
    assert empty_import.json() == {"accepted": 0, "updated": 0, "unchanged": 0}

    empty_chat = client.post(
        "/v1/chat/physical/turn", json={"request_id": "empty", "text": ""}, headers=auth
    )
    assert empty_chat.status_code == 400
    assert empty_chat.json()["error"]["code"] == "empty_input"

    empty_book = client.get("/v1/companions/psychological/book", headers=auth).json()
    assert empty_book["role"] == "psychological"
    assert empty_book["status"] == "empty"
    assert empty_book["chapters"] == []

    invalid_day = client.post(
        "/v1/diaries/physical",
        json={"title": "x", "body": "y", "day": "12/11/2026"},
        headers=auth,
    )
    assert invalid_day.status_code == 400
    assert invalid_day.json()["error"]["code"] == "invalid_date"
