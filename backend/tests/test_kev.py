from datetime import datetime,timezone
import pytest
from app.services import kev


def feed():
    return dict(count=1,dateReleased='2026-01-01T00:00:00Z',vulnerabilities=[dict(cveID='CVE-2026-1234',
        vendorProject='Microsoft',product='Windows',vulnerabilityName='sample',shortDescription='example',
        requiredAction='Apply vendor updates',dateAdded=str(kev.today()),knownRansomwareCampaignUse='Known')])


async def test_kev_baseline_review(client,auth_headers,db_session,monkeypatch):
    base='/api/v1/intel'
    client.cookies.clear()
    assert (await client.get(base)).status_code==401
    async def get():
        return (await client.get(base,headers=auth_headers)).json()
    async def download(url):
        if 'www.cisa' in url:
            raise TimeoutError()
        return kev.parse(feed())
    monkeypatch.setattr(kev,'download',download)
    assert await kev.sync()
    result=await get()
    assert result['total']==1 and result['summary']['new']==0 and result['info']['source']=='GitHub'
    path=base+'/CVE-2026-1234/review'
    assert (await client.put(path,headers=auth_headers,json={'state':'doing','note':'review'})).status_code==200
    assert await kev.sync()
    assert (await get())['items'][0]['state']=='doing'
    async def broken(url):
        raise TimeoutError()
    monkeypatch.setattr(kev,'download',broken)
    assert not await kev.sync()
    result=await get()
    assert result['info']['failed'] and result['items'][0]['note']=='review'
    assert (await client.put(path,headers=auth_headers,json={'state':'bad'})).status_code==422


async def test_relevance_scope(client,db_session):
    from app.api.v1.intel import topics
    from app.models.asset import CIType,CIInstance
    from app.models.auth import User
    from app.services.asset_access import install
    t=CIType(code='ve_yewu_vserver',name='test')
    db_session.add(t)
    await db_session.flush()
    db_session.add(CIInstance(name='test',type_id=t.id,identity_key='demo',attributes={'os_version':'Windows'}))
    await db_session.flush()
    assert (await topics(db_session))['Windows']==1
    await install(db_session,User(id=9999,role='ops',username='sample'))
    assert not await topics(db_session)


def test_reject_partial():
    with pytest.raises(ValueError):
        kev.parse({**feed(),'count':2})



async def test_new_and_translate(client,auth_headers,monkeypatch):
    import json
    from types import SimpleNamespace
    payload=feed()
    async def download(url):
        return kev.parse(payload)
    monkeypatch.setattr(kev,'download',download)
    assert await kev.sync()
    extra={**payload['vulnerabilities'][0],'cveID':'CVE-2026-1235'}
    payload['vulnerabilities'].append(extra)
    payload['count']=2
    assert await kev.sync()
    result=(await client.get('/api/v1/intel',headers=auth_headers,params={'scope':'new'})).json()
    assert result['total']==1 and result['items'][0]['cve']==extra['cveID']
    async def chat(messages,**kwargs):
        source=json.loads(messages[1]['content'])
        return SimpleNamespace(content=json.dumps(dict(items=[
            dict(cve=r['cve'],title='中文标题',summary='示例摘要',action='核对补丁') for r in source])))
    async def chain(db):
        return SimpleNamespace(chat=chat,clients=[])
    monkeypatch.setattr(kev,'get_llm_chain',chain)
    assert await kev.translate_batch()==2
    assert await kev.translate_batch()==0
    payload['vulnerabilities'][0]['requiredAction']='Updated'
    assert await kev.sync()
    assert await kev.translate_batch()==1
