async def test_rack_safety(client, auth_headers, db_session):
    from app.services import asset_service
    await asset_service.ensure_builtin_types(db_session)
    a,b = [(await asset_service.create_instance(db_session,dict(type_code="server",name=n)))["id"]
           for n in ("A","B")]
    base="/api/v1/assets"
    racks=base+"/dcim/racks"
    async def call(method,path,body=None,ok=True):
        r=await client.request(method,path,json=body,headers=auth_headers)
        assert r.status_code in ((200,) if ok else (400,409)),r.text
        return r.json()
    x,y=[(await call("POST",racks,dict(name=n,units=8)))["id"] for n in ("X","Y")]
    async def mount(cid,rid,u,h,prev=None,ok=True):
        await call("PUT",base+f"/dcim/devices/{cid}",dict(rack_id=rid,start_u=u,height=h,previous_rack=prev),ok)
    await mount(a,x,7,2)
    await call("PUT",base+f"/dcim/devices/{a}",dict(rack_id=x,start_u=2,height=2,previous_rack=x,previous_start=6),False)
    await mount(a,y,1,1,ok=False)
    await mount(b,x,6,2,ok=False)
    await mount(b,x,8,2,ok=False)
    await call("PUT",racks+f"/{x}",dict(name="X",units=7),False)
    await call("DELETE",racks+f"/{x}",ok=False)
    await call("DELETE",base+f"/instances/{a}",ok=False)
    await call("POST",base+"/instances/bulk-delete",dict(ids=[a,b]),False)
    await mount(a,y,2,2,x)
    await mount(b,x,7,2)
    await call("DELETE",base+f"/dcim/devices/{a}?rack_id={y}")
    await call("DELETE",racks+f"/{y}")
    assert (await call("GET",base+f"/instances/{a}"))["name"]=="A"
    assert (await call("GET",racks))[0]["devices"][0]["ci_id"]==b


async def test_asset_link_roundtrip(client, auth_headers, db_session):
    from app.models.ipam import IPAddress
    from app.services import asset_service
    await asset_service.ensure_builtin_types(db_session)
    ip = "192.0.2.15"
    db_session.add(IPAddress(ip=ip,subnet_id=1,status="used"))
    row = await asset_service.create_instance(db_session,dict(type_code="server",name="example-node",attributes={"primary_ip":ip}))
    path = "/api/v1/assets"
    get = lambda url: client.get(url,headers=auth_headers)
    detail = (await get(path+"/instances/"+str(row["id"]))).json()
    assert detail["ips"]==[ip] and detail["addresses"][0]["status"]=="used"
    reverse = (await get(path+"/lookup?ip="+ip)).json()["items"]
    assert reverse[0]["id"]==row["id"] and reverse[0]["match_type"]=="ip"
    assert (await get("/api/v1/alerts?host_ip="+ip)).status_code==200


async def test_model_catalog(client, auth_headers, db_session):
    from app.services import asset_service
    await asset_service.ensure_builtin_types(db_session)
    root = "/api/v1/assets/types"
    catalog = (await client.get(root+"?include_attributes=true",headers=auth_headers)).json()
    for model in catalog:
        expected = await asset_service.list_attributes(db_session,model["id"])
        assert model["attributes"] == expected


async def test_imported_device_move(client,auth_headers,db_session):
    from app.models.asset import CIInstance,CIType,CIRelationType
    cabinet=CIType(code='ve_dcim_rack',name='机柜')
    host=CIType(code='ve_server',name='物理机')
    db_session.add_all([cabinet,host])
    await db_session.flush()
    server=CIInstance(type_id=host.id,name='server',identity_key='S')
    cabinets=[CIInstance(type_id=cabinet.id,name=n,identity_key=n) for n in ('A','B')]
    db_session.add_all([server,*cabinets,CIRelationType(code='ve_rel_27',src_type=cabinet.id,
        dst_type=host.id,name='安装',cardinality='1:n')])
    await db_session.commit()
    root='/api/v1/assets'
    path=root+'/dcim/devices/'+str(server.id)
    x,y=[(await client.post(root+'/dcim/racks',headers=auth_headers,json=dict(name=n,units=8))).json()['id'] for n in ('A','B')]
    async def detail(obj):
        return (await client.get(root+'/instances/'+str(obj.id),headers=auth_headers)).json()
    for previous,rid,u in [(None,x,2),(x,x,4),(x,y,7)]:
        result=await client.put(path,headers=auth_headers,json=dict(previous_rack=previous,rack_id=rid,start_u=u,height=2))
        assert result.status_code==200,result.text
        row=await detail(server)
        assert row['attributes']['u_start']==u and row['attributes']['u_count']==2
        assert [r['src_id'] for r in row['relations']]==[cabinets[int(rid==y)].id]
    assert (await detail(cabinets[0]))['attributes']['free_u_count']==8
    assert (await detail(cabinets[1]))['attributes']['free_u_count']==6
    assert (await client.delete(path+'?rack_id='+str(y),headers=auth_headers)).status_code==200
    row=await detail(server)
    assert not row['relations'] and 'u_start' not in row['attributes']
