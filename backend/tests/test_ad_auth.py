"""AD 域认证：绑定校验、自动建号、角色默认值与本地兜底。"""
from __future__ import annotations

AD_SETTINGS = {
    "server_url": "ldap://dc.test.local:389",
    "domain": "test.local",
    "base_dn": "dc=test,dc=local",
    "bind_dn": "CN=svc,CN=Users,DC=test,DC=local",
    "bind_password": "svc-pass",
    "user_filter": "(&(objectClass=user)(sAMAccountName={username}))",
    "default_role": "ops",
    "auto_create": True,
    "timeout": 3,
}


async def _enable_ad(client, headers, **overrides) -> None:
    resp = await client.post("/api/v1/configs", headers=headers, json={
        "type": "auth",
        "provider": "ad",
        "name": "AD 域认证",
        "settings": {**AD_SETTINGS, **overrides},
        "enabled": True,
    })
    assert resp.status_code == 200, resp.text


def _fake_authenticate(ok_password: str = "ad-pass"):
    async def _auth(_cfg, username, password):
        if password != ok_password:
            return None
        return {
            "username": username,
            "display_name": "张三",
            "email": "zhangsan@test.local",
            "dn": f"CN={username},CN=Users,DC=test,DC=local",
        }
    return _auth


async def test_ad_login_auto_creates_ops_user(client, auth_headers, monkeypatch):
    await _enable_ad(client, auth_headers)
    from app.services import ad_service
    monkeypatch.setattr(ad_service, "authenticate", _fake_authenticate())

    resp = await client.post("/api/v1/auth/login",
                             json={"username": "zhangsan", "password": "ad-pass"})
    assert resp.status_code == 200, resp.text
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}
    client.cookies.clear()

    me = (await client.get("/api/v1/auth/me", headers=headers)).json()
    assert me["role"] == "ops"
    assert me["auth_source"] == "ad"
    assert me["display_name"] == "张三"
    # 运维工程师可发送告警通知
    assert "alert.notify" in me["permissions"]

    users = (await client.get("/api/v1/users", headers=auth_headers)).json()["items"]
    row = next(u for u in users if u["username"] == "zhangsan")
    assert row["auth_source"] == "ad"
    assert row["role"] == "ops"


async def test_ad_wrong_password_rejected(client, auth_headers, monkeypatch):
    await _enable_ad(client, auth_headers)
    from app.services import ad_service
    monkeypatch.setattr(ad_service, "authenticate", _fake_authenticate())
    resp = await client.post("/api/v1/auth/login",
                             json={"username": "zhangsan", "password": "bad-pass"})
    assert resp.status_code == 401


async def test_ad_unavailable_falls_back_to_local(client, auth_headers, monkeypatch):
    """域控不可达时本地超管仍可登录（兜底）。"""
    await _enable_ad(client, auth_headers)
    from app.services import ad_service

    async def _boom(_cfg, _username, _password):
        raise ad_service.AdUnavailableError("connection refused")

    monkeypatch.setattr(ad_service, "authenticate", _boom)
    import os
    resp = await client.post("/api/v1/auth/login", json={
        "username": "admin", "password": os.environ["ADMIN_PASSWORD"],
    })
    assert resp.status_code == 200


async def test_ad_auto_create_disabled(client, auth_headers, monkeypatch):
    await _enable_ad(client, auth_headers, auto_create=False)
    from app.services import ad_service
    monkeypatch.setattr(ad_service, "authenticate", _fake_authenticate())
    resp = await client.post("/api/v1/auth/login",
                             json={"username": "lisi", "password": "ad-pass"})
    assert resp.status_code == 403
    assert "尚未开通" in resp.json()["message"]


