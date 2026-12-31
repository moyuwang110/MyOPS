"""公共依赖：JWT 鉴权；登出黑名单落库（重启/多副本均有效）。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import BizError
from app.core.security import decode_access_token
from app.models.auth import RevokedToken

bearer_scheme = HTTPBearer(auto_error=False)

TOKEN_COOKIE = "itops_token"


async def revoke_token(db: AsyncSession, jti: str, expires_at_ts: int | float | None) -> None:
    """登记登出令牌。过期时间取 JWT exp（缺失则置为当前时间，随启动清理移除）。"""
    if not jti:
        return
    if expires_at_ts:
        expires_at = datetime.fromtimestamp(int(expires_at_ts), tz=timezone.utc).replace(tzinfo=None)
    else:
        expires_at = datetime.utcnow()
    exists = await db.get(RevokedToken, jti)
    if exists is None:
        db.add(RevokedToken(jti=jti, expires_at=expires_at))
        await db.commit()


async def is_token_revoked(db: AsyncSession, jti: str) -> bool:
    if not jti:
        return False
    return await db.get(RevokedToken, jti) is not None


async def get_current_user(
    request: Request,
    cred: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> str:
    # 优先读取 httpOnly Cookie（防 XSS 窃取），回退到 Authorization 头（兼容旧客户端）
    token = request.cookies.get(TOKEN_COOKIE)
    if not token and cred is not None:
        token = cred.credentials
    if not token:
        raise BizError("未登录或登录已过期", code="unauthorized", http_status=401)
    try:
        payload = decode_access_token(token)
    except JWTError:
        raise BizError("登录令牌无效或已过期", code="unauthorized", http_status=401)
    username = payload.get("sub")
    jti = payload.get("jti", "")
    if not username:
        raise BizError("非法用户", code="forbidden", http_status=403)
    # 没有 jti 的旧 token 视为无效，强制重新登录（确保登出黑名单机制生效）
    if not jti:
        raise BizError("登录令牌无效或已过期", code="unauthorized", http_status=401)
    if await is_token_revoked(db, jti):
        raise BizError("登录已退出，请重新登录", code="unauthorized", http_status=401)
    # 账号被禁用后已有令牌立即失效
    from app.models.auth import User
    user = (await db.execute(
        select(User).where(User.username == username)
    )).scalar_one_or_none()
    if user is None or not user.enabled:
        raise BizError("账号不存在或已被禁用", code="forbidden", http_status=403)
    # 缓存到请求上下文，避免同一次请求重复查用户
    request.state.current_user = user
    from app.services.asset_access import install
    await install(db,user)
    from app.resource_access import Scope
    limited = user.role != "super_admin" and await db.get(Scope, user.id) is not None
    request.state.limited = limited
    endpoint = request.scope.get("endpoint")
    from app.services.menu_access import enforce
    await enforce(db, user, limited, endpoint)
    if getattr(endpoint, "__module__", "") == "app.api.v1.ipam" and request.method != "GET":
        from app.services.rbac_service import has_permission
        if limited or not await has_permission(db, user, "asset.edit"):
            raise BizError("无权修改 IP 资源", code="forbidden", http_status=403)
    if limited:
        from app.api.v1.auth import me, logout, change_password, update_profile
        from app.resource_access import desk, handle, performance, scoped_page
        module = getattr(endpoint, "__module__", "")
        # Shared modules retain their own per-operation role checks.
        shared = module in {"app.api.v1.assets", "app.api.v1.intel", "app.api.v1.logs", "app.api.v1.kb"}
        shared |= module in {"app.api.v1.ipam", "app.api.v1.dcim"} and request.method == "GET"
        if not shared and endpoint not in {me, logout, change_password, update_profile, desk, handle, performance, scoped_page}:
            raise BizError("当前账号仅可访问授权工作台", code="resource_limited", http_status=403)
    return username


async def get_current_user_obj(
    request: Request,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """返回当前登录用户的 ORM 对象（供权限校验与业务记录使用）。"""
    cached = getattr(request.state, "current_user", None)
    if cached is not None:
        return cached
    from app.models.auth import User
    user = (await db.execute(
        select(User).where(User.username == username)
    )).scalar_one_or_none()
    if user is None or not user.enabled:
        raise BizError("账号不存在或已被禁用", code="forbidden", http_status=403)
    request.state.current_user = user
    from app.services.asset_access import install
    await install(db,user)
    return user


def require_permission(perm: str):
    """权限依赖工厂：require_permission("alert.notify")。"""
    async def _checker(
        user=Depends(get_current_user_obj),
        db: AsyncSession = Depends(get_db),
    ):
        from app.services import rbac_service
        if not await rbac_service.has_permission(db, user, perm):
            raise BizError(
                f"缺少权限：{rbac_service.permission_label(perm)}",
                code="forbidden", http_status=403,
            )
        return user
    return _checker
