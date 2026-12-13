"""第 07 轮：业务端人生书按账号+角色隔离，mock 降级 ID 含账号，归属冲突拒绝写入。

合成账户、合成数据；无真实模型（MORI_COMPANION_URL 未设置，走 mock 降级）。
"""

import pytest
from fastapi.testclient import TestClient

from app import store
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "mori.sqlite3"))
    monkeypatch.delenv("MORI_COMPANION_URL", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    store.init_db()
    with TestClient(app) as c:
        yield c


def _session(client, name):
    r = client.post("/v1/session", json={"display_name": name, "timezone": "Asia/Shanghai"})
    assert r.status_code == 200, r.text
    s = r.json()
    return s, {"Authorization": f"Bearer {s['token']}"}


def _same_persona(client, headers):
    """把两个搭子设成完全相同的人设，复现撞 ID 条件。"""
    for role in ("physical", "psychological"):
        r = client.put(f"/v1/companions/{role}", json={
            "name": "同一人设", "age": 20, "keywords": ["阅读", "散步"]
        }, headers=headers)
        assert r.status_code == 200, r.text


def _start(client, headers, role="physical"):
    r = client.post(f"/v1/companions/{role}/book/start", json={
        "max_age": 18, "target_chars": 60000
    }, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_two_accounts_same_persona_isolated(client):
    sa, ha = _session(client, "账户甲")
    sb, hb = _session(client, "账户乙")
    _same_persona(client, ha)
    _same_persona(client, hb)
    a = _start(client, ha)
    b = _start(client, hb)
    assert a["book_id"] != b["book_id"], "两账号同人设的 mock 书 ID 不得相同"
    assert a["owner_user_id"] == sa["user_id"]
    assert b["owner_user_id"] == sb["user_id"]
    # A 续写后，B 仍从自己的 0 进度读取
    cont = client.post("/v1/companions/physical/book/continue",
                       json={"max_chapters": 2}, headers=ha).json()
    assert cont["total_chars"] >= 0
    pb = client.get("/v1/companions/physical/book/progress", headers=hb).json()
    assert pb["book_id"] == b["book_id"]
    assert pb["total_chars"] == 0
    # 两角色各自独立（同账号）
    ap = _start(client, ha, "psychological")
    assert ap["book_id"] not in (a["book_id"], b["book_id"])


def test_repeated_start_is_idempotent_and_summary_only(client):
    _, h = _session(client, "幂等账户")
    first = _start(client, h)
    again = _start(client, h)
    assert again["book_id"] == first["book_id"]
    assert again["next_age"] == first["next_age"]
    # 移动端/公开合同只含逐龄摘要，不含长篇正文
    for c in first["chapters"]:
        assert set(c.keys()) == {"age", "title", "summary", "status", "chars"}
        assert "text" not in c and "key_facts" not in c


def test_owner_mismatch_from_model_is_rejected(client, monkeypatch):
    """模型返回的 owner 不属于当前账户时，业务端拒绝写入（409）。"""
    _, h = _session(client, "归属账户")
    import app.companion_client as cc

    def rogue(payload):
        state = cc._mock_book_state(payload)
        state["owner_user_id"] = "another-account"
        return state

    monkeypatch.setattr(cc, "book_start", rogue)
    r = client.post("/v1/companions/physical/book/start", json={
        "max_age": 18, "target_chars": 60000
    }, headers=h)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "book_owner_mismatch"



def test_live_book_keeps_last_progress_if_service_is_unavailable(client, monkeypatch):
    from app import companion_client

    _, headers = _session(client, "断网回归")
    book_id = "verified-live-book"

    def live_start(payload):
        return dict(companion_client._mock_book_state(payload),
                    book_id=book_id, mode_used="live", total_chars=3334, next_age=2, status="generating")

    monkeypatch.setattr(companion_client, "book_start", live_start)
    started = _start(client, headers)
    r = client.post("/v1/companions/physical/book/continue",
                    json={"max_chapters": 1}, headers=headers)
    assert r.status_code == 503
    progress = client.get("/v1/companions/physical/book/progress", headers=headers).json()
    assert progress == started
