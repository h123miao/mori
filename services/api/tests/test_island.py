"""森屿岛服务端调度、成长、天气和权限回归。"""

from concurrent.futures import ThreadPoolExecutor
import json

from app import animals, island, store
from tests.test_round6 import client, h, make_session

DAY = "2026-12-18"
END = "2026-12-18T23:59:00+08:00"


def choose(client, monkeypatch, physical="01", psychological="02", now=END):
    monkeypatch.setenv("MORI_NOW", now)
    session = make_session(client)
    selected = client.post("/v1/companions/animals/select", headers=h(session), json={
        "physical_animal": physical, "psychological_animal": psychological,
    })
    assert selected.status_code == 200, selected.text
    return session


def read(client, session, day=DAY):
    result = client.get(f"/v1/island?date={day}", headers=h(session))
    assert result.status_code == 200, result.text
    return result.json()


def test_schedule_is_persistent_private_and_read_only(client, monkeypatch):
    s = choose(client, monkeypatch)
    with store.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM island_days").fetchone()[0] == 1
    assert client.get("/v1/island").status_code == 401
    for bad in ["20261218", "2026-12-19", "2026-02-30", ""]:
        assert client.get(f"/v1/island?date={bad}", headers=h(s)).status_code == 400
    a = read(client, s)
    assert a["date"] == DAY
    assert len(a["locations"]) == len(a["diaries"]) == 16
    for region, keys in enumerate(("01 04 09 12", "02 05 10 13", "06 08 14 15", "03 07 11 16")):
        assert all(a["locations"][key] == region for key in keys.split())
    assert len({e["id"] for e in a["events"]}) == 13
    dialogues = [e for e in a["events"] if len(e["actors"]) == 2]
    assert len(dialogues) == 9
    assert all(6 <= len(e["lines"]) <= 10 for e in dialogues)
    assert all({line["actor"] for line in e["lines"]} == set(e["actors"]) for e in dialogues)
    assert sum(set(e["actors"]) == {"01", "02"} for e in dialogues) == 3
    for key in ("01", "02"):
        assert sum(key in e["actors"] for e in a["events"]) == 8
        assert sum(key in e["actors"] for e in dialogues) == 6

    monkeypatch.setattr(island, "make_plan", lambda *args: 1 / 0)
    island.schedule_user(s["user_id"])
    assert read(client, s) == a
    other = make_session(client)
    assert read(client, other)["events"] == []


def test_beijing_rollover_without_opening_app_and_backfill(client, monkeypatch):
    s = choose(client, monkeypatch, now="2026-12-17T16:01:00Z")
    before = client.get("/v1/island", headers=h(s)).json()
    assert before["date"] == DAY
    assert before["events"] == [] and before["diaries"] == {}
    monkeypatch.setenv("MORI_NOW", "2026-12-18T01:00:00Z")
    morning = read(client, s)
    assert max(e["time"] for e in morning["events"]) == "09:00"
    assert "20:35" not in str(morning) and "22:10" not in str(morning)
    assert morning["locations"]["01"] == morning["events"][-1]["region"]
    monkeypatch.setenv("MORI_NOW", "2026-12-19T16:01:00Z")
    with ThreadPoolExecutor(3) as workers:
        list(workers.map(lambda _: island.schedule_all(), range(3)))
    with store.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM island_days").fetchone()[0] == 3
    assert read(client, s, "2026-12-20")["events"] == []
    yesterday = read(client, s, "2026-12-19")
    assert "两张不同的草图" in str(yesterday) and "和好啦" in str(yesterday)
    assert read(client, s)["events"][:len(morning["events"])] == morning["events"]


def test_growth_counts_actual_completed_tasks_without_penalty(client, monkeypatch):
    s = choose(client, monkeypatch)
    other = make_session(client)
    for n, label in enumerate(("晨跑", "心情记录", "喝水", "早睡", "私密任务标记", "运动")):
        task = client.post("/v1/tasks", json={
            "scope": "physical", "horizon": "short", "title": label, "due_date": DAY,
        }, headers=h(s)).json()
        url = f"/v1/tasks/{task['id']}/confirm"
        for i, status in enumerate(["completed", "completed", "skipped"] if n != 5 else ["skipped"]):
            result = client.post(url, json={"event_id": f"{n}-{i}", "status": status, "confirmed_on": DAY},
                                 headers=h(s))
            assert result.status_code == 200
    a = read(client, s)
    assert a["growth"] == [1, 1, 1, 1, 6]
    assert read(client, other)["growth"] == [0, 0, 0, 0, 1]
    assert "私密任务标记" not in str(a)
    monkeypatch.setenv("MORI_NOW", "2026-12-19T15:59:00Z")
    island.schedule_all()
    assert read(client, s, "2026-12-19")["growth"] == a["growth"]


