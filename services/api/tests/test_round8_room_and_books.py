"""Round 8 / R9-08 + R9-09 regression tests.

- One watch interaction forms two role-attributed, read-only AI diaries.
- Life books are generated at the age saved in each role card (no fixed 30).
- Two accounts with identical personas keep isolated books and progress.
"""
from app import store
from tests.test_round6 import client, h, make_session


def _diary_items(resp):
    data = resp.json()
    return data if isinstance(data, list) else data.get("items", [data])


def test_watch_forms_two_readonly_role_diaries_and_isolates_accounts(client):
    a = h(make_session(client, "账户甲"))
    b = h(make_session(client, "账户乙"))

    r = client.post("/v1/chat/watch/turn", headers=a,
                    json={"topic": "wellbeing", "request_id": "r8-watch-a"})
    assert r.status_code == 200, r.text
    drafts = r.json()["drafts"]
    ai = [d for d in drafts if d["kind"] == "ai"]
    assert len(ai) == 2
    assert {d["role"] for d in ai} == {"physical", "psychological"}
    assert all(d["readonly"] for d in ai), "搭子 AI 日记必须只读"

    saved = _diary_items(client.get("/v1/diaries/ai", headers=a))
    saved_ai = [d for d in saved if d["kind"] == "ai"]
    assert {d["role"] for d in saved_ai} == {"physical", "psychological"}
    assert all(d["readonly"] for d in saved_ai)

    # Other account has no diaries — interaction state is isolated.
    other = _diary_items(client.get("/v1/diaries/ai", headers=b))
    assert not [d for d in other if d["kind"] == "ai"]

    # AI role diary cannot be edited via the diary PATCH route.
    ai_id = saved_ai[0]["id"]
    assert client.patch(f"/v1/diaries/{ai_id}", headers=a, json={"body": "篡改"}).status_code == 403


def test_watch_resume_topic_and_pause_are_account_scoped(client):
    a = h(make_session(client, "账户甲"))
    b = h(make_session(client, "账户乙"))
    assert client.post("/v1/chat/watch/pause", headers=a, json={"paused": True}).status_code == 200
    assert client.get("/v1/chat/watch/state", headers=a).json()["paused"] is True
    # Paused account refuses a new watch turn.
    blocked = client.post("/v1/chat/watch/turn", headers=a,
                          json={"topic": "wellbeing", "request_id": "r8-paused"})
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "watch_paused"
    # Other account is unaffected.
    assert client.get("/v1/chat/watch/state", headers=b).json()["paused"] is False


def test_book_uses_saved_role_age_and_accounts_stay_isolated(client):
    a = h(make_session(client, "账户甲"))
    b = h(make_session(client, "账户乙"))
    # Identical personas, including the same custom age (7) — must not collide.
    for headers in (a, b):
        for role in ("physical", "psychological"):
            r = client.put(f"/v1/companions/{role}", headers=headers,
                           json={"name": "同一人设", "age": 7, "keywords": ["阅读"]})
            assert r.status_code == 200, r.text

    ja = client.post("/v1/companions/physical/book/start", headers=a,
                     json={"max_age": 7, "target_chars": 14000}).json()
    jb = client.post("/v1/companions/physical/book/start", headers=b,
                     json={"max_age": 7, "target_chars": 14000}).json()
    assert ja["book_id"] != jb["book_id"]
    assert ja["max_age"] == 7 and jb["max_age"] == 7

    # A continues; B's progress must not move.
    client.post("/v1/companions/physical/book/continue", headers=a, json={"max_chapters": 2})
    pa = client.get("/v1/companions/physical/book/progress", headers=a).json()
    pb = client.get("/v1/companions/physical/book/progress", headers=b).json()
    assert pa["total_chars"] > 0
    assert pb["total_chars"] == 0

    # Full age range 1..7 summaries present; App-facing payload has no long body.
    ages = [c["age"] for c in pa["chapters"]]
    assert ages == list(range(1, 8))
    assert all("text" not in c and "body" not in c for c in pa["chapters"])
