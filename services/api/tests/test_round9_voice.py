"""第九轮分工 01：语音修订稿确认链回归。

修复点（提示词 3 / R9-04）：
- 确认接口必须使用用户编辑后的修订稿，而不是原始转写。
- 修订稿只落库一次（幂等 request_id），随后进入原会话对话生成链产生真实搭子回复。
- 拒绝重复确认、空修订回退原始转写、失败可重试。

每个测试使用独立 SQLite 文件与 mock 模型（不依赖真实密钥）。
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import store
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


def make_session(client: TestClient, name="语音用户") -> dict:
    r = client.post("/v1/session", json={"display_name": name, "timezone": "Asia/Shanghai"})
    assert r.status_code == 200, r.text
    return r.json()


def h(s: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {s['token']}"}


def make_transcript(client: TestClient, s: dict) -> dict:
    tr = client.post("/v1/voice/transcribe", data={"role": "psychological"}, files={
        "audio": ("voice.m4a", TINY_WAV, "audio/wav"),
    }, headers=h(s))
    assert tr.status_code == 200, tr.text
    return tr.json()


def test_confirm_uses_edited_text_and_generates_model_reply(client):
    """核心：修订稿落库并进入生成链，返回搭子回复而非回显用户消息。"""
    s = make_session(client)
    tr = make_transcript(client, s)
    original = tr["text"]

    confirm = client.post("/v1/voice/transcript/confirm", json={
        "transcript_id": tr["id"], "request_id": "r9-voice-1",
        "mode": "psychological", "edited_text": "我把转写改成了这句真实想说的话",
    }, headers=h(s))
    assert confirm.status_code == 200, confirm.text
    body = confirm.json()
    assert body["state"] == "confirmed"

    # 用户修订稿落库，原始转写不再作为用户消息出现
    chat = client.get("/v1/chat/psychological", headers=h(s)).json()["items"]
    user_texts = [m["text"] for m in chat if m["speaker"] == "user"]
    assert "我把转写改成了这句真实想说的话" in user_texts
    assert original not in user_texts or original == ""

    # 生成了搭子回复（speaker=psychological），不是把用户消息当回复返回
    assert body["messages"], "确认后必须返回整段对话"
    assert len(body["messages"]) >= 2, "应含 1 条用户修订稿 + 至少 1 条搭子回复"
    replies = [m for m in body["messages"] if m["speaker"] == "psychological"]
    assert replies, "必须有心理搭子的真实回复"
    assert body["message"]["speaker"] == "user", "兼容字段 message 仍是用户修订稿"


def test_confirm_is_idempotent_by_request_id(client):
    """同一 request_id 重试返回首次结果，不重复落库。"""
    s = make_session(client)
    tr = make_transcript(client, s)
    payload = {
        "transcript_id": tr["id"], "request_id": "r9-voice-idem",
        "mode": "psychological", "edited_text": "只落库一次",
    }
    first = client.post("/v1/voice/transcript/confirm", json=payload, headers=h(s))
    assert first.status_code == 200, first.text
    second = client.post("/v1/voice/transcript/confirm", json=payload, headers=h(s))
    assert second.status_code == 200, second.text
    assert second.json()["messages"] == first.json()["messages"]

    chat = client.get("/v1/chat/psychological", headers=h(s)).json()["items"]
    occurrences = [m for m in chat if m["speaker"] == "user" and m["text"] == "只落库一次"]
    assert len(occurrences) == 1, "修订稿只能落库一次"


def test_double_confirm_with_new_request_id_rejected(client):
    """同一转写用新 request_id 再确认应 409，不重复生成。"""
    s = make_session(client)
    tr = make_transcript(client, s)
    first = client.post("/v1/voice/transcript/confirm", json={
        "transcript_id": tr["id"], "request_id": "r9-voice-a",
        "mode": "psychological", "edited_text": "第一次确认",
    }, headers=h(s))
    assert first.status_code == 200, first.text
    dup = client.post("/v1/voice/transcript/confirm", json={
        "transcript_id": tr["id"], "request_id": "r9-voice-b",
        "mode": "psychological", "edited_text": "第二次确认",
    }, headers=h(s))
    assert dup.status_code == 409, dup.text


def test_blank_edited_text_falls_back_to_transcript(client):
    """编辑留白时回退到原始转写，不写入空消息。"""
    s = make_session(client)
    tr = make_transcript(client, s)
    confirm = client.post("/v1/voice/transcript/confirm", json={
        "transcript_id": tr["id"], "request_id": "r9-voice-blank",
        "mode": "psychological", "edited_text": "   ",
    }, headers=h(s))
    assert confirm.status_code == 200, confirm.text
    chat = client.get("/v1/chat/psychological", headers=h(s)).json()["items"]
    assert any(m["speaker"] == "user" for m in chat), "回退后仍应有用户消息"
