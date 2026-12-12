"""第 02 轮后续修复回归：可交付工程、版本证据、路由统一、归属与媒体桥接。

每个测试使用独立 SQLite 文件；需要固定日期的用例用 MORI_NOW 覆盖可控时钟。
"""

from __future__ import annotations

import base64
import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import COMPANION_SERVICE_PROVIDER, COMPANION_SERVICE_VERSION, ROUND, __version__, store
from app.main import app

API_ROOT = Path(__file__).resolve().parent.parent
TINY_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
)
TINY_WAV = base64.b64encode(b"RIFFfake-wav-header").decode()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "mori.sqlite3"))
    monkeypatch.delenv("MORI_COMPANION_URL", raising=False)
    store.init_db()
    with TestClient(app) as test_client:
        yield test_client


def make_session(client: TestClient, timezone: str = "Asia/Shanghai") -> dict:
    response = client.post("/v1/session", json={"display_name": "回归用户", "timezone": timezone})
    assert response.status_code == 200, response.text
    return response.json()


def h(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


# ---------- 1. 回放自包含：不依赖 app 包即可导入 ----------

def test_replay_is_self_contained(tmp_path):
    """模拟干净环境：cwd 不在 services/api，且 Python 路径里没有 app 包。"""
    script = (
        "import sys, os\n"
        "sys.path.insert(0, r'%s')\n" % str(API_ROOT).replace("'", "\\'")
        + "import replay\n"
        + "print(replay.ROUND, replay.SCRIPT_VERSION, replay.COMPANION_SERVICE_VERSION)\n"
    )
    import subprocess
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=str(tmp_path),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    assert result.returncode == 0, result.stdout
    # 自包含性才是本用例的目的：版本常量随轮次升级，只校验三段完整输出。
    parts = result.stdout.strip().split()
    assert len(parts) == 3 and parts[2] == "0.2.0"


# ---------- 2. 版本证据 ----------

def test_version_exposes_companion_metadata(client: TestClient):
    body = client.get("/v1/version").json()
    assert body["version"] == __version__
    assert body["round"] == ROUND
    assert body["companion_version"] == COMPANION_SERVICE_VERSION
    assert body["companion_provider"] == COMPANION_SERVICE_PROVIDER
    assert body["companion_port"]
    assert body["verified_date"]
    assert body["source"] == "services/api/app"


# ---------- 3. 记忆列表与 /v1/memories 统一 ----------

def test_memories_routes_unified(client: TestClient):
    s = make_session(client)
    # 空记忆列表：复数与单数路径返回一致。
    plural = client.get("/v1/memories", headers=h(s))
    singular = client.get("/v1/memory", headers=h(s))
    assert plural.status_code == singular.status_code == 200
    assert plural.json() == singular.json() == []

    client.post("/v1/diaries/physical", json={
        "title": "我的身体记录", "body": "今天散步", "day": "2026-12-10",
    }, headers=h(s))
    items = client.get("/v1/memories", headers=h(s)).json()
    assert any(i["kind"] == "diary" and i["ref_id"] for i in items)

    # 删除走复数路径，回收/恢复同样可用复数路径。
    # 用 chat 记忆验证“无需重新授权即可恢复”（diary/summary 恢复需授权复核，见 round1）。
    turn = client.post("/v1/chat/physical/turn", json={
        "request_id": "mem-turn", "text": "记一句话",
    }, headers=h(s))
    assert turn.status_code == 200
    deleted = client.request("DELETE", "/v1/memories", json={
        "kind": "chat", "ref_id": "physical", "label": "physical 会话",
    }, headers=h(s))
    assert deleted.status_code == 200
    recycle = client.get("/v1/memories/recycle", headers=h(s)).json()
    assert any(r["id"] == deleted.json()["id"] for r in recycle["items"])
    restore = client.post(
        f"/v1/memories/recycle/{deleted.json()['id']}/restore", json={}, headers=h(s)
    )
    assert restore.json()["state"] == "restored"
    assert client.post("/v1/memories/purge", headers=h(s)).status_code == 200


# ---------- 4. 人生书归属绑定与持久化校验 ----------

def test_book_owner_binding_and_persistence(client: TestClient):
    s = make_session(client)
    created = client.post("/v1/companions/physical/book", json={"max_age": 20}, headers=h(s))
    assert created.status_code == 200
    body = created.json()
    assert body["status"] == "ready"
    assert body["owner_user_id"] == s["user_id"]
    assert body["chapters"][0]["age"] == 1 and body["chapters"][-1]["age"] == 20
    assert body["model_version"] and body["provider"] and body["verified_date"]

    # 重新读取是持久化的，且归属一致。
    reread = client.get("/v1/companions/physical/book", headers=h(s)).json()
    assert reread["chapters"] == body["chapters"]
    assert reread["owner_user_id"] == s["user_id"]

    # 另一账户看不到这本书（按 user_id 隔离）。
    other = make_session(client, "另一账户")
    other_book = client.get("/v1/companions/physical/book", headers=h(other)).json()
    assert other_book["status"] == "empty"

    # 另一搭子角色没有这本书（按 role 隔离）。
    other_role = client.get("/v1/companions/psychological/book", headers=h(s)).json()
    assert other_role["status"] == "empty"


# ---------- 5. 录音 / 图片入口桥接 ----------

def test_audio_and_image_bridge(client: TestClient, monkeypatch):
    s = make_session(client)
    # 录音入口：合法音频可发起一轮，且消息描述不落原始音频。
    turn = client.post("/v1/chat/physical/turn", json={
        "request_id": "audio-turn", "audio_base64": TINY_WAV, "audio_mime": "audio/wav",
    }, headers=h(s))
    assert turn.status_code == 200, turn.text
    assert any("录音" in m["text"] for m in turn.json()["messages"])

    # 非法音频被拒。
    bad = client.post("/v1/chat/physical/turn", json={
        "request_id": "audio-bad", "audio_base64": TINY_WAV, "audio_mime": "audio/bad",
    }, headers=h(s))
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_audio"

    # 图片入口仍可用（回归）。
    image = client.post("/v1/chat/physical/turn", json={
        "request_id": "img-turn", "image_base64": TINY_PNG, "image_mime": "image/png",
    }, headers=h(s))
    assert image.status_code == 200


# ---------- 6. 话题来源可区分 ----------

def test_topic_source_kinds(client: TestClient):
    s = make_session(client)
    gh = client.post("/v1/topics", json={
        "id": "gh-real", "title": "真实项目", "summary": "候选", "source": "github",
        "source_name": "GitHub", "url": "https://github.com/example/health",
    }, headers=h(s)).json()
    assert gh["source_kind"] == "real_github"
    assert gh["url"] == "https://github.com/example/health"

    news = client.post("/v1/topics", json={
        "id": "news-ex", "title": "要闻", "summary": "示例", "source": "news", "source_name": "示例新闻",
    }, headers=h(s)).json()
    assert news["source_kind"] == "example"
    assert news["title"].startswith("【示例新闻】")

    items = {i["id"]: i for i in client.get("/v1/topics", headers=h(s)).json()["items"]}
    assert items["gh-real"]["source_kind"] == "real_github"
    assert items["news-ex"]["source_kind"] == "example"


# ---------- 7. 端到端：高数考完了吗 → 本人确认 → 当天与次日报告 ----------

def test_exam_reminder_confirm_and_two_day_reports(client: TestClient, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-10T02:00:00Z")  # 上海 12-10 10:00
    s = make_session(client)
    parent = client.post("/v1/tasks", json={
        "scope": "physical", "horizon": "long", "title": "通过高数课程", "due_date": "2026-12-20",
    }, headers=h(s)).json()
    exam = client.post("/v1/tasks", json={
        "scope": "physical", "horizon": "short", "title": "高数考试",
        "due_date": "2026-12-10", "parent_id": parent["id"],
    }, headers=h(s)).json()
    client.post("/v1/reminders", json={
        "task_id": exam["id"], "title": "高数考完了吗",
        "trigger_at": "2026-12-10T09:00", "consent": True, "frequency": "once",
    }, headers=h(s))

    # 任务时点触发提示。
    turn = client.post("/v1/chat/physical/turn", json={
        "request_id": "exam-trigger", "text": "今天聊聊考试",
    }, headers=h(s)).json()
    assert any(p["text"] == "高数考完了吗" for p in turn["reminder_prompts"])

    # 只有本人显式确认才完成。
    confirmed = client.post(f"/v1/tasks/{exam['id']}/confirm", json={
        "event_id": "exam-confirm-1", "status": "completed", "confirmed_on": "2026-12-10",
    }, headers=h(s))
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "completed"
    replay = client.post(f"/v1/tasks/{exam['id']}/confirm", json={
        "event_id": "exam-confirm-1", "status": "skipped", "confirmed_on": "2026-12-11",
    }, headers=h(s))
    assert replay.json() == confirmed.json()

    # 当天报告含已完成任务；次日报告在 previous_tasks 看到它，确认日仍是 12-10。
    same_day = client.get("/v1/reports/daily?scope=physical&anchor=2026-12-10", headers=h(s)).json()
    assert any(t["id"] == exam["id"] and t["status"] == "completed" for t in same_day["tasks"])
    next_day = client.get("/v1/reports/daily?scope=physical&anchor=2026-12-11", headers=h(s)).json()
    prev = [t for t in next_day["previous_tasks"] if t["id"] == exam["id"]]
    assert len(prev) == 1 and prev[0]["confirmed_on"] == "2026-12-10"

    # 长期目标仍待处理。
    tasks = client.get("/v1/tasks", headers=h(s)).json()["items"]
    assert any(t["id"] == parent["id"] and t["status"] == "pending" for t in tasks)


# ---------- 8. 六种报告周期与 section ID ----------

def test_six_reports(client: TestClient):
    s = make_session(client)
    for scope in ("physical", "psychological"):
        for period in ("daily", "monthly", "yearly"):
            body = client.get(f"/v1/reports/{period}?scope={scope}&anchor=2026-12-11", headers=h(s)).json()
            assert body["period"] == period and body["scope"] == scope
            assert body["generated_at"] and "coverage" in body
            assert body["sections"]
