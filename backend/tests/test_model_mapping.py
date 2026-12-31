from sqlalchemy import select,func
from app.services import model_mapping as m, asset_service as a, asset_sync_service as sync
from app.models.asset import CIType,CIInstance,MonitorBinding


async def test_mapped_sync(db_session):
    db=db_session
    for code in ("ve_server","ve_oa_vserver","ve_yewu_vserver","ve_oa_mssql"):
        db.add(CIType(code=code,identity_attr="name",name=code))
    await db.commit()
    await a.ensure_builtin_types(db)
    assert not await a.get_type_by_code(db,"server")
    ip="192.0.2.15"
    record={"host_id":"123","ip":ip,"host":"vm-a"}
    result=await m.reconcile(db,"zabbix",[record])
    assert result["pending"]==1 and not await db.scalar(select(CIInstance.id))
    vm=await a.create_instance(db,dict(name="vm-a",type_code="ve_oa_vserver",attributes={"vserver_ip":ip}))
    result=await m.reconcile(db,"zabbix",[record])
    assert result["updated"]==1
    assert (await db.scalar(select(MonitorBinding))).ci_id==vm["id"]
    await a.create_instance(db,dict(name="DB",type_code="ve_oa_mssql",attributes={"db_ip":ip}))
    assert await sync.infer_relations(db)==1
    assert await sync.infer_relations(db)==0
    await a.create_instance(db,dict(name="vm-b",type_code="ve_yewu_vserver",attributes={"vserver_ip":ip}))
    result=await m.reconcile(db,"vcenter",[{"mor":"vm-1","guest_ip":ip}])
    assert result["pending"]==1 and result["created"]==0
    assert await db.scalar(select(func.count(MonitorBinding.id)))==2
    assert m.ips("ve_server",{"private_ip":'["192.0.2.15"]'})=={ip}


async def test_binding_api(client,auth_headers,db_session):
    from app.services import biz_impact_service
    db=db_session
    for code in ("ve_server","ve_yewu_vserver","ve_oa_network"):
        db.add(CIType(code=code,identity_attr="name",name=code))
    await db.commit()
    host=await a.create_instance(db,dict(type_code="ve_server",name="host",attributes={"private_ip":["192.0.2.2"]}))
    vm=await a.create_instance(db,dict(type_code="ve_yewu_vserver",name="testvm",attributes={"vserver_ip":"192.0.2.2"}))
    await a.create_instance(db,dict(type_code="ve_oa_network",name="nat",attributes={"vserver_ip":"192.0.2.2","internet_port":"443"}))
    assert (await a.get_instance_detail(db,vm["id"]))["open_ports"][0]["public_port"]=="443"
    await m.reconcile(db,"vcenter",[{"mor":"test-1","guest_ip":"192.0.2.9"}])
    url="/api/v1/assets/monitor-bindings"
    response=await client.get(url,headers=auth_headers)
    assert response.status_code==200,response.text
    url+="/"+str(response.json()["items"][0]["id"])
    assert (await client.put(url,headers=auth_headers,json={"ci_id":host["id"]})).status_code==400
    assert (await client.put(url,headers=auth_headers,json={"ci_id":vm["id"]})).status_code==200
    db.expire_all()
    assert (await biz_impact_service.find_host_ci(db,"","192.0.2.9")).id==vm["id"]
    assert await biz_impact_service.find_host_ci(db,"","192.0.2.2") is None
    assert (await client.put(url,headers=auth_headers,json={"ci_id":None})).status_code==200
    assert (await a.list_changes(db,category="监控映射"))["total"]==2
