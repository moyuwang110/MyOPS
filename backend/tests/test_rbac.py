"""多用户 RBAC：角色播种、权限判定、越权拦截与账号启停。"""
from __future__ import annotations

import os


async def _login(client, username: str, password: str):
    # 登录会写入 httpOnly Cookie，鉴权优先取 Cookie；切换账号前清空避免串号
    client.cookies.clear()
    return await client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )


async def _create_user(client, headers, username: str, role: str,
                       password: str = "pass-123456", enabled: bool = True):
    resp = await client.post("/api/v1/users", headers=headers, json={
        "username": username, "password": password, "role": role,
        "display_name": username.upper(), "enabled": enabled,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_seed_roles_idempotent(db_session):
    """内置角色播种幂等，且超管权限覆盖全部权限点。"""
    from app.services import rbac_service
    await rbac_service.seed_roles(db_session)
    await rbac_service.seed_roles(db_session)
    roles = await rbac_service.list_roles(db_session)
    codes = {r.code for r in roles}
    assert codes == {"super_admin", "admin", "ops", "guest"}
    super_role = next(r for r in roles if r.code == "super_admin")
    assert set(super_role.permissions) == set(rbac_service.ALL_PERMISSIONS)
    # 运维工程师可发送告警通知，但不可修改系统配置
    ops_role = next(r for r in roles if r.code == "ops")
    assert "alert.notify" in ops_role.permissions
    assert "config.edit" not in ops_role.permissions


async def test_me_returns_role_and_permissions(client, auth_headers):
    resp = await client.get("/api/v1/auth/me", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["role"] == "super_admin"
    assert "user.manage" in data["permissions"]
    assert "alert.notify" in data["permissions"]


async def test_guest_cannot_manage_users_or_run_actions(client, auth_headers):
    await _create_user(client, auth_headers, "guest1", "guest")
    token = (await _login(client, "guest1", "pass-123456")).json()["access_token"]
    guest = {"Authorization": f"Bearer {token}"}

    assert (await client.get("/api/v1/users", headers=guest)).status_code == 403
    # 只读角色不能触发 AI 分析
    assert (await client.post("/api/v1/alerts/10001/analyze",
                              headers=guest)).status_code == 403
    # 只读角色不能推送告警通知（对齐 Zabbix 发送消息权限）
    assert (await client.post("/api/v1/reports/1/notify", headers=guest,
                              json={"channels": []})).status_code == 403
    # 只读角色可以查看告警
    assert (await client.get("/api/v1/alerts", headers=guest)).status_code == 200


async def test_ops_can_notify_but_not_edit_config(client, auth_headers):
    await _create_user(client, auth_headers, "ops1", "ops")
    token = (await _login(client, "ops1", "pass-123456")).json()["access_token"]
    ops = {"Authorization": f"Bearer {token}"}

    # 权限通过后因报告不存在返回 404，说明已通过鉴权
    resp = await client.post("/api/v1/reports/1/notify", headers=ops, json={"channels": []})
    assert resp.status_code == 404
    # 修改系统配置被拒绝
    resp = await client.put("/api/v1/configs/system", headers=ops, json={
        "auto_analysis": False, "before_minutes": 10, "after_minutes": 10,
        "log_keywords": "", "auto_notify_channels": [],
    })
    assert resp.status_code == 403
    # 用户管理不可见
    assert (await client.get("/api/v1/users", headers=ops)).status_code == 403


async def test_disabled_user_token_rejected(client, auth_headers):
    user = await _create_user(client, auth_headers, "temp1", "ops")
    token = (await _login(client, "temp1", "pass-123456")).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200

    # 切回管理员操作（清空 Cookie，避免继续沿用 temp1 的登录态）
    client.cookies.clear()
    resp = await client.put(f"/api/v1/users/{user['id']}", headers=auth_headers,
                            json={"enabled": False})
    assert resp.status_code == 200
    # 已有令牌立即失效
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 403
    # 禁用后无法登录（明确提示账号被禁用）
    resp = await _login(client, "temp1", "pass-123456")
    assert resp.status_code == 403
    assert "禁用" in resp.json()["message"]


async def test_last_super_admin_protected(client, auth_headers):
    users = (await client.get("/api/v1/users", headers=auth_headers)).json()["items"]
    admin = next(u for u in users if u["username"] == os.environ["ADMIN_USERNAME"])
    # 不能禁用自己
    resp = await client.put(f"/api/v1/users/{admin['id']}", headers=auth_headers,
                            json={"enabled": False})
    assert resp.status_code == 400
    # 不能把最后一个超管降级
    resp = await client.put(f"/api/v1/users/{admin['id']}", headers=auth_headers,
                            json={"role": "ops"})
    assert resp.status_code == 400


async def test_reset_password(client, auth_headers):
    user = await _create_user(client, auth_headers, "temp2", "guest")
    resp = await client.put(f"/api/v1/users/{user['id']}/password", headers=auth_headers,
                            json={"new_password": "new-pass-123"})
    assert resp.status_code == 200
    assert (await _login(client, "temp2", "pass-123456")).status_code == 401
    assert (await _login(client, "temp2", "new-pass-123")).status_code == 200


async def test_roles_catalog(client, auth_headers):
    resp = await client.get("/api/v1/users/roles", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert {r["code"] for r in data["items"]} <= {"super_admin", "admin", "ops", "guest"}
    labels = {i["code"] for g in data["permission_groups"] for i in g["items"]}
    assert "alert.notify" in labels


async def test_rename_user_refreshes_token(client, auth_headers):
    """JWT subject 是用户名，改名后需换发令牌，否则旧令牌会被判为非法用户。"""
    resp = await client.put("/api/v1/auth/profile", headers=auth_headers,
                            json={"username": "admin2"})
    assert resp.status_code == 200
    new_token = resp.json()["access_token"]
    client.cookies.clear()
    assert (await client.get("/api/v1/auth/me", headers=auth_headers)).status_code == 403
    me = await client.get("/api/v1/auth/me",
                          headers={"Authorization": f"Bearer {new_token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "admin2"


async def test_asset_audit_access(client, auth_headers):
    await _create_user(client, auth_headers, "audit_reader", "guest")
    root = "/api/v1/assets"
    groups = root + "/model-groups"
    created = await client.post(groups, headers=auth_headers, json={"name":"初始组"})
    assert created.status_code == 200, created.text
    path = groups + "/" + str(created.json()["id"])
    assert (await client.put(path, headers=auth_headers, json={"name":"更新组"})).status_code == 200
    assert (await client.post(groups, headers=auth_headers, json={"name":"更新组"})).status_code == 409
    logs = await client.get(root + "/changes", params={"category":"模型分组"})
    assert logs.status_code == 200
    assert logs.json()["total"] == 2
    event = logs.json()["items"][0]
    assert event["operator"] == "admin" and event["action"] == "update"
    assert "初始组" in event["old_value"] and "更新组" in event["new_value"]
    await _login(client, "audit_reader", "pass-123456")
    assert (await client.delete(path)).status_code == 403
    visible = await client.get(root + "/changes", params={"category":"模型分组"})
    assert visible.json()["total"] == 0
    client.cookies.clear()
    assert (await client.get(root + "/changes")).status_code == 401


async def test_asset_model_grants(client,auth_headers,db_session):
    from app.services import asset_service as service
    for k in ("server","app","database"):
        await service.create_type(db_session,dict(code=k,name="应用" if k=="app" else k))
    user=await _create_user(client,auth_headers,"modelops","ops")
    url=f"/api/v1/users/{user['id']}/asset-access"
    root="/api/v1/assets"
    types={t['code']:t['id'] for t in await service.list_types(db_session)}
    a,b,c=[(await service.create_instance(db_session,dict(name=k,type_code=k,attributes={})))["id"]
           for k in ("server","app","database")]
    await service.create_relation(db_session,dict(src_id=a,dst_id=c,relation_type="depends_on"))
    rack=(await client.post(root+"/dcim/racks",headers=auth_headers,json={"name":"A01","units":12})).json()
    assert (await client.put(root+f"/dcim/devices/{c}",headers=auth_headers,
        json={"rack_id":rack["id"],"start_u":1,"height":2})).status_code==200
    grants={str(types['server']):"write",str(types["app"]):"read"}
    assert (await client.put(url,headers=auth_headers,json={"grants":grants})).status_code==200
    assert (await client.get(url,headers=auth_headers)).json()["grants"]==grants
    await _login(client,"modelops","pass-123456")
    assert (await client.put(url,json={"grants":{}})).status_code==403
    assert {t["code"]:t["access"] for t in (await client.get(root+"/types?include_attributes=true")).json()}=={"server":"write","app":"read"}
    assert (await client.get(root+"/instances")).json()["total"]==2
    assert (await client.get(root+f"/instances/{c}")).status_code==404
    assert not (await client.get(root+f"/instances/{a}")).json()["relations"]
    devices=(await client.get(root+"/dcim/racks")).json()[0]["devices"]
    assert devices==[dict(ci_id=None,name="已占用",start_u=1,height=2)]
    assert (await client.get(root+"/model-groups")).status_code==200
    assert (await client.get(root+"/stats")).status_code==200
    assert not (await client.get(root+f"/graph?root_id={a}")).json()["edges"]
    assert (await client.get(root+"/lookup?keyword=database")).json()["total"]==0
    assert (await client.get(root+"/export?type_code=database")).status_code==404
    assert (await client.put(root+f"/instances/{a}",json={"owner":"ops"})).status_code==200
    assert (await client.put(root+f"/instances/{b}",json={"owner":"ops"})).status_code==403
    assert (await client.post(root+"/instances/bulk-delete",json={"ids":[a,b]})).status_code==403
    assert (await client.post(root+"/instances",json={"type_code":"database","name":"hidden"})).status_code==403
    assert (await client.post(root+"/sync")).status_code==403
    assert (await client.post(root+"/import?type_code=server",content="类型,名称\n应用,bad".encode())).status_code==403
    client.cookies.clear()
    assert (await client.put(url,headers=auth_headers,json={"grants":{}})).status_code==200
    await _login(client,"modelops","pass-123456")
    assert (await client.get(root+"/types")).json()==[]
    assert (await client.get(root+"/instances")).json()["total"]==0


async def test_custom_roles(client, auth_headers, db_session):
    from app.services import rbac_service
    from app.core.security import create_access_token
    await rbac_service.seed_roles(db_session)
    base='/api/v1/users/roles'
    data=(await client.get(base,headers=auth_headers)).json()
    body=dict(code='database_ops', name='数据库运维', permissions=data['required'])
    async def create(**kw):
        return await client.post(base,headers=auth_headers,json={**body,**kw})
    assert (await create(permissions=['user.manage']+body['permissions'])).status_code==400
    assert (await create()).status_code==200
    assert (await create()).status_code==409
    u=await _create_user(client,auth_headers,'dboperator',body['code'])
    client.cookies.clear()
    h={'Authorization':'Bearer '+create_access_token(u['username'])}
    assert (await client.get(base,headers=h)).status_code==403
    assert (await client.post(base,headers=h,json=body)).status_code==403
    assert (await client.get('/api/v1/configs',headers=h)).status_code==403
    assert (await client.put(base+'/ops',headers=auth_headers,json=body)).status_code==403
    path=base+'/'+body['code']
    members=(await client.get(path+'/members',headers=auth_headers)).json()
    assert [i['username'] for i in members]==['dboperator']
    assert (await client.get(path+'/members',headers=h)).status_code==403
    body['permissions'].append('alert.close')
    assert (await client.put(path,headers=auth_headers,json=body)).status_code==200
    await rbac_service.seed_roles(db_session)
    assert 'alert.close' in (await client.get('/api/v1/auth/me',headers=h)).json()['permissions']
