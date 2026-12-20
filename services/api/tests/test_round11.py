from tests.test_round6 import client, make_session, h
from app import island, store, context


def test_manual_journal_bindings_and_weather(client, monkeypatch):
    monkeypatch.setenv('MORI_NOW', '2026-12-18T13:30:00+08:00')
    owner, other = make_session(client), make_session(client)
    body = dict(day='2026-12-18', summary='看书', feelings='特别开心', request_id='new-abc',
                todos=[dict(id='a', title='写笔记', category_id='study', done=False)])
    def create(**kwargs):
        return client.post('/v1/journal/entries', headers=h(owner), json={**body, **kwargs})
    assert create(companion_message='伪造').status_code == 400
    assert create(todos=body['todos']*2).status_code == 400
    assert create(todos=[], summary='', feelings='').status_code == 400
    entry = create().json()
    assert entry['id'] == create().json()['id']
    assert entry['mode_used']=='manual' and not entry['companion_message']
    def calendar(who):
        return client.get('/v1/journal/calendar/2026-12',headers=h(who)).json()['entries']
    assert len(calendar(owner))==1 and not calendar(other)
    state = client.get('/v1/island',headers=h(owner)).json()
    assert state['weather']=='彩虹' and state['growth'][1]==1
    assert '特别开心' not in str(state)
    assert client.get('/v1/island',headers=h(other)).json()['weather']=='多云'


def test_manual_journal_book_role_and_retry(client):
    headers = h(make_session(client))
    def post(**values):
        return client.post("/v1/journal/entries", headers=headers, json=dict(
            day="2026-12-18", request_id="new-paper", summary="早睡", feelings="", todos=[], **values))
    assert post(role="animals").status_code == 400
    assert post().json()["role"] == "psychological"
    body = post(role="physical").json()
    assert body["role"] == "physical"
    assert post(role="physical").json()["id"] == body["id"]
    pages = client.get("/v1/journal/calendar/2026-12", headers=headers).json()["entries"]
    assert sorted(p["role"] for p in pages) == ["physical", "psychological"]


def test_rebuild_missing_selection_and_check_time(client, monkeypatch):
    monkeypatch.setenv('MORI_NOW', '2026-12-18T12:25:00+08:00')
    u=make_session(client)
    def select(x):
        r=client.post('/v1/companions/animals/select', headers=h(u),
                      json=dict(physical_animal=x,psychological_animal="14"))
        assert r.status_code==200
    select("06")
    with monkeypatch.context() as p:
        p.setattr(island,'schedule_user',lambda *args: None)
        select("07")
    island.schedule_all()
    state=client.get('/v1/island',headers=h(u)).json()
    assert all(e['time']<='12:25' for e in state['events'])
    assert any('07' in e['actors'] for e in state['events'])


def test_news_never_overflows_model_context(client):
    u=make_session(client)
    topics=[dict(id=str(i),demo=False) for i in range(60)]
    def assemble():
        return context.assemble(u,'psychological',request_id='test',text='hi',topic=None,
            share_summary=True,personas=[],open_tasks=[],reminders=[],today='2026-12-18',
            topic_candidates=topics)['topic_candidates']
    assert len(assemble())==12
    store.set_topic_settings(u['user_id'],False)
    assert not assemble()



def test_duplicate_writes_and_reselection(client,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv("MORI_NOW","2026-12-18T21:00:00+08:00")
    owner=h(make_session(client))
    def post(path, body):
        return client.post("/v1/companions/"+path, json=body,headers=owner).raise_for_status().json()
    selection = dict(physical_animal="06",psychological_animal="14")
    post("animals/select",selection)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows=list(pool.map(lambda _:post("physical/life-diary",{}),range(4)))
    assert rows == [rows[0]]*4
    post("animals/select",selection)
    assert post("physical/life-diary",{})==rows[0]
    monkeypatch.setenv("MORI_NOW","2026-12-19T15:00:00+08:00")
    current=post("animals/select",{**selection,"psychological_animal":"07"})
    assert current["physical"]["life_day"]==2 and current["psychological"]["life_day"]==1
    previous = client.get("/v1/island?date=2026-12-18",headers=owner).json()
    assert previous["pair"]==["06","14"]
    for e in previous["events"]:
        assert all(e["positions"][k]==e["region"] for k in e["actors"])
    latest=client.get("/v1/island",headers=owner).json()
    assert latest["pair"]==["06","07"] and len(latest["memories"])==9
