"""用户与角色管理接口（需 user.manage 权限）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.exceptions import BizError
from app.services import rbac_service

from typing import Literal
from sqlalchemy import select, delete, func
from app.models.rbac import Role
from sqlalchemy.exc import IntegrityError
from app.models.asset import AssetGrant, CIType, CIChangeLog
from app.models.auth import User
from app.resource_access import Rules, Scope, validate_scope
from app.services.menu_access import options
from app.services.menu_access import MenuAccess, menu_key
from app.services.asset_audit import encode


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
    counts = {k:n for k,n in await db.execute(select(User.role,func.count()).group_by(User.role))}
    return {
        "items": [dict(rbac_service.serialize_role(r), members=counts.get(r.code,0)) for r in roles],
        "permission_groups": rbac_service.permissions_by_group(),
        "required": sorted(BASE_READS),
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
    scopes = {x.user_id: x.rules for x in await db.scalars(select(Scope))}
    counts = {}
    for uid in await db.scalars(select(AssetGrant.user_id)):
        counts[uid] = counts.get(uid, 0) + 1
    for u, item in zip(users, items):
        item['asset_count'] = counts.get(u.id, 0)
        item['limited'] = u.id in scopes
        item['menu_count'] = sum(i['checked'] for i in await options(db,u,item['limited']))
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


class AssetAccessIn(BaseModel):
    grants: dict[int, Literal["read","write"]]


@router.get("/{uid}/asset-access")
async def read_asset_access(uid: int,db: AsyncSession=Depends(get_db),
                            actor=Depends(require_permission("user.manage"))):
    target=await db.get(User,uid)
    if not target:
        raise BizError("账号不存在",http_status=404)
    grants=await db.scalars(select(AssetGrant).filter_by(user_id=uid))
    return {"grants":{g.type_id:g.access for g in grants},
            "can_write":await rbac_service.has_permission(db,target,"asset.edit")}


@router.put("/{uid}/asset-access")
async def save_asset_access(uid:int,payload:AssetAccessIn,db:AsyncSession=Depends(get_db),
                            actor=Depends(require_permission("user.manage"))):
    await apply_assets(uid, payload, db, actor)
    await db.commit()
    return {"ok": True}


async def apply_assets(uid, payload, db, actor):
    target=await db.get(User,uid,with_for_update=True)
    if not target or target.role=="super_admin":
        raise BizError("目标用户不存在或为超级管理员")
    if "write" in payload.grants.values() and not await rbac_service.has_permission(db,target,"asset.edit"):
        raise BizError("当前角色仅支持只读授权")
    models={t.id:t.name for t in await db.scalars(select(CIType))}
    if set(payload.grants)-models.keys():
        raise BizError("资产模型已变化，请刷新后重试")
    old={g.type_id:g.access for g in await db.scalars(select(AssetGrant).filter_by(user_id=uid))}
    if old!=payload.grants:
        await db.execute(delete(AssetGrant).where(AssetGrant.user_id==uid))
        db.add_all([AssetGrant(user_id=uid,type_id=k,access=v) for k,v in payload.grants.items()])
        def describe(entries):
            return encode("授权",{f"{models[k]} #{k}":"读写" if v=="write" else "只读" for k,v in entries.items()})
        db.add(CIChangeLog(ci_id=0,ci_name=target.username,ci_type="资产授权",action="update",
            operator=actor.username,field="资产授权",old_value=describe(old),new_value=describe(payload.grants)))



class MenuAccessIn(BaseModel):
    menus: list[str] = Field(max_length=50)


async def menu_target(db, uid, lock=False):
    from app.resource_access import Scope
    from app.services.menu_access import options
    target = await db.get(User, uid, with_for_update=lock)
    if not target:
        raise BizError('用户不存在', http_status=404)
    if target.role == 'super_admin':
        raise BizError('超级管理员拥有全部菜单权限', http_status=400)
    limited = await db.get(Scope, uid) is not None
    return target, await options(db, target, limited)


@router.get('/{uid}/menu-access')
async def read_menus(uid: int, db: AsyncSession = Depends(get_db),
                     actor=Depends(require_permission('user.manage'))):
    _, items = await menu_target(db, uid)
    return {'items': items}


@router.put('/{uid}/menu-access')
async def save_menus(uid: int, payload: MenuAccessIn, db: AsyncSession = Depends(get_db),
                     actor=Depends(require_permission('user.manage'))):
    await apply_menus(uid, payload, db, actor)
    await db.commit()
    return {"ok": True}


async def apply_menus(uid, payload, db, actor):
    target, items = await menu_target(db, uid, True)
    selected = set(payload.menus)
    editable = {i['key'] for i in items if not i['reason']}
    if selected - editable:
        raise BizError('菜单无效或超出角色及资源权限，请刷新后重试', http_status=400)
    record = await db.get(MenuAccess, uid)
    values = dict(record.overrides) if record else {}
    limited = await db.get(Scope, uid) is not None
    for key in editable:
        values[menu_key(key, limited)] = key in selected
    if record:
        record.overrides = values
    else:
        db.add(MenuAccess(user_id=uid, overrides=values))
    import logging
    logging.getLogger(__name__).info('菜单授权 operator=%s user=%s menus=%s', actor.id, uid, sorted(selected))



class AccessIn(AssetAccessIn, MenuAccessIn):
    rules: Rules | None
    revision: str


async def snapshot(db, target):
    import hashlib
    import json
    scope = await db.get(Scope, target.id)
    grants = await db.scalars(select(AssetGrant).filter_by(user_id=target.id))
    data = dict(role=target.role, rules=scope.rules if scope else None,
                grants={g.type_id:g.access for g in grants},
                items=await options(db, target, scope is not None),
                alternate=await options(db, target, scope is None),
                permissions=await rbac_service.permissions_of(db, target))
    data['revision'] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return data


@router.get('/{uid}/access')
async def read_access(uid:int, db:AsyncSession=Depends(get_db),
                      actor=Depends(require_permission('user.manage'))):
    target, _ = await menu_target(db, uid)
    return await snapshot(db, target)


@router.put('/{uid}/access')
async def update_access(uid:int, payload:AccessIn, db:AsyncSession=Depends(get_db),
                        actor=Depends(require_permission('user.manage'))):
    target, _ = await menu_target(db, uid, True)
    current = await snapshot(db, target)
    if current['revision'] != payload.revision:
        raise BizError('权限已变化，请重新打开设置', http_status=409)
    scope = await db.get(Scope, uid)
    if payload.rules is None:
        if scope:
            await db.delete(scope)
    elif not scope or Rules(**scope.rules) != payload.rules:
        await validate_scope(db, payload.rules)
        await db.merge(Scope(user_id=uid, rules=payload.rules.model_dump()))
    await db.flush()
    await apply_assets(uid, payload, db, actor)
    await apply_menus(uid, payload, db, actor)
    await db.commit()
    return {'ok': True}


BASE_READS = {'asset.view', 'log.view', 'kb.view', 'alert.view'}


class RoleInput(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default='', max_length=500)
    permissions: set[str]


class NewRole(RoleInput):
    code: str = Field(pattern=r'^[a-z][a-z0-9_]{1,31}$')


async def persist_role(db, role, body):
    name = body.name.strip()
    if not name or await db.scalar(select(Role.id).where(
        Role.code != role.code, func.lower(Role.name) == name.lower()
    )):
        raise BizError('角色名称为空或已存在', http_status=400)
    perms = body.permissions
    if 'user.manage' in perms or perms - rbac_service.PERMISSIONS.keys():
        raise BizError('包含不可分配的权限', http_status=400)
    if not BASE_READS <= perms:
        raise BizError('请保留基础查看权限', http_status=400)
    for child, parent in [('report.export','report.view'), ('config.edit','config.view'),
                          ('remediation.execute_high','remediation.execute')]:
        if child in perms and parent not in perms:
            raise BizError('请先选择' + rbac_service.permission_label(parent), http_status=400)
    role.name = name
    role.description = body.description.strip()
    role.permissions = sorted(perms)
    db.add(role)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise BizError('角色编码已存在', http_status=409) from None
    await db.refresh(role)
    return rbac_service.serialize_role(role)


@router.post('/roles')
async def add_role(body: NewRole, db: AsyncSession=Depends(get_db),
                   actor=Depends(require_permission('user.manage'))):
    if body.code in rbac_service.ROLE_PRESETS or await rbac_service.get_role(db, body.code):
        raise BizError('角色编码已存在', http_status=409)
    return await persist_role(db, Role(code=body.code, builtin=False), body)


@router.put('/roles/{code}')
async def edit_role(code: str, body: RoleInput, db: AsyncSession=Depends(get_db),
                    actor=Depends(require_permission('user.manage'))):
    role = await db.scalar(select(Role).filter_by(code=code).with_for_update())
    if not role:
        raise BizError('角色不存在', http_status=404)
    # Built-in templates follow the shipped role definitions.
    if role.builtin or code in rbac_service.ROLE_PRESETS:
        raise BizError('内置角色请复制后修改', http_status=403)
    return await persist_role(db, role, body)


@router.get('/roles/{code}/members')
async def role_members(code: str, db: AsyncSession=Depends(get_db),
                       actor=Depends(require_permission('user.manage'))):
    if not await rbac_service.get_role(db, code):
        raise BizError('角色不存在', http_status=404)
    users = await db.scalars(select(User).filter_by(role=code).order_by(User.username))
    return [dict(username=u.username, display_name=u.display_name, enabled=u.enabled,
                 auth_source=u.auth_source) for u in users]
