"""AD 域认证：通过 LDAP/AD 绑定校验域账号，并自动同步用户信息。

登录策略：先校验本地密码，失败后再尝试 AD 域认证；域控不可用时静默回退本地，
保证域控故障时超级管理员仍能登录系统。

支持两种绑定方式：
1. 服务账号模式：配置服务账号 DN + 密码，先搜索用户 DN，再用用户密码绑定；
2. DN 模板模式：服务账号 DN 写成带占位符的模板（如 cn={},ou=vpn,dc=hdks,dc=cn），
   用登录用户名替换后直接绑定，无需服务账号。
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError
from app.core.security import hash_password
from app.models.auth import User
from app.models.constants import AD_PROVIDER, CFG_AUTH
from app.services import auth_service, config_service, rbac_service

logger = logging.getLogger(__name__)

# 默认按 sAMAccountName 精确匹配域账号
DEFAULT_USER_FILTER = "(&(objectClass=user)(sAMAccountName={username}))"
DEFAULT_TIMEOUT = 5

# 域账号白名单：同时避免把特殊字符带入 DN / LDAP 过滤器
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")


class AdUnavailableError(Exception):
    """域控不可达或配置错误（触发本地密码兜底）。"""


async def get_config(db: AsyncSession, only_enabled: bool = True) -> dict[str, Any] | None:
    """读取 AD 认证配置（已解密的明文 settings）。"""
    row = await config_service.get_config_by_provider(db, CFG_AUTH, AD_PROVIDER)
    if row is None:
        return None
    if only_enabled and not row.enabled:
        return None
    return config_service.decrypt_settings(row) or {}


def _normalize_timeout(cfg: dict[str, Any]) -> int:
    """ldap3 的 socket 超时只接受整数，浮点数会触发 struct.error。"""
    try:
        return max(2, int(float(cfg.get("timeout") or DEFAULT_TIMEOUT)))
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT


def _build_server(url: str, timeout: int):
    from ldap3 import NONE, Server

    raw = (url or "").strip()
    if not raw:
        raise ValueError("未配置 AD 域控地址")
    use_ssl = raw.lower().startswith("ldaps://")
    rest = raw.split("://", 1)[1] if "://" in raw else raw
    host, _, port = rest.rstrip("/").partition(":")
    try:
        port_num = int(port) if port else (636 if use_ssl else 389)
    except ValueError as exc:
        raise ValueError(f"域控端口不合法：{port}") from exc
    if not host:
        raise ValueError("域控地址不合法，请填写 ldap://IP:389 或 ldaps://IP:636")
    return Server(
        host=host,
        port=port_num,
        use_ssl=use_ssl,
        get_info=NONE,
        connect_timeout=timeout,
    )


def _entry_value(entry, name: str):
    try:
        return entry[name].value
    except Exception:  # noqa: BLE001  属性不存在时按空处理
        return None


def _is_credential_error(exc: Exception) -> bool:
    """区分「账号或密码错误」与「域控不可达/配置错误」。"""
    name = type(exc).__name__
    return name in {
        "LDAPBindError",
        "LDAPPasswordIsMandatoryError",
        "LDAPInvalidCredentialsResult",
    }


def _escape_filter(value: str) -> str:
    """转义 LDAP 过滤器特殊字符（RFC4515）。"""
    out = value.replace("\\", "\\5c").replace("*", "\\2a").replace("(", "\\28")
    out = out.replace(")", "\\29").replace("\x00", "\\00")
    return out


def _collect_attributes(entry, info: dict[str, Any]) -> None:
    sam = _entry_value(entry, "sAMAccountName")
    if sam:
        info["username"] = str(sam)
    display = _entry_value(entry, "displayName")
    if display:
        info["display_name"] = str(display)
    mail = _entry_value(entry, "mail")
    if mail:
        info["email"] = str(mail)


def _authenticate_impl(cfg: dict[str, Any], username: str,
                       password: str) -> dict[str, Any] | None:
    from ldap3 import SIMPLE, Connection
    from ldap3.core.exceptions import LDAPException

    timeout = _normalize_timeout(cfg)
    server = _build_server(cfg.get("server_url") or "", timeout)
    bind_dn = (cfg.get("bind_dn") or "").strip()
    bind_password = cfg.get("bind_password") or ""
    base_dn = (cfg.get("base_dn") or "").strip()
    # 服务账号 DN 写成模板（含 {} 或 {username}）时，用登录用户名替换后直接绑定
    is_template = "{}" in bind_dn or "{username}" in bind_dn

    info: dict[str, Any] = {
        "username": username,
        "display_name": username,
        "email": "",
        "dn": "",
    }

    principals: list[str] = []
    if bind_dn and not is_template:
        # 服务账号模式：先搜索定位用户 DN，再用该 DN + 用户密码绑定验证
        if not base_dn:
            raise ValueError("配置了服务账号时必须填写 Base DN")
        if not bind_password:
            raise ValueError("配置了服务账号 DN 但未填写服务账号密码")
        user_filter = (cfg.get("user_filter") or DEFAULT_USER_FILTER).replace(
            "{username}", _escape_filter(username)
        )
        try:
            conn = Connection(
                server, user=bind_dn, password=bind_password,
                authentication=SIMPLE, auto_bind=True, receive_timeout=timeout,
            )
        except LDAPException as exc:
            raise AdUnavailableError(f"服务账号绑定失败：{exc}") from exc
        try:
            found = conn.search(
                base_dn, user_filter,
                attributes=["sAMAccountName", "displayName", "mail"],
                size_limit=1,
            )
            if not found or not conn.entries:
                return None
            entry = conn.entries[0]
            info["dn"] = entry.entry_dn
            _collect_attributes(entry, info)
        except LDAPException as exc:
            raise AdUnavailableError(f"域用户搜索失败：{exc}") from exc
        finally:
            conn.unbind()
        principals = [info["dn"]]
    else:
        # UPN / DN 模板依次尝试：AD 的 cn 通常是显示名，不等于登录账号
        domain = (cfg.get("domain") or "").strip()
        if domain:
            principals.append(f"{username}@{domain}")
        if is_template:
            template_dn = bind_dn.replace("{username}", username).replace("{}", username)
            principals.append(template_dn)
            info["dn"] = template_dn
        if not principals:
            raise ValueError("未配置域名，且服务账号 DN 不是模板，无法定位域账号")

    user_conn = None
    for candidate in principals:
        try:
            user_conn = Connection(
                server, user=candidate, password=password,
                authentication=SIMPLE, auto_bind=True, receive_timeout=timeout,
            )
            info["dn"] = info["dn"] or candidate
            break
        except LDAPException as exc:
            if _is_credential_error(exc):
                continue
            raise AdUnavailableError(f"连接 AD 域控失败：{exc}") from exc
    if user_conn is None:
        # 所有候选身份均验证失败：账号或密码错误
        return None

    # 模板/UPN 模式没有服务账号可搜索，尝试用已认证连接读取自身资料
    if not info["email"] or info["display_name"] == username:
        try:
            search_base = base_dn or ""
            if search_base:
                user_filter = (cfg.get("user_filter") or DEFAULT_USER_FILTER).replace(
                    "{username}", _escape_filter(info["username"])
                )
                if user_conn.search(
                    search_base, user_filter,
                    attributes=["sAMAccountName", "displayName", "mail"],
                    size_limit=1,
                ) and user_conn.entries:
                    info["dn"] = user_conn.entries[0].entry_dn
                    _collect_attributes(user_conn.entries[0], info)
        except LDAPException:
            pass  # 域控不允许普通用户搜索时忽略，不影响登录
    try:
        user_conn.unbind()
    except Exception:  # noqa: BLE001
        pass
    return info


def _authenticate_sync(cfg: dict[str, Any], username: str,
                       password: str) -> dict[str, Any] | None:
    if not _USERNAME_RE.match(username or ""):
        # 非法用户名直接判定失败，避免特殊字符进入 DN / 过滤器
        return None
    try:
        return _authenticate_impl(cfg, username, password)
    except (AdUnavailableError, ValueError):
        raise
    except Exception as exc:  # noqa: BLE001  ldap3 在部分网络栈下会抛非 LDAP 异常
        raise AdUnavailableError(f"连接 AD 域控失败：{exc}") from exc


async def authenticate(cfg: dict[str, Any], username: str,
                       password: str) -> dict[str, Any] | None:
    """在线程池中执行阻塞的 LDAP 绑定，避免阻塞事件循环。"""
    return await asyncio.to_thread(_authenticate_sync, cfg, username, password)


async def authenticate_login(db: AsyncSession, username: str,
                             password: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """登录场景：返回 (AD 用户信息, 配置)；未启用/失败/不可用返回 (None, None)。"""
    cfg = await get_config(db)
    if cfg is None:
        return None, None
    try:
        info = await authenticate(cfg, username, password)
    except AdUnavailableError as exc:
        logger.warning("AD 域控不可用，回退本地密码登录：%s", exc)
        return None, None
    except ValueError as exc:
        logger.warning("AD 域认证配置不完整：%s", exc)
        return None, None
    return (info, cfg) if info else (None, None)


async def test_credentials(db: AsyncSession, username: str,
                           password: str) -> tuple[bool, str, dict[str, Any] | None]:
    """配置页「测试」：用指定域账号验证绑定是否可用。"""
    cfg = await get_config(db, only_enabled=False)
    if cfg is None or not (cfg.get("server_url") or "").strip():
        raise BizError("AD 域认证尚未配置，请先填写并保存域控地址", http_status=400)
    if not _USERNAME_RE.match(username or ""):
        return False, "域账号格式不合法（仅支持字母、数字、点、下划线、短横线）", None
    try:
        info = await authenticate(cfg, username, password)
    except (AdUnavailableError, ValueError) as exc:
        return False, str(exc), None
    except Exception as exc:  # noqa: BLE001  兜底：任何异常都转成可读提示，不返回 500
        logger.exception("AD 域认证测试异常")
        return False, f"测试失败：{exc}", None
    if info is None:
        return False, "域账号或密码错误，或账号在 AD 中不存在", None
    return True, f"认证成功：{info['display_name']}（{info['username']}）", info


async def ensure_user(db: AsyncSession, info: dict[str, Any], cfg: dict[str, Any]) -> User:
    """按域控返回的账号同步资料，由登录接口统一提交。"""
    username = info["username"]
    existing = await auth_service.get_user_by_username(db, username)
    if existing is None:
        if not cfg.get("auto_create", True):
            raise BizError("该域账号尚未开通，请联系管理员", code="forbidden",
                           http_status=403)
        role = cfg.get("default_role") or "ops"
        if role not in rbac_service.ROLE_PRESETS:
            role = "ops"
        existing = User(
            username=info["username"],
            # AD 用户密码由域控校验，本地口令仅为占位随机值
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role=role,
            auth_source="ad",
            display_name=info.get("display_name") or info["username"],
            email=info.get("email") or "",
            enabled=True,
        )
        try:
            async with db.begin_nested():
                db.add(existing)
                await db.flush()
        except IntegrityError:
            # 并发首次登录时，另一个请求可能已创建该账号。
            existing = await auth_service.get_user_by_username(db, username)
            if existing is None:
                raise

    if existing.auth_source != "ad":
        raise BizError("域账号与本地账号同名，请联系管理员", code="forbidden", http_status=403)
    if not existing.enabled:
        raise BizError("账号已被禁用，请联系管理员", code="forbidden", http_status=403)
    if info.get("display_name"):
        existing.display_name = info["display_name"]
    if info.get("email"):
        existing.email = info["email"]
    return existing
