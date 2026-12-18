"""Run against disposable localhost services. No real records, keys or chat logged."""
import sys
import httpx


def check(base):
    with httpx.Client(base_url=base, timeout=70, trust_env=False) as client:
        def post(path, **body):
            r = client.post('/v1/' + path, json=body)
            print(path, r.status_code, flush=True)
            r.raise_for_status()
            return r.json()
        token = post('session', display_name='小岛验收', timezone='Asia/Shanghai')['token']
        client.headers['Authorization']='Bearer ' + token
        post('companions/animals/select', physical_animal='06', psychological_animal='14')
        def get(path):
            return client.get('/v1/' + path).raise_for_status().json()
        assert {c['name'] for c in get('companions')['items']} == {'牙牙','石崽'}
        island = get('island')
        assert len(island['locations']) == 16
        print('island',island['date'],len(island['events']))
        entry = post('journal/entries',day=island['date'],request_id='manual',summary='午间散步',
                     feelings='特别开心',todos=[])
        assert entry['mode_used']=='manual' and get('island')['weather']=='彩虹'
        print('rss records',sum(t['source']=='rss' for t in get('topics')['items']))
        for i,(role,content) in enumerate([('physical','我是校园测试员。你叫什么，住在哪儿？'),
                                           ('psychological','今天和朋友画了一张小岛地图，很开心。你叫什么？'),
                                           ('psychological','我累了，拜拜')]):
            reply=post('chat/'+role+'/turn',text=content,request_id='r11-smoke-'+str(i))
            print(role,reply['mode_used'],len(reply['messages']),flush=True)
        assert reply['journal_anchor_id']
        journal=post('journal/generate',role=role,anchor_id=reply['journal_anchor_id'])
        print('journal mode',journal['mode_used'],'length',len(journal['summary']))
        assert journal['id'] in {j['id'] for j in get('journal/calendar/'+island['date'][:7])['entries']}
        assert post('journal/generate',role=role,anchor_id=reply['journal_anchor_id'])['id']==journal['id']


if __name__ == "__main__":
    check("http://127.0.0.1:"+str(int(sys.argv[1]) if len(sys.argv)>1 else 8110))