def test_weather_uses_permissions_and_about_me_disappears_on_revocation(client, monkeypatch):
    s = choose(client, monkeypatch, now="2026-12-18T06:00:00+08:00")
    uid = s["user_id"]
    store.create_shared_summary(uid, "psychological", "私密", "焦虑运动私密", ["self"])
    store.add_messages(uid, "psychological", [{"speaker": "user", "text": "开心私密聊天内容"}])
    rec = dict(day=DAY, metric_key="mood", source_name="私密设备", source="wearable", value=92)
    store.import_wearables(uid, [dict(rec, authorization_scope="private"), dict(rec, source="demo")])
    assert read(client, s)["weather"] == "多云"
    store.import_wearables(uid, [dict(rec, authorization_scope="companion_reference")])
    assert read(client, s)["weather"] == "晴"
    auth = store.create_shared_summary(uid, "psychological", "私密标题", "散步时有点焦虑私密", ["watch"])
    monkeypatch.setenv("MORI_NOW", END)
    shared = read(client, s)
    assert shared["weather"] == "风"
    assert "关于我" in str(shared) and "私密" not in str(shared)
    assert client.post("/v1/onboarding", headers=h(s), json={"mood": "难过"}).status_code == 200
    assert read(client, s)["weather"] == "雨"
    store.revoke_authorization(uid, auth["authorizations"][0]["id"])
    revoked = read(client, s)
    assert "关于我" not in str(revoked) and "岛主" not in str(revoked)
    assert "私密" not in str(revoked)


def test_custom_and_legacy_selection_survive_restart(client, monkeypatch):
    s = choose(client, monkeypatch)
    uid = s["user_id"]
    old = dict(animals.BY_ID["07"], species="鲨鱼", name_cn="阿浪", region="泡泡水湾")
    store.select_animals(uid, old, animals.BY_ID["02"], DAY)
    island.initialize()
    island.schedule_user(uid)
    companion = store.get_companion(uid, "physical")
    assert companion["animal_custom"] and companion["name"] == "阿浪" and companion["born_on"] == DAY
    assert "C-鲨鱼阿浪" in read(client, s)["locations"]
    custom = {"custom": {"name": "星尘", "species": "鲸", "traits": "不能公开的故事"}}
    out = client.post("/v1/companions/animals/select", headers=h(s), json={
        "physical": custom, "psychological": {"animal_id": "13"},
    })
    assert out.status_code == 200
    snapshot = read(client, s)
    assert "C-鲸星尘" in snapshot["diaries"] and "不能公开的故事" not in str(snapshot)
    with store.db() as conn:
        rows = conn.execute("SELECT pair FROM island_days").fetchall()
        assert len(rows) == 1 and json.loads(rows[0]["pair"]) == ["C-鲸星尘", "13"]



def test_generated_journal_is_not_a_self_report_until_owner_edits_feelings(client, monkeypatch):
    s = choose(client, monkeypatch)
    with store.db() as conn:
        conn.execute(
            "INSERT INTO journal_entries VALUES('j1',?,?,'physical','anchor','',"
            "'特别开心私聊','[]','','mock')", (s["user_id"], DAY),
        )
    assert read(client, s)["weather"] == "多云"
    for feeling, sky in [("特别开心私聊", "多云"), ("非常惊喜私密", "彩虹"), ("有点累", "雾"), ("", "多云")]:
        result = client.patch("/v1/journal/entries/j1", headers=h(s), json={
            "summary": "修改标题", "feelings": feeling, "todos": [],
        })
        assert result.status_code == 200, result.text
        data = read(client, s)
        assert data["weather"] == sky and "私聊" not in str(data) and "私密" not in str(data)
