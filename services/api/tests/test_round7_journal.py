from app import companion_client
from tests.test_round6 import client, h, make_session


def test_private_farewell_journal_and_calendar(client, monkeypatch):
    monkeypatch.setenv("MORI_NOW", "2026-12-11T17:05:00Z")
    owner = h(make_session(client, "手账测试"))
    other = h(make_session(client, "第二账户"))
    category = client.post("/v1/journal/categories", headers=owner, json={"name": "科研", "color": "#9157C4"}).json()
    suggested = []

    def summarize(payload):
        suggested.append(payload)
        return {
            "summary": "今天完成了高数考试。", "feelings": "轻松",
            "todos": [{"title": "阅读论文", "category_id": category["id"]}],
            "companion_message": "辛苦啦，晚上记得休息。", "mode_used": "mock",
        }

    monkeypatch.setattr(companion_client, "journal", summarize)

    def send(role, text, request_id):
        response = client.post(f"/v1/chat/{role}/turn", headers=owner, json={"text": text, "request_id": request_id})
        assert response.status_code == 200, response.text
        return response.json()["journal_anchor_id"]

    assert send("psychological", "另一段私聊", "other-chat") is None
    assert send("physical", "我今天完成高数考试，之后打算读论文。", "work") is None
    assert send("physical", "她说我累了就去休息", "not-farewell") is None
    assert send("group", "晚安", "group") is None
    anchor = send("physical", "好，那我累了，拜拜～", "end")
    assert anchor
    assert not client.get("/v1/journal/calendar/2026-12", headers=owner).json()["entries"]
    payload = {"role": "physical", "anchor_id": anchor}
    assert client.post("/v1/journal/generate", json=payload, headers=other).status_code == 404
    assert client.post("/v1/journal/generate", json={**payload, "role": "psychological"}, headers=owner).status_code == 404
    response = client.post("/v1/journal/generate", json=payload, headers=owner)
    assert response.status_code == 200, response.text
    entry = response.json()
    assert entry["day"] == "2026-12-12" and len(entry["todos"]) == 1
    assert len(suggested) == 1 and all("另一段私聊" not in text for text in suggested[0]["notes"])
    assert client.post("/v1/journal/generate", json=payload, headers=owner).json()["id"] == entry["id"]
    assert len(suggested) == 1

    url = f"/v1/journal/entries/{entry['id']}"
    body = {"summary": "今天可以休息", "feelings": "开心", "todos": [{**entry["todos"][0], "done": True}]}
    assert client.patch(url, json={**body, "companion_message": "篡改"}, headers=owner).status_code == 400
    assert client.patch(url, json=body, headers=other).status_code == 404
    result = client.patch(url, json=body, headers=owner).json()
    assert result["summary"] == body["summary"] and result["feelings"] == "开心"
    assert result["todos"][0]["done"] and result["companion_message"] == entry["companion_message"]
    path = f"/v1/journal/categories/{category['id']}"
    assert client.put(path, json={"name": "论文", "color": "#5b3333"}, headers=other).status_code == 404
    updated = client.put(path, json={"name": "论文", "color": "#5b3333"}, headers=owner).json()
    assert updated["color"] == "#5B3333"
    month = client.get("/v1/journal/calendar/2026-12", headers=owner).json()
    assert month["entries"] == [result]
    assert updated in month["categories"] and "categories" in client.get("/v1/journal/calendar/2026-11", headers=owner).json()
    assert not client.get("/v1/journal/calendar/2026-12", headers=other).json()["entries"]
    assert client.get("/v1/journal/calendar/2026-13", headers=owner).status_code == 400


def test_failed_generation_remains_retryable(client, monkeypatch):
    owner = h(make_session(client))
    for text, request_id in (("在图书馆读完两章。", "note"), ("不想聊天了", "bye")):
        r = client.post("/v1/chat/psychological/turn", json={"text": text, "request_id": request_id}, headers=owner)
        assert r.status_code == 200
    payload = {"role": "psychological", "anchor_id": r.json()["journal_anchor_id"]}

    def unavailable(_):
        raise RuntimeError("test")

    with monkeypatch.context() as m:
        m.setattr(companion_client, "journal", unavailable)
        assert client.post("/v1/journal/generate", json=payload, headers=owner).status_code == 502
    assert client.post("/v1/journal/generate", json=payload, headers=owner).status_code == 200
