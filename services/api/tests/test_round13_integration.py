"""Cross-package regression using the actual three local services, no paid calls."""
from app import island_life, island_world, longterm_memory as memory
from app.island_world import cfg, facades, scheduler, ws
from tests.test_island import choose, DAY
from tests.test_round6 import client, h

ROOT = "/v1/island/v2"


def test_group_requires_separate_summary(client, monkeypatch):
    s = choose(client, monkeypatch)
    for role in ["physical", "psychological"]:
        entry = memory.add(s["user_id"], role, "interest", "独立样本 " + role)
        res = client.post("/v1/longterm/memories/" + entry["id"] + "/share",
                          headers=h(s), json={"audience": "group"})
        assert res.status_code == 400
    res = client.get("/v1/longterm/recall?role=group", headers=h(s))
    assert res.json()["items"] == []
    safe = memory.add(s["user_id"], "shared", "shared_experience", "公开摘要")
    memory.grant_share(s["user_id"], safe["id"], "group")
    assert [x["id"] for x in memory.recall(s["user_id"], "group")] == [safe["id"]]


def test_legacy_reads_do_not_increase_relationship(client, monkeypatch):
    s = choose(client, monkeypatch)
    uid = s["user_id"]
    facts = island_life.sync_facts(uid, DAY)
    a, b = next(e["actors"][:2] for e in facts if len(e["actors"]) >= 2)
    path = "/v1/island-life/relation"
    reads = [client.get(path, params={"a": a, "b": b}, headers=h(s)).json() for _ in range(4)]
    assert reads[0]["shared_events"] > 0 and all(r == reads[0] for r in reads)


def test_combined_world_real_facades(client, monkeypatch):
    assert not facades.probe()["substitutes"]
    s = choose(client, monkeypatch)
    wid = cfg.world_id_of(s["user_id"])
    assert client.post(ROOT + "/initialize", headers=h(s), json={}).is_success
    result = scheduler.run_day(wid, "live", DAY, until=cfg.at_iso())
    assert result["ok"] and not result["data"]["errors"]
    events = ws.events(wid, "live", DAY)
    assert 0 < len(events) <= 32
    before = ws.quota(wid, "live", DAY)
    assert scheduler.run_day(wid, "live", DAY)["data"]["created"] == 0
    assert not ws.outbox_pending()
    for ev in events:
        rows = ws.diary_entries(wid, "live", event_id=ev["event_id"])
        assert {r["resident_id"] for r in rows} == set(ev["actors"])
        assert all(r["event_id"] == ev["event_id"] for r in rows)
        assert 2 <= len(ev["lines"]) <= 6
        if ev["visibility"] == "private":
            for rid in ev["actors"]:
                response = client.get(ROOT + f"/diaries/{rid}?day={DAY}", headers=h(s))
                assert ev["event_id"] not in response.text
    home = client.get(ROOT + "/home?day=" + DAY, headers=h(s)).json()
    public = {e["event_id"] for e in events if e["visibility"] == "public"}
    assert {e["id"] for e in home["events"] if e["category"] == "岛民相遇"} == public
    for event in home["events"]:
        if event["id"] in public:
            assert set(event["entries"]) == set(event["actors"])
    assert before == ws.quota(wid, "live", DAY)


def test_background_only_releases_due_events(client, monkeypatch):
    s = choose(client, monkeypatch, now=DAY+"T07:01:00+08:00")
    island_world._tick()
    wid = cfg.world_id_of(s["user_id"])
    assert all(row["at"] <= cfg.at_iso() for row in ws.events(wid, "live", DAY))
    assert client.get(ROOT + "/residents",headers=h(s)).json()["private_material_imported"] is False
    assert client.get(ROOT + "/snapshot?view=observer", headers=h(s)).status_code == 403
