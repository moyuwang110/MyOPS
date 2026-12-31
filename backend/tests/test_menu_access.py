from app.core.security import create_access_token
from app.models.auth import User
from app.resource_access import Scope


async def test_toggle(client, db_session, auth_headers):
    client.cookies.clear()
    person = User(username='menu-test', role='ops', password_hash='unused')
    db_session.add(person)
    await db_session.commit()
    path = f'/api/v1/users/{person.id}/menu-access'
    headers = {'Authorization': 'Bearer ' + create_access_token(person.username)}
    intel = '/api/v1/intel'

    async def save(*keys):
        return await client.put(path, headers=auth_headers, json={'menus': list(keys)})

    async def profile():
        return (await client.get('/api/v1/auth/me', headers=headers)).json()['permissions']

    assert (await client.get(path, headers=headers)).status_code == 403
    assert (await client.put(path, headers=headers, json={'menus': ['intel']})).status_code == 403
    assert (await save('user.manage')).status_code == 400
    assert 'menu.intel' not in await profile() and 'menu.vms' in await profile()
    assert (await client.get(intel, headers=headers)).status_code == 403
    assert (await save('intel')).status_code == 200
    assert 'menu.intel' in await profile()
    assert (await client.get(intel, headers=headers)).status_code == 200
    assert (await client.post(intel + '/sync', headers=headers)).status_code == 403
    for url in ('/vmware/vms', '/reports'):
        assert (await client.get('/api/v1' + url, headers=headers)).status_code == 403
    db_session.add(Scope(user_id=person.id, rules={}))
    await db_session.commit()
    assert 'menu.apm' not in await profile()
    assert (await save('apm','intel')).status_code == 200
    assert 'menu.apm' in await profile()
    assert (await client.get(intel, headers=headers)).status_code == 200
    assert (await save()).status_code == 200
    assert 'menu.intel' not in await profile()
    assert (await client.get(intel, headers=headers)).status_code == 403
    assert (await client.put(intel + '/CVE-2026-1234/review', headers=headers,
                             json={'state':'doing'})).status_code == 403
    assert (await client.get(intel, headers=auth_headers)).status_code == 200


async def test_combined(client, auth_headers, db_session):
    person = User(username='combined',role='guest',password_hash='unused')
    db_session.add(person)
    await db_session.flush()
    db_session.add(Scope(user_id=person.id,rules={'handle':True}))
    await db_session.commit()
    url=f'/api/v1/users/{person.id}/access'
    async def read():
        return (await client.get(url,headers=auth_headers)).json()
    data=await read()
    payload=dict(revision=data['revision'],menus=['invalid'],grants={},rules=None)
    assert (await client.put(url,json=payload,headers=auth_headers)).status_code==400
    assert (await read())['rules']['handle']
    payload['menus']=['intel']
    assert (await client.put(url,json=payload,headers=auth_headers)).status_code==200
    assert (await read())['rules'] is None
    assert (await client.put(url,json=payload,headers=auth_headers)).status_code==409
    from app.resource_access import Rules
    assert Rules(handle=True).allows('ack')
    assert not Rules(handle=True,close=False).allows('close')


async def test_scoped_pages(client,auth_headers,db_session,monkeypatch):
    from app import resource_access as ra
    from app.models.report import Report
    person=User(username='scoped-pages',role='ops',password_hash='unused')
    db_session.add(person)
    await db_session.flush()
    db_session.add(Scope(user_id=person.id,rules={'hosts':['1']}))
    for hid in ['1','2']:
        alert=ra.Alert(host_id=hid,event_id=hid,host='host'+hid)
        db_session.add(alert)
        await db_session.flush()
        db_session.add(Report(alert_id=alert.id,markdown='report'+hid))
    await db_session.commit()
    async def fake(db): return None
    async def inventory(c): return [dict(id=i,name='host'+i,groups=[]) for i in ['1','2']]
    monkeypatch.setattr(ra,'get_zabbix_client',fake)
    monkeypatch.setattr(ra,'inventory',inventory)
    client.cookies.clear()
    headers={'Authorization':'Bearer '+create_access_token(person.username)}
    base='/api/v1/resources/pages/'
    url=f'/api/v1/users/{person.id}/access'
    d=(await client.get(url,headers=auth_headers)).json()
    assert not any(i['checked'] for i in d['items'])
    assert (await client.get(base+'reports',headers=headers)).status_code==403
    payload=dict(revision=d['revision'],menus=['reports','output','apm','vms'],rules=d['rules'],grants={})
    assert (await client.put(url,json=payload,headers=auth_headers)).status_code==200
    for key in payload['menus']:
        assert (await client.get(base+key+'?host=2',headers=headers)).status_code==403
    for key in ['reports','output']:
        response=await client.get(base+key,headers=headers)
        assert response.status_code==200 and 'host1' in response.text and 'host2' not in response.text
    assert (await client.get('/api/v1/reports',headers=headers)).status_code==403
