from uuid import uuid4
from datetime import datetime, timezone, timedelta
import pytest
from fastapi.testclient import TestClient
from app import store
from app.main import app

@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB_PATH", str(tmp_path / "mori.sqlite3"))
    monkeypatch.delenv("MORI_COMPANION_URL", raising=False)
    monkeypatch.delenv("MORI_COMPANION_DEFAULT_PROVIDER", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    store.init_db()
    with TestClient(app) as c:
        yield c


def make_session(client: TestClient, name="语音用户") -> dict:
    r = client.post("/v1/session", json={"display_name": name, "timezone": "Asia/Shanghai"})
    assert r.status_code == 200, r.text
    return r.json()


def h(s: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {s['token']}"}



def test_mi_sync_and_revoke(client):
    token=h(make_session(client))
    day=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    records=dict(sleep=423,spo2=98,steps=4567,distance=1812,activity=25,heart_rate=75,resting_hr=62,calories=260)
    assert client.post('/v1/health/connect',headers=token,json=dict(provider='health_connect',
        source_name='Mi Fitness',authorized_scopes=list(records),physical_access=True,psychological_access=False)).is_success
    data=[dict(day=day,source='wearable',source_name='Mi Fitness synthetic test',
               external_id='mi-'+k,metric_key=k,value=v) for k,v in records.items()]
    def sync(items):
        return client.post('/v1/health/sync',headers=token,json=dict(records=items)).json()
    assert sync(data)['accepted']==8
    assert sync(data)['unchanged']==8
    assert sync([dict(data[0],source='demo',value=33)])['updated']==0
    for period in ('daily','monthly','yearly'):
        r=client.get('/v1/reports/'+period,headers=token)
        assert r.is_success and '423' in r.text
    assert client.post('/v1/health/revoke',headers=token,json={}).is_success
    assert not sync(data)['ok']
    assert '423' not in client.get('/v1/reports/daily',headers=token).text

def test_meal_scope_and_retries(client):
    first=h(make_session(client,'a'))
    second=h(make_session(client,'b'))
    day=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    meal=dict(id=str(uuid4()),day=day,slot='午餐',name='米饭',amount=100,
              nutrients=dict(kcal=116,protein=2,carbs=25,fat=0))
    def read(token):
        return client.get('/v1/meals/log',params=dict(day=day),headers=token).json()
    for _ in range(2):
        assert client.post('/v1/meals/log',headers=first,json=meal).is_success
    assert read(first)['totals']['kcal']==116 and read(second)['items']==[]
    meal['amount']=150
    assert client.post('/v1/meals/log',headers=first,json=meal).is_success
    assert 'nutrition' in client.get('/v1/reports/daily',headers=first).text
    assert '米饭' in client.get('/v1/diaries/physical',headers=first).text
    url='/v1/meals/log/'+meal['id']+'/delete'
    client.post(url,headers=second)
    assert read(first)['items'][0]['amount']==150
    client.post(url,headers=first)
    assert read(first)['items']==[]
    assert client.post('/v1/meals/log',headers=first,json=meal).status_code==409

@pytest.mark.parametrize('mode',['physical','psychological','group'])
def test_voice_journal_anchor(client,mode):
    token=h(make_session(client))
    tr=client.post('/v1/voice/transcribe',files={'audio':('v.wav',b'RIFF'+bytes(4)+b'WAVE'+bytes(64),'audio/wav')},headers=token).json()
    req=dict(transcript_id=tr['id'],request_id=str(uuid4()),mode=mode,edited_text='今天跑步了，我累了，拜拜')
    result=client.post('/v1/voice/transcript/confirm',json=req,headers=token).json()
    assert bool(result['journal_anchor_id'])==(mode!='group')
    if mode!='group':
        entry=client.post('/v1/journal/generate',headers=token,json=dict(role=mode,anchor_id=result['journal_anchor_id']))
        assert entry.is_success and entry.json()['summary']
