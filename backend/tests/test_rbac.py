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