async def test_disabled_ad_user_cannot_login(client, auth_headers, monkeypatch):
    await _enable_ad(client, auth_headers)
    from app.services import ad_service
    monkeypatch.setattr(ad_service, "authenticate", _fake_authenticate())
    # 先登录建号
    await client.post("/api/v1/auth/login",
                      json={"username": "wangwu", "password": "ad-pass"})
    client.cookies.clear()
    users = (await client.get("/api/v1/users", headers=auth_headers)).json()["items"]
    row = next(u for u in users if u["username"] == "wangwu")
    await client.put(f"/api/v1/users/{row['id']}", headers=auth_headers,
                     json={"enabled": False})
    resp = await client.post("/api/v1/auth/login",
                             json={"username": "wangwu", "password": "ad-pass"})
    assert resp.status_code == 403
    assert "禁用" in resp.json()["message"]


async def test_ad_user_password_reset_rejected(client, auth_headers, monkeypatch):
    await _enable_ad(client, auth_headers)
    from app.services import ad_service
    monkeypatch.setattr(ad_service, "authenticate", _fake_authenticate())
    await client.post("/api/v1/auth/login",
                      json={"username": "zhaoliu", "password": "ad-pass"})
    client.cookies.clear()
    users = (await client.get("/api/v1/users", headers=auth_headers)).json()["items"]
    row = next(u for u in users if u["username"] == "zhaoliu")
    resp = await client.put(f"/api/v1/users/{row['id']}/password",
                            headers=auth_headers, json={"new_password": "new-pass-1"})
    assert resp.status_code == 400
    assert "域控" in resp.json()["message"]


async def test_ad_test_endpoint_requires_config(client, auth_headers):
    resp = await client.post("/api/v1/configs/ad/test", headers=auth_headers,
                             json={"username": "zhangsan", "password": "ad-pass"})
    assert resp.status_code == 400
    assert "尚未配置" in resp.json()["message"]


async def test_ad_test_endpoint_success(client, auth_headers, monkeypatch):
    await _enable_ad(client, auth_headers)
    from app.services import ad_service
    monkeypatch.setattr(ad_service, "authenticate", _fake_authenticate())
    resp = await client.post("/api/v1/configs/ad/test", headers=auth_headers,
                             json={"username": "zhangsan", "password": "ad-pass"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["user"]["email"] == "zhangsan@test.local"


def test_ad_timeout_and_url_parsing():
    """ldap3 的 socket 超时只接受整数，毫秒级 float 会触发 struct.error。"""
    from app.services import ad_service
    assert ad_service._normalize_timeout({"timeout": 5.0}) == 5
    assert ad_service._normalize_timeout({"timeout": "3"}) == 3
    assert isinstance(ad_service._normalize_timeout({}), int)

    server = ad_service._build_server("ldaps://10.0.0.5:636", 5)
    assert server.host == "10.0.0.5" and server.port == 636 and server.ssl is True
    server = ad_service._build_server("ldap://10.0.0.5", 5)
    assert server.port == 389 and server.ssl is False


def test_ad_username_guard():
    """非法用户名（含 DN/过滤器特殊字符）直接判定失败，防止注入。"""
    from app.services import ad_service
    cfg = {"server_url": "ldap://127.0.0.1:1", "timeout": 2}
    assert ad_service._authenticate_sync(cfg, "bad)(cn=*", "x") is None


async def test_ad_repeat_login_and_local_collision(client, auth_headers, monkeypatch):
    from app.services import ad_service

    await _enable_ad(client, auth_headers)

    async def authenticate(cfg, username, password):
        return await _fake_authenticate()(cfg, username.lower(), password)

    monkeypatch.setattr(ad_service, "authenticate", authenticate)
    for name, status in (("alice", 200), ("alice", 200), ("ALICE", 200), ("ADMIN", 403)):
        client.cookies.clear()
        response = await client.post("/api/v1/auth/login",
                                     json={"username": name, "password": "ad-pass"})
        assert response.status_code == status
        if status == 200:
            me = (await client.get("/api/v1/auth/me")).json()
            assert me["username"] == "alice"
            assert me["role"] == "ops"
