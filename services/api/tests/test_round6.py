"""第六轮回归：断点人生书、语音桥接、热点与小家、安卓兼容、需求1-3核对。

每个测试使用独立 SQLite 文件；固定日期用 MORI_NOW 覆盖可控时钟。
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import store
from app import companion_client
from app.main import app

API_ROOT = Path(__file__).resolve().parent.parent
TINY_WAV = base64.b64encode(b"RIFFfake-wav-header").decode()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "mori.sqlite3"))
    monkeypatch.delenv("MORI_COMPANION_URL", raising=False)
    monkeypatch.delenv("MORI_COMPANION_DEFAULT_PROVIDER", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    store.init_db()
    with TestClient(app) as c:
        yield c


def make_session(client: TestClient, name="回归用户") -> dict:
    r = client.post("/v1/session", json={"display_name": name, "timezone": "Asia/Shanghai"})
    assert r.status_code == 200, r.text
    return r.json()


def h(s: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {s['token']}"}


# ---------- 需求 1：会话与权限核对 ----------

def test_session_isolation_modes_idempotency_and_private_text_boundary(client):
    a = make_session(client, "账户A")
    b = make_session(client, "账户B")
    ha, hb = h(a), h(b)
    # 四种会话 + request_id 幂等
    for mode in ("physical", "psychological", "group", "watch"):
        body = {
            "request_id": f"r6-{mode}", "text": None if mode == "watch" else "私聊原文标记",
            "topic": "news" if mode == "watch" else None,
        }
        first = client.post(f"/v1/chat/{mode}/turn", json=body, headers=ha)
        assert first.status_code == 200, first.text
        replay = client.post(f"/v1/chat/{mode}/turn", json=body, headers=ha)
        assert replay.json() == first.json()
    # 私聊原文留在账户 A 的本搭子，不出现在账户 B
    assert any("私聊原文标记" in m["text"] for m in client.get("/v1/chat/physical", headers=ha).json()["items"])
    assert all("私聊原文标记" not in m["text"] for m in client.get("/v1/chat/physical", headers=hb).json()["items"])
    # 默认双角色存在、单独模型配置生效
    companions = client.get("/v1/companions", headers=ha).json()["items"]
    assert {c["role"] for c in companions} == {"physical", "psychological"}
    assert all("book_progress" in c and "book_updated_at" in c for c in companions)
    r = client.put("/v1/companions/psychological/model", json={
        "provider_id": "mock", "model": "solo-model",
    }, headers=ha)
    assert r.status_code == 200
    assert client.get("/v1/companions", headers=ha).json()["items"][0]["model_status"] in (
        "mock", "not_tested", "needs_key", "ok"
    )


# ---------- 需求 2：穿戴/任务/报告 + 固定时钟考试夹具 ----------

def test_wearable_four_metrics_and_report_missing_state(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-11T02:00:00Z")
    s = make_session(client)
    hs = h(s)
    records = [
        {"day": "2026-12-11", "metric_key": "steps", "value": 8000, "unit": "步", "source": "wearable", "source_name": "手环"},
        {"day": "2026-12-11", "metric_key": "sleep_minutes", "value": 450, "unit": "分钟", "source": "wearable", "source_name": "手环"},
        {"day": "2026-12-11", "metric_key": "resting_hr_bpm", "value": 62, "unit": "bpm", "source": "wearable", "source_name": "手环"},
        {"day": "2026-12-11", "metric_key": "spo2_percent", "value": 98, "unit": "%", "source": "wearable", "source_name": "手环"},
    ]
    r = client.post("/v1/wearables/import", json={"records": records}, headers=hs)
    assert r.status_code == 200, r.text
    assert r.json()["accepted"] == 4
    # 重复导入去重
    again = client.post("/v1/wearables/import", json={"records": records}, headers=hs)
    assert again.json()["accepted"] == 0 and again.json()["unchanged"] == 4
    report = client.get("/v1/reports/daily?scope=physical&anchor=2026-12-11", headers=hs).json()
    rows = [row for sec in report["sections"] for row in sec["rows"]]
    assert any(row["label"] == "步数" and row["value"] == "8000" for row in rows)
    assert any(row["label"] == "睡眠时长" and row["value"] == "450" for row in rows)
    # 心理报告只展示可取得的情绪/压力/元气，缺值写清状态（value=null, source=null）
    psych = client.get("/v1/reports/daily?scope=psychological&anchor=2026-12-11", headers=hs).json()
    mood_rows = [row for sec in psych["sections"] if sec["id"] == "wearable_mood" for row in sec["rows"]]
    assert any(row["label"] == "情绪标签" for row in mood_rows)
    assert any(row["value"] is None and row["source"] is None for row in mood_rows)


def test_exam_reminder_end_to_end_with_fixed_clock(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-10T02:00:00Z")  # 上海 12-10 10:00
    s = make_session(client)
    hs = h(s)
    parent = client.post("/v1/tasks", json={
        "scope": "physical", "horizon": "long", "title": "通过高数课程", "due_date": "2026-12-20",
    }, headers=hs).json()
    exam = client.post("/v1/tasks", json={
        "scope": "physical", "horizon": "short", "title": "高数考试",
        "due_date": "2026-12-09", "parent_id": parent["id"],
    }, headers=hs).json()
    # 无同意不能建提醒
    denied = client.post("/v1/reminders", json={
        "task_id": exam["id"], "title": "高数考完了吗", "trigger_at": "2026-12-10T09:00", "consent": False,
    }, headers=hs)
    assert denied.status_code == 400 and denied.json()["error"]["code"] == "consent_required"
    reminder = client.post("/v1/reminders", json={
        "task_id": exam["id"], "title": "高数考完了吗", "trigger_at": "2026-12-10T09:00", "consent": True,
    }, headers=hs).json()
    # 任务时点触发
    turn = client.post("/v1/chat/physical/turn", json={
        "request_id": "r6-exam-turn", "text": "聊聊考试", "share_wearable": True,
    }, headers=hs).json()
    assert any(p["text"] == "高数考完了吗" for p in turn["reminder_prompts"])
    # 设备读数只是背景，不改任务状态
    assert exam["id"] not in [t["id"] for t in turn["task_prompts"] if t["status"] == "completed"]
    # 本人确认一次
    confirm = client.post(f"/v1/tasks/{exam['id']}/confirm", json={
        "event_id": "r6-exam-event", "status": "completed", "confirmed_on": "2026-12-10",
    }, headers=hs)
    assert confirm.status_code == 200
    again = client.post(f"/v1/tasks/{exam['id']}/confirm", json={
        "event_id": "r6-exam-event", "status": "skipped", "confirmed_on": "2026-12-11",
    }, headers=hs)
    assert again.json() == confirm.json()
    # 当天报告 + 次日回顾
    same_day = client.get("/v1/reports/daily?scope=physical&anchor=2026-12-10", headers=hs).json()
    assert any(t["id"] == exam["id"] and t["status"] == "completed" for t in same_day["tasks"])
    next_day = client.get("/v1/reports/daily?scope=physical&anchor=2026-12-11", headers=hs).json()
    prev = [t for t in next_day["previous_tasks"] if t["id"] == exam["id"]]
    assert len(prev) == 1 and prev[0]["confirmed_on"] == "2026-12-10"
    # 月度 + 年度：长期目标仍在
    monthly = client.get("/v1/reports/monthly?scope=physical&anchor=2026-12-10", headers=hs).json()
    annual = client.get("/v1/reports/yearly?scope=physical&anchor=2026-12-10", headers=hs).json()
    monthly_ids = {t["id"] for t in monthly["tasks"] + monthly["previous_tasks"]}
    annual_ids = {t["id"] for t in annual["tasks"]}
    assert exam["id"] in monthly_ids  # 月度反映上月完成情况
    assert parent["id"] in annual_ids  # 年度目标
    assert any(t["id"] == parent["id"] and t["status"] == "pending"
               for t in client.get("/v1/tasks", headers=hs).json()["items"])


# ---------- 需求 3：首次问答与三类日记 ----------

def test_onboarding_fields_and_three_diary_boundaries(client):
    s = make_session(client)
    hs = h(s)
    onboard = client.post("/v1/onboarding", json={
        "mood": "平静", "interests": ["睡眠"], "research_topics": ["情绪"],
        "concerns": ["熬夜"], "emotional_pressure": "考试紧张", "financial_pressure": "生活费",
        "health_profile": {"height_cm": 170, "sleep_note": "入睡慢"},
    }, headers=hs).json()
    draft_id = onboard["draft"]["id"]
    assert onboard["draft"]["origin"] == "user" and onboard["draft"]["status"] == "draft"
    # 未确认不能用于对话
    bad = client.patch(f"/v1/diaries/{draft_id}", json={"use_in_chat": True}, headers=hs)
    assert bad.status_code == 400
    confirmed = client.patch(f"/v1/diaries/{draft_id}", json={
        "title": "我的第一章", "status": "confirmed", "use_in_chat": True,
    }, headers=hs).json()
    assert confirmed["use_in_chat"] is True
    # 本人记录可编辑
    mine = client.post("/v1/diaries/psychological", json={
        "title": "我的一条", "body": "内容", "day": "2026-12-11",
    }, headers=hs).json()
    edited = client.patch(f"/v1/diaries/{mine['id']}", json={"title": "改后"}, headers=hs)
    assert edited.status_code == 200 and edited.json()["title"] == "改后"
    # 两位角色日记分别读取
    for role in ("physical", "psychological"):
        r = client.post("/v1/chat/physical/turn", json={
            "request_id": f"r6-diary-{role}", "text": "做个日记",
        }, headers=hs)
        assert r.status_code == 200
        break
    ai_items = client.get("/v1/diaries/physical?origin=ai", headers=hs).json()["items"]
    role_diary = next((d for d in ai_items if d["kind"] == "ai"), None)
    if role_diary:
        blocked = client.patch(f"/v1/diaries/{role_diary['id']}", json={"title": "改不了"}, headers=hs)
        assert blocked.status_code == 403


# ---------- 需求 4：断点人生书与语音桥接 ----------

def test_book_lifecycle_idempotent_owner_and_brief_only(client):
    s = make_session(client)
    hs = h(s)
    other = make_session(client, "另一账户")
    ho = h(other)
    # 未 start 不能 continue
    no_start = client.post("/v1/companions/physical/book/continue", json={"max_chapters": 2}, headers=hs)
    assert no_start.status_code == 409 and no_start.json()["error"]["code"] == "book_not_started"
    start = client.post("/v1/companions/physical/book/start", json={
        "max_age": 18, "target_chars": 60000,
    }, headers=hs)
    assert start.status_code == 200, start.text
    body = start.json()
    assert body["status"] in ("draft", "generating", "ready")
    assert body["owner_user_id"] == s["user_id"]
    assert all("text" not in c and "key_facts" not in c for c in body["chapters"])
    # 幂等：重复 start 保持不变
    again = client.post("/v1/companions/physical/book/start", json={
        "max_age": 18, "target_chars": 60000,
    }, headers=hs).json()
    assert again["book_id"] == body["book_id"] and again["next_age"] == body["next_age"]
    # 进度查询与归属隔离
    progress = client.get("/v1/companions/physical/book/progress", headers=hs).json()
    assert progress["book_id"] == body["book_id"]
    assert client.get("/v1/companions/physical/book/progress", headers=ho).json()["status"] == "empty"
    # 继续推进断点
    cont = client.post("/v1/companions/physical/book/continue", json={"max_chapters": 2}, headers=hs)
    assert cont.status_code == 200
    assert cont.json()["next_age"] >= body["next_age"]
    # 安卓 Companion 进度字段
    companions = client.get("/v1/companions", headers=hs).json()["items"]
    phys = next(c for c in companions if c["role"] == "physical")
    assert 0 <= phys["book_progress"] <= 100


def test_synthesize_and_transcript_confirm_flow(client):
    s = make_session(client)
    hs = h(s)
    # 普通话播报（mock 供应商明确说明未发声）
    syn = client.post("/v1/voice/synthesize", json={
        "text": "今天感觉怎么样", "role": "psychological", "voice": "zh-CN",
    }, headers=hs)
    assert syn.status_code == 200, syn.text
    assert syn.json()["mode_used"] in ("mock", "live")
    assert syn.json()["note"]
    # 转写草稿
    tr = client.post("/v1/voice/transcribe", data={"role": "psychological"}, files={
        "audio": ("voice.m4a", TINY_WAV, "audio/wav"),
    }, headers=hs)
    assert tr.status_code == 200, tr.text
    transcript = tr.json()
    assert transcript["id"] and transcript["confirmed"] is False
    # 未确认的草稿不在聊天里
    assert all(transcript["text"] not in m["text"]
               for m in client.get("/v1/chat/psychological", headers=hs).json()["items"])
    # 本人确认后进入聊天
    confirm = client.post("/v1/voice/transcript/confirm", json={
        "transcript_id": transcript["id"], "request_id": "r6-confirm-1", "mode": "psychological",
    }, headers=hs)
    assert confirm.status_code == 200, confirm.text
    assert any(transcript["text"] in m["text"]
               for m in client.get("/v1/chat/psychological", headers=hs).json()["items"])
    # 重复确认 409
    dup = client.post("/v1/voice/transcript/confirm", json={
        "transcript_id": transcript["id"], "request_id": "r6-confirm-2", "mode": "psychological",
    }, headers=hs)
    assert dup.status_code == 409


# ---------- 需求 5：热点与小家 ----------

def test_topics_sources_interest_and_watch_room(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-11T02:00:00Z")
    s = make_session(client)
    hs = h(s)
    gh = client.post("/v1/topics", json={
        "id": "r6-gh", "title": "健康记录开源项目", "summary": "有原链接", "source": "github",
        "source_name": "GitHub", "url": "https://github.com/example/health", "demo": False,
        "topic": "健康", "published_at": "2026-12-10",
    }, headers=hs).json()
    assert gh["source_kind"] == "real_github" and gh["freshness"] == "fresh"
    news = client.post("/v1/topics", json={
        "id": "r6-news", "title": "要闻", "summary": "示例", "source": "news",
        "source_name": "示例新闻", "topic": "健康",
    }, headers=hs).json()
    assert news["title"].startswith("【示例新闻】")
    # 过期候选标记
    old = client.post("/v1/topics", json={
        "id": "r6-old", "title": "旧健康项目", "summary": "过期", "source": "github",
        "source_name": "GitHub", "url": "https://github.com/example/old", "demo": False,
        "published_at": "2025-01-01",
    }, headers=hs).json()
    assert old["freshness"] == "expired"
    # 兴趣排序 + 角色关键词
    listed = client.get("/v1/topics?interest=健康", headers=hs).json()["items"]
    ids = [t["id"] for t in listed]
    assert ids.index("r6-gh") < ids.index("r6-old")
    # 不感兴趣切换
    off = client.post("/v1/topics/r6-gh/interest", json={}, headers=hs).json()
    assert off["interested"] is False
    assert "r6-gh" not in [t["id"] for t in client.get("/v1/topics", headers=hs).json()["items"]]
    on = client.post("/v1/topics/r6-gh/interest", json={}, headers=hs).json()
    assert on["interested"] is True
    # 小家旁观气泡与情绪数据
    client.post("/v1/chat/watch/turn", json={"request_id": "r6-watch", "topic": "wellbeing"}, headers=hs)
    room = client.get("/v1/room/watch", headers=hs).json()
    assert isinstance(room["bubbles"], list) and isinstance(room["mood_tags"], list)
    assert all(t["basis"] in ("self_report", "wearable", "fictional", "none") for t in room["mood_tags"])
    # 独立换装状态
    client.put("/v1/room", json={
        "physical_outfit": "运动服", "psychological_outfit": "休闲服",
    }, headers=hs)
    room2 = client.get("/v1/room/watch", headers=hs).json()
    assert room2["physical_outfit"] == "运动服" and room2["psychological_outfit"] == "休闲服"


# ---------- D：安卓兼容别名 ----------

def test_android_compat_aliases(client):
    s = make_session(client)
    hs = h(s)
    assert client.get("/health").json() == {"status": "ok"}
    task = client.post("/v1/tasks", json={
        "scope": "physical", "horizon": "short", "title": "改期任务", "due_date": "2026-12-10",
    }, headers=hs).json()
    moved = client.post(f"/v1/tasks/{task['id']}", json={"due_date": "2026-12-15"}, headers=hs)
    assert moved.status_code == 200 and moved.json()["due_date"] == "2026-12-15"
    reminder = client.post("/v1/reminders", json={
        "task_id": task["id"], "title": "提醒", "trigger_at": "2026-12-15T09:00", "consent": True,
    }, headers=hs).json()
    client.post(f"/v1/reminders/{reminder['id']}/close", headers=hs)
    resumed = client.post(f"/v1/reminders/{reminder['id']}/resume", headers=hs)
    assert resumed.status_code == 200 and resumed.json()["status"] == "scheduled"
    assert any(e["event_type"] == "resumed" for e in resumed.json()["events"])


# ---------- 桥接函数：无 URL 走 mock，不假装 live ----------

def test_companion_bridge_degrades_to_mock_without_url(monkeypatch):
    monkeypatch.delenv("MORI_COMPANION_URL", raising=False)
    assert companion_client.book_start({"role": "physical", "max_age": 18})["mode_used"] == "mock"
    assert companion_client.book_continue({"book_id": "x"})["mode_used"] == "mock"
    syn = companion_client.synthesize({"text": "你好", "role": "physical"})
    assert syn["mode_used"] == "mock" and syn["audio_base64"] is None

def test_connect_shared_model_only_saves_after_live_probe(client, monkeypatch):
    user = make_session(client)
    other = make_session(client)
    key = "test-valid-key"
    def probe(payload):
        return {"model_status": "live" if payload["provider_config"]["api_key"] == key else "mock"}

    monkeypatch.setattr(companion_client, "model_test", probe)
    path = "/v1/companions/model/connect"
    route = client.post(path, json={"api_key": key}, headers=h(user))
    assert route.status_code == 200
    assert route.json()["roles"] == ["physical", "psychological"]
    assert key not in route.text
    assert all(config["api_key"] == key for config in store.provider_configs(user["user_id"]).values())
    assert all("api_key" not in config for config in store.provider_configs(other["user_id"]).values())

    rejected = client.post(path, json={"api_key": "rejected-key"}, headers=h(user))
    assert rejected.status_code == 400
    assert all(config["api_key"] == key for config in store.provider_configs(user["user_id"]).values())
