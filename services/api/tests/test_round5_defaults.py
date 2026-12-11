from fastapi.testclient import TestClient

from app import companion_client, main, store


def test_one_default_deepseek_serves_two_roles_without_exposing_key(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "round5.sqlite3"))
    monkeypatch.setenv("MORI_COMPANION_DEFAULT_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-key-for-local-regression")
    captured = []

    def turn(request):
        captured.append(request)
        return companion_client.mock_turn(request)

    monkeypatch.setattr(companion_client, "turn", turn)
    with TestClient(main.app) as client:
        session = client.post("/v1/session", json={"display_name": "双默认角色测试"}).json()
        headers = {"Authorization": f"Bearer {session['token']}"}
        response = client.get("/v1/companions", headers=headers)
        assert response.status_code == 200
        assert {item["provider_id"] for item in response.json()["items"]} == {"deepseek"}
        assert "fake-key" not in response.text
        assert client.post("/v1/chat/group/turn", headers=headers,
                           json={"request_id": "r5-default-both", "text": "测试分工"}).status_code == 200
        configs = captured[0]["provider_configs"]
        assert {c["model"] for c in configs.values()} == {"deepseek-flash"}
        assert all(c["api_key"] == "fake-key-for-local-regression" for c in configs.values())
        client.put("/v1/companions/psychological/model", headers=headers,
                   json={"provider_id": "mock", "model": "mock"}).raise_for_status()
        assert store.provider_configs(session["user_id"])["psychological"]["provider_id"] == "mock"
