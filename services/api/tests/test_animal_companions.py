"""用户选择两只动物 + 森屿岛四区成长规则回归。

固定时钟：2026-12-17（上海）。
验证：目录完整性、选择后身份与成长锚点、岛屿信号只传安全聚合值、
正文与对话框显示所选动物和地区。
"""

from __future__ import annotations

# round=round9/animal-companions version=1.7.0 build=custom-role-freeform

from app import companion_client
from tests.test_round6 import client, h, make_session

NOW = "2026-12-17T02:00:00Z"
DAY = "2026-12-17"
DAY_DATE = DAY


def test_animal_catalog_has_sixteen_animals_and_four_regions(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", NOW)
    session = make_session(client, "动物目录用户")
    data = client.get("/v1/animals", headers=h(session)).json()
    assert len(data["items"]) == 16
    assert set(item["id"] for item in data["items"]) == {f"{i:02d}" for i in range(1, 17)}
    assert len(data["regions"]) == 4
    assert data["tree"] == "森愿树"
    assert "不会责怪用户" in data["tree_rule"]
    assert {item["name_cn"] for item in data["items"]} >= {"橘跳", "芽芽", "阿策", "阿凛"}
    # 角色基础素材（世界观/职业/道具/外形）随目录下发，供自由创作参考
    first = data["items"][0]
    for key in ("color", "identity", "traits", "props", "appearance"):
        assert first.get(key), f"animal missing basics field: {key}"
    assert data.get("custom_hint", {}).get("fields")


def test_select_two_animals_and_grow_in_dialog(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", NOW)
    headers = h(make_session(client, "动物搭子用户"))

    bad = client.post(
        "/v1/companions/animals/select",
        json={"physical_animal": "01", "psychological_animal": "01"},
        headers=headers,
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "duplicate_animal"

    selected = client.post(
        "/v1/companions/animals/select",
        json={"physical_animal": "01", "psychological_animal": "07"},
        headers=headers,
    )
    assert selected.status_code == 200, selected.text
    chosen = selected.json()
    assert chosen["born_on"] == DAY
    assert chosen["physical"]["name"] == "橘跳"
    assert chosen["physical"]["animal_en"] == "Jumpy"
    assert chosen["physical"]["island_region"] == "晴芽原野"
    assert chosen["psychological"]["name"] == "阿策"
    assert chosen["psychological"]["animal_en"] == "Sage"
    assert chosen["psychological"]["island_region"] == "星眠山谷"

    companions = client.get("/v1/companions", headers=headers).json()["items"]
    by_role = {item["role"]: item for item in companions}
    assert by_role["physical"]["animal_id"] == "01"
    assert by_role["psychological"]["animal_id"] == "07"
    # 对话框档案卡需要的生长日字段：选择当天 = 第 1 天
    assert chosen["physical"]["life_day"] == 1
    assert by_role["physical"]["born_on"] == DAY
    assert by_role["physical"]["life_day"] == 1
    assert by_role["psychological"]["life_day"] == 1

    # 晴芽原野的运动目标完成后才长花朵；任务标题不进入模型上下文。
    task = client.post("/v1/tasks", json={
        "scope": "physical", "horizon": "short", "title": "今天晨跑", "due_date": DAY_DATE
    }, headers=headers).json()
    confirmed = client.post(f"/v1/tasks/{task['id']}/confirm", json={
        "event_id": "animal-exercise-1", "status": "completed", "confirmed_on": DAY_DATE
    }, headers=headers)
    assert confirmed.status_code == 200, confirmed.text

    calls: list[dict] = []
    private = "这是不该进入虚构日记的私聊原文XYZ"

    def spy(payload: dict):
        calls.append(payload)
        return companion_client.mock_life_diary(payload)

    monkeypatch.setattr(companion_client, "life_diary", spy)
    client.post(
        "/v1/chat/physical/turn",
        json={"text": private, "request_id": "animal-private-mark"},
        headers=headers,
    )

    result = client.post("/v1/companions/physical/life-diary", json={}, headers=headers)
    assert result.status_code == 200, result.text
    diary = result.json()
    assert diary["life_day"] == 1
    assert diary["display_age"] == 1
    assert diary["animal_name_cn"] == "橘跳"
    assert diary["animal_name_en"] == "Jumpy"
    assert diary["animal_species"] == "狐狸"
    assert diary["island_region"] == "晴芽原野"
    assert "森屿岛" in diary["text"]
    assert "晴芽原野长出了新的花朵" in diary["text"]
    assert "森愿树也" in diary["text"]
    assert private not in diary["text"]

    payload = calls[0]
    assert payload["role_label"] == "生活搭子"
    assert payload["animal"]["id"] == "01"
    assert payload["island_signals"]["exercise_done"] is True
    assert private not in repr(payload)

    messages = client.get("/v1/chat/physical", headers=headers).json()["items"]
    assert any(
        "第 1 天日记" in msg["text"]
        and "森屿岛 晴芽原野" in msg["text"]
        and "橘跳（Jumpy）" in msg["text"]
        and diary["text"] in msg["text"]
        for msg in messages
    )

    # 次日在对话框顶部档案卡上应显示第 2 天
    monkeypatch.setenv("MORI_NOW", "2026-12-18T02:00:00Z")
    grown = {i["role"]: i for i in client.get("/v1/companions", headers=headers).json()["items"]}
    assert grown["physical"]["born_on"] == DAY
    assert grown["physical"]["life_day"] == 2
    assert grown["physical"]["animal_emoji"] == "🦊"
    assert grown["physical"]["animal_personality"] == "永远精力充沛的开心果"


def test_custom_animal_selection_and_basics_reach_model(client, monkeypatch):
    """用户完全自定义角色：物种/名字/性格/世界观自由填写，穿过存储与日记链路。"""
    monkeypatch.setenv("MORI_NOW", NOW)
    headers = h(make_session(client, "自定义搭子用户"))

    selected = client.post(
        "/v1/companions/animals/select",
        json={
            "physical": {
                "custom": {
                    "species": "会发光的云朵鲸", "name": "星尘", "name_en": "Stardust",
                    "personality": "安静又爱做梦", "identity": "星图绘制师",
                    "traits": "靠发光触须感知风向", "props": "装着星屑的玻璃瓶",
                    "appearance": "半透明的身体里流转着微光", "region": "星眠山谷",
                }
            },
            "psychological": {"animal_id": "13"},
        },
        headers=headers,
    )
    assert selected.status_code == 200, selected.text
    chosen = selected.json()
    assert chosen["physical"]["custom"] is True
    assert chosen["physical"]["animal_species"] == "会发光的云朵鲸"
    assert chosen["physical"]["animal_identity"] == "星图绘制师"
    assert chosen["psychological"]["animal_species"] == "小熊猫"

    companions = client.get("/v1/companions", headers=headers).json()["items"]
    by_role = {item["role"]: item for item in companions}
    assert by_role["physical"]["animal_custom"] is True
    assert by_role["physical"]["animal_traits"] == "靠发光触须感知风向"

    calls: list[dict] = []

    def spy(payload: dict):
        calls.append(payload)
        return companion_client.mock_life_diary(payload)

    monkeypatch.setattr(companion_client, "life_diary", spy)
    result = client.post("/v1/companions/physical/life-diary", json={}, headers=headers)
    assert result.status_code == 200, result.text
    payload = calls[0]
    animal = payload["animal"]
    assert animal["custom"] is True
    assert animal["species"] == "会发光的云朵鲸"
    assert animal["identity"] == "星图绘制师"
    assert animal["props"] == "装着星屑的玻璃瓶"
    # 自定义角色的名字作为日记动物名展示
    assert result.json()["animal_name_cn"] == "星尘"
    assert result.json()["animal_custom"] is True


def test_mixed_preset_and_legacy_select_still_works(client, monkeypatch):
    """旧客户端的两编号传法与新结构化传法都可用。"""
    monkeypatch.setenv("MORI_NOW", NOW)
    headers = h(make_session(client, "混合选择用户"))
    legacy = client.post(
        "/v1/companions/animals/select",
        json={"physical_animal": "01", "psychological_animal": "02"},
        headers=headers,
    )
    assert legacy.status_code == 200, legacy.text
    structured = client.post(
        "/v1/companions/animals/select",
        json={"physical": {"animal_id": "04"}, "psychological": {"animal_id": "13"}},
        headers=headers,
    )
    assert structured.status_code == 200, structured.text
    assert structured.json()["psychological"]["animal_species"] == "小熊猫"
