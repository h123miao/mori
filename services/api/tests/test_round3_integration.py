from fastapi.testclient import TestClient

from app import companion_client
from app.main import app


def session(client):
    payload = client.post("/v1/session", json={"display_name": "联调测试"}).json()
    return payload, {"Authorization": "Bearer " + payload["token"]}


def test_android_account_id_uses_backend_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "test.sqlite3"))
    with TestClient(app) as client:
        session_payload, headers = session(client)
        account = client.get("/v1/account", headers=headers).json()
        assert session_payload["account_id"] == session_payload["user_id"]
        assert account["account_id"] == session_payload["user_id"]


def test_default_model_probe_supplies_valid_mock_config(monkeypatch):
    monkeypatch.setenv("MORI_COMPANION_URL", "http://127.0.0.1:8001")

    class Peer:
        def raise_for_status(self):
            pass

        def json(self):
            return {"model_status": "mock", "message": "示例"}

    def post(path, body):
        assert body["provider_config"] == {"provider_id": "mock", "model": "mock"}
        return Peer()

    monkeypatch.setattr(companion_client, "_post", post)
    assert companion_client.model_test({"role": "physical", "provider_config": {}})["model_status"] == "mock"


def test_android_voice_accepts_multipart_and_marks_mock(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "test.sqlite3"))
    with TestClient(app) as client:
        _, headers = session(client)
        response = client.post("/v1/voice/transcribe", headers=headers, data={"role": "physical"},
                               files={"audio": ("sample.m4a", b"local-audio-fixture", "audio/mp4")})
        assert response.status_code == 200
        assert response.json()["mode_used"] == "mock"
        assert response.json()["draft"] is True
        assert "示例" in response.json()["text"]


def test_model_turn_accepts_structured_authorized_memory(monkeypatch):
    monkeypatch.setenv("MORI_COMPANION_URL", "http://127.0.0.1:8001")

    class Peer:
        def raise_for_status(self):
            pass

        def json(self):
            return {"mode_used": "mock"}

    def post(path, body):
        assert body["context"]["approved_memory"] == ["用户单独授权的内容"]
        return Peer()

    monkeypatch.setattr(companion_client, "_post", post)
    result = companion_client.turn({"context": {"approved_memory": [{"body": "用户单独授权的内容"}]}})
    assert "notice" not in result


def test_android_can_save_private_memory_and_read_wearable_status(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "test.sqlite3"))
    with TestClient(app) as client:
        _, headers = session(client)
        assert client.get("/v1/wearables/state", headers=headers).json()["available"] is False
        saved = client.post("/v1/memories", headers=headers, json={"text": "用户主动添加的测试记忆"})
        assert saved.status_code == 200
        memory_id = saved.json()["ref_id"]
        items = client.get("/v1/memories", headers=headers).json()
        memory = next(item for item in items if item["ref_id"] == memory_id)
        assert memory["source"] == "本人记录"
        assert memory["created_at"]
        diaries = client.get("/v1/diaries/psychological", headers=headers).json()["items"]
        assert next(item for item in diaries if item["id"] == memory_id)["use_in_chat"] is False
        deleted = client.request("DELETE", "/v1/memories", headers=headers,
                                 json={"kind": "diary", "ref_id": memory_id, "label": "测试记忆"}).json()
        restored = client.post(f"/v1/memories/recycle/{deleted['id']}/restore", headers=headers, json={})
        assert restored.json()["state"] == "restored"
        diaries = client.get("/v1/diaries/psychological", headers=headers).json()["items"]
        assert next(item for item in diaries if item["id"] == memory_id)["use_in_chat"] is False


def test_synchronized_steps_are_used_only_for_opted_in_physical_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "test.sqlite3"))
    monkeypatch.setenv("MORI_NOW", "2026-12-11T02:00:00Z")
    captured = []

    def turn(payload):
        captured.append(payload)
        return companion_client.mock_turn(payload)

    monkeypatch.setattr(companion_client, "turn", turn)
    with TestClient(app) as client:
        _, headers = session(client)
        record = {"day": "2026-12-11", "metric_key": "steps", "value": 3210, "unit": "步",
                  "source": "wearable", "source_name": "Health Connect", "external_id": "sample-steps"}
        assert client.post("/v1/wearables/import", headers=headers, json={"records": [record]}).status_code == 200
        for index, (mode, allowed) in enumerate((("physical", False), ("physical", True), ("psychological", True))):
            body = {"request_id": f"steps-test-{index}", "text": "今天的活动", "share_wearable": allowed}
            assert client.post(f"/v1/chat/{mode}/turn", headers=headers, json=body).status_code == 200
    assert [any(fact["source"] == "wearable" for fact in p["context"]["facts"]) for p in captured] == [False, True, False]
