"""第九轮分工 01：首次问答与心理第一章编辑保存（R9-01）。

- 结构化字段按公共合同提交，未答项留空。
- 首章草稿由本人编辑后经 PATCH 保存，留白保留留白。
- 重开/重新拉取读到编辑稿；草稿与已确认可区分。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import store
from app.main import app

API_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "mori.sqlite3"))
    monkeypatch.delenv("MORI_COMPANION_URL", raising=False)
    monkeypatch.delenv("MORI_COMPANION_DEFAULT_PROVIDER", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    store.init_db()
    with TestClient(app) as c:
        yield c


def make_session(client: TestClient) -> dict:
    r = client.post("/v1/session", json={"display_name": "首章用户"})
    assert r.status_code == 200, r.text
    return r.json()


def h(s: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {s['token']}"}


def test_onboarding_fields_submitted_and_unanswered_left_blank(client):
    s = make_session(client)
    r = client.post("/v1/onboarding", json={
        "mood": "开心", "interests": ["阅读"], "research_topics": ["人工智能"],
        "emotional_pressure": "低", "health_profile": {"height_cm": 170, "favorite_sports": ["散步"]},
    }, headers=h(s))
    assert r.status_code == 200, r.text
    profile = store.get_onboarding(s["user_id"])
    assert profile["mood"] == "开心"
    assert "阅读" in profile["interests"]
    assert "人工智能" in profile["research_topics"]
    assert profile["financial_pressure"] in (None, ""), "未答项留空"
    health = profile["health_profile"]
    assert health["height_cm"] == 170
    assert health["weight_kg"] in (None, ""), "未答项留空"


def test_first_chapter_edit_saved_and_read_back(client):
    s = make_session(client)
    onboard = client.post("/v1/onboarding", json={"mood": "平静"}, headers=h(s)).json()
    draft = onboard["draft"]
    assert draft["kind"] == "psychological" and draft["readonly"] is False

    edited = "这是我编辑后的第一章正文，重开后仍应读到。"
    patched = client.patch(f"/v1/diaries/{draft['id']}", json={
        "body": edited, "status": "confirmed",
    }, headers=h(s))
    assert patched.status_code == 200, patched.text
    assert patched.json()["body"] == edited
    assert patched.json()["status"] == "confirmed"

    # 重新拉取读到编辑稿
    items = client.get("/v1/diaries/psychological", headers=h(s)).json()["items"]
    match = [d for d in items if d["id"] == draft["id"]]
    assert match and match[0]["body"] == edited


def test_first_chapter_blank_stays_blank(client):
    s = make_session(client)
    draft = client.post("/v1/onboarding", json={"mood": "平静"}, headers=h(s)).json()["draft"]
    patched = client.patch(f"/v1/diaries/{draft['id']}", json={"body": ""}, headers=h(s))
    assert patched.status_code == 200, patched.text
    assert patched.json()["body"] == "", "留白保留留白，不回填默认稿"
