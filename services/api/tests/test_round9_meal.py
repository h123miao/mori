"""第九轮分工 01：餐照份量确认链（R9-04）业务接口回归。

- 先给食材候选，份量未知、不臆测热量。
- 标注示例来源（mock/示例），区分真实识别与用户填写。
- 上传中断/坏图拒绝，份量为空不进入统计。
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import store
from app.main import app

API_ROOT = Path(__file__).resolve().parent.parent
TINY_JPG = base64.b64encode(b"\xff\xd8\xff\xe0fake-jpeg").decode()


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
    r = client.post("/v1/session", json={"display_name": "餐照用户"})
    assert r.status_code == 200, r.text
    return r.json()


def h(s: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {s['token']}"}


def test_meal_analyze_returns_candidates_with_example_marker(client):
    s = make_session(client)
    r = client.post("/v1/meals/analyze", json={
        "image_base64": TINY_JPG, "image_mime": "image/jpeg", "role": "physical",
    }, headers=h(s))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["example"] is True, "本地 mock 必须标记示例"
    assert body["mode_used"] == "mock"
    assert body["portion_known"] is False, "未补份量时不得给确定份量"
    assert body["estimate_range_kcal"] is None, "未补份量时不得臆测热量"
    assert body["ingredients"], "应给出（示例）食材候选"


def test_meal_analyze_with_user_portion_is_explainable(client, monkeypatch):
    s = make_session(client)
    # 注入合成真实识别结果：份量由用户提供，得到可解释范围
    from app import companion_client

    def fake_vision(payload):
        return {
            "ingredients": ["米饭", "青菜"],
            "portion": "一碗米饭约 200g",
            "portion_known": True,
            "estimate_range_kcal": "250–350 千卡",
            "note": "按用户提供的 200g 米饭与青菜估算，误差来自烹调用油。",
            "mode_used": "live",
        }

    monkeypatch.setattr(companion_client, "vision", fake_vision)
    r = client.post("/v1/meals/analyze", json={
        "image_base64": TINY_JPG, "image_mime": "image/jpeg",
        "text": "一碗米饭约 200g，一份清炒青菜", "role": "physical",
    }, headers=h(s))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode_used"] == "live"
    assert body["example"] is False
    assert body["portion_known"] is True
    assert body["estimate_range_kcal"]
    assert "200g" in body["note"], "依据须说明所用份量"


def test_meal_analyze_rejects_bad_image(client):
    s = make_session(client)
    r = client.post("/v1/meals/analyze", json={
        "image_base64": "not-base64!!!", "image_mime": "image/jpeg",
    }, headers=h(s))
    assert r.status_code == 400, r.text
