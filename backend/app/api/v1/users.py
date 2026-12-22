"""用户与角色管理接口（需 user.manage 权限）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.exceptions import BizError
from app.services import rbac_service

router = APIRouter(prefix="/users", tags=["users"])


class UserCreateIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    role: str = "guest"
    display_name: str = ""
    email: str = ""
    enabled: bool = True


class UserUpdateIn(BaseModel):
    role: str | None = None
    display_name: str | None = None
    email: str | None = None
    enabled: bool | None = None


class PasswordResetIn(BaseModel):
    new_password: str = Field(..., min_length=6, max_length=128)


@router.get("/roles", summary="角色列表与权限说明")
async def list_roles(
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_permission("user.manage")),
) -> dict:
    roles = await rbac_service.list_roles(db)
    return {
        "items": [rbac_service.serialize_role(r) for r in roles],
        "permission_groups": rbac_service.permissions_by_group(),
    }


@router.get("", summary="用户列表")
async def list_users(
    keyword: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_permission("user.manage")),
) -> dict:
    users, total = await rbac_service.list_users(db, keyword, page, page_size)
    items = [
        rbac_service.serialize_user(u, await rbac_service.role_name(db, u.role))
        for u in users
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("", summary="新建用户")
async def create_user(
    body: UserCreateIn,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_permission("user.manage")),
) -> dict:
    try:
        user = await rbac_service.create_user(
            db, username=body.username, password=body.password, role=body.role,
            display_name=body.display_name, email=body.email, enabled=body.enabled,
        )
    except ValueError as exc:
        raise BizError(str(exc), code="invalid", http_status=400) from exc
    return rbac_service.serialize_user(
        user, await rbac_service.role_name(db, user.role)
    )


@router.put("/{user_id}", summary="修改用户角色/资料/启停")
async def update_user(
    user_id: int,
    body: UserUpdateIn,
    db: AsyncSession = Depends(get_db),
    operator=Depends(require_permission("user.manage")),
) -> dict:
    user = await rbac_service.get_user(db, user_id)
    if user is None:
        raise BizError("用户不存在", code="not_found", http_status=404)
    try:
        user = await rbac_service.update_user(
            db, user, operator=operator.username, role=body.role,
            display_name=body.display_name, email=body.email, enabled=body.enabled,
        )
    except ValueError as exc:
        raise BizError(str(exc), code="invalid", http_status=400) from exc
    return rbac_service.serialize_user(
        user, await rbac_service.role_name(db, user.role)
    )


@router.put("/{user_id}/password", summary="重置用户密码")
async def reset_password(
    user_id: int,
    body: PasswordResetIn,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_permission("user.manage")),
) -> dict:
    user = await rbac_service.get_user(db, user_id)
    if user is None:
        raise BizError("用户不存在", code="not_found", http_status=404)
    if user.auth_source == "ad":
        raise BizError("AD 域账号的密码由域控管理，无法在本系统重置",
                       code="invalid", http_status=400)
    try:
        await rbac_service.reset_password(db, user, body.new_password)
    except ValueError as exc:
        raise BizError(str(exc), code="invalid", http_status=400) from exc
    return {"ok": True}
