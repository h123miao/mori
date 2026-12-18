"""搭子从生成那天开始长大：按天日记 + 对话框展示回归。

固定时钟：生成当天 2026-12-17，次日 2026-12-18。
验证：
  1. day_index / life_day / display_age 从生成日锚点推导；
  2. 同一天重复请求幂等，不重复写对话框；
  3. 次日生成时携带前一天日记作为连续上下文；
  4. 正文进入会话消息，且不再落回「按年龄摘要」模板；
  5. 内容改为原创动物都市成长线（森屿岛 / 四区 / 狐狸、猫头鹰默认兜底），不照搬影视角色。
"""

from __future__ import annotations

# round=life-diary-growth version=1.5.0 build=a09a334

from app import companion_client
from tests.test_round6 import client, h, make_session


DAY_ONE = "2026-12-17T02:00:00Z"   # 上海 2026-12-17 10:00
DAY_TWO = "2026-12-18T02:00:00Z"   # 上海 2026-12-18 10:00


def test_life_diary_grows_from_generation_day_and_shows_in_dialog(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", DAY_ONE)
    headers = h(make_session(client, "成长日记甲"))

    calls: list[dict] = []

    def spy(payload: dict):
        calls.append(payload)
        return companion_client.mock_life_diary(payload)

    monkeypatch.setattr(companion_client, "life_diary", spy)

    first = client.post("/v1/companions/physical/life-diary", json={}, headers=headers)
    assert first.status_code == 200, first.text
    one = first.json()
    assert one["day"] == "2026-12-17"
    assert one["born_on"] == "2026-12-17"
    assert one["day_index"] == 0
    assert one["life_day"] == 1
    assert one["display_age"] == 24
    assert "按年龄摘要" not in one["text"]
    assert "森屿岛" in one["text"]
    assert "晴芽原野" in one["text"]
    assert "狐狸" in one["text"]
    assert "虚构" in one["text"]
    # 去模板后不再出现固定主题措辞，正文是自述的一件小事
    assert "一件普通的小事" in one["text"]
    assert calls[0]["day_index"] == 0
    assert calls[0]["previous_diaries"] == []

    messages = client.get("/v1/chat/physical", headers=headers).json()["items"]
    assert any(
        "第 1 天日记" in msg["text"] and "森屿岛" in msg["text"] and one["text"] in msg["text"]
        for msg in messages
    )

    again = client.post("/v1/companions/physical/life-diary", json={}, headers=headers).json()
    assert again["diary_id"] == one["diary_id"]
    assert again["message_id"] == one["message_id"]
    assert len(client.get("/v1/chat/physical", headers=headers).json()["items"]) == len(messages)

    monkeypatch.setenv("MORI_NOW", DAY_TWO)
    second = client.post("/v1/companions/physical/life-diary", json={}, headers=headers)
    assert second.status_code == 200, second.text
    two = second.json()
    assert two["day"] == "2026-12-18"
    assert two["day_index"] == 1
    assert two["life_day"] == 2
    assert calls[1]["previous_diaries"][0]["day"] == "2026-12-17"

    messages2 = client.get("/v1/chat/physical", headers=headers).json()["items"]
    diary_messages = [m for m in messages2 if "天日记" in m["text"]]
    assert len(diary_messages) == 2
    assert any("第 2 天日记" in m["text"] for m in diary_messages)
