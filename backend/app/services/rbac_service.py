"""RBAC 服务：权限目录、内置角色预设、用户与角色管理。

权限模型对齐 Zabbix：告警通知推送（alert.notify）对应 Zabbix 用户角色中的
「Actions - Send messages to users」，默认仅超级管理员/管理员/运维工程师具备。
"""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.auth import User
from app.models.rbac import Role

logger = logging.getLogger(__name__)

# 权限目录：code -> (中文名, 所属分组)，用于接口报错与前端展示
PERMISSIONS: dict[str, tuple[str, str]] = {
    "alert.view": ("查看告警", "告警"),
    "alert.acknowledge": ("确认/忽略告警", "告警"),
    "alert.close": ("关闭告警", "告警"),
    "alert.notify": ("发送告警通知", "告警"),
    "alert.suppress": ("告警降噪/抑制", "告警"),
    "analysis.run": ("触发 AI 分析", "分析"),
    "remediation.plan": ("生成处置计划", "处置"),
    "remediation.execute": ("执行处置（低/中危）", "处置"),
    "remediation.execute_high": ("执行处置（高危）", "处置"),
    "kb.view": ("查看知识库", "知识库"),
    "kb.edit": ("编辑知识库", "知识库"),
    "kb.review": ("审核知识库", "知识库"),
    "asset.view": ("查看资产", "资产"),
    "asset.edit": ("编辑资产", "资产"),
    "config.view": ("查看系统配置", "系统"),
    "config.edit": ("修改系统配置", "系统"),
    "user.manage": ("用户与权限管理", "系统"),
    "report.view": ("查看分析报告", "报告"),
    "report.export": ("导出报告", "报告"),
    "log.view": ("日志查询", "日志"),
}

ALL_PERMISSIONS = list(PERMISSIONS)

_VIEW_ONLY = [
    "alert.view", "kb.view", "asset.view",
    "config.view", "report.view", "report.export", "log.view",
]

# 内置角色预设（Zabbix 风格分层）
ROLE_PRESETS: dict[str, dict] = {
    "super_admin": {
        "name": "超级管理员",
        "description": "全部权限，可管理用户与系统配置",
        "permissions": ALL_PERMISSIONS,
    },
    "admin": {
        "name": "管理员",
        "description": "除用户与权限管理外的全部权限",
        "permissions": [p for p in ALL_PERMISSIONS if p != "user.manage"],
    },
    "ops": {
        "name": "运维工程师",
        "description": "告警处置、发送告警通知、知识库维护与资产编辑；不可改系统配置、不可执行高危处置",
        "permissions": sorted(set(_VIEW_ONLY) | {
            "alert.acknowledge", "alert.close", "alert.notify", "alert.suppress",
            "analysis.run",
            "remediation.plan", "remediation.execute",
            "kb.edit", "kb.review",
            "asset.edit",
            "report.export",
        }),
    },
    "guest": {
        "name": "只读访客",
        "description": "只读查看告警、报告、资产、知识库与日志",
        "permissions": _VIEW_ONLY,
    },
}

DEFAULT_ROLE = "guest"


def permission_label(code: str) -> str:
    meta = PERMISSIONS.get(code)
    return meta[0] if meta else code


def permissions_by_group() -> list[dict]:
    """按分组输出权限目录，供前端角色说明展示。"""
    groups: dict[str, list[dict]] = {}
    for code, (label, group) in PERMISSIONS.items():
        groups.setdefault(group, []).append({"code": code, "label": label})
    return [{"group": g, "items": items} for g, items in groups.items()]


async def seed_roles(db: AsyncSession) -> None:
    """启动时播种内置角色（幂等）；内置角色权限随预设刷新。"""
    existing = {
        r.code: r for r in (await db.execute(select(Role))).scalars().all()
    }
    changed = False
    for code, preset in ROLE_PRESETS.items():
        role = existing.get(code)
        if role is None:
            db.add(Role(
                code=code,
                name=preset["name"],
                description=preset["description"],
                permissions=list(preset["permissions"]),
                builtin=True,
            ))
            changed = True
        elif role.builtin:
            # 内置角色跟随预设升级，避免版本迭代后权限缺失
            if (role.name != preset["name"]
                    or role.description != preset["description"]
                    or list(role.permissions or []) != list(preset["permissions"])):
                role.name = preset["name"]
                role.description = preset["description"]
                role.permissions = list(preset["permissions"])
                changed = True
    if changed:
        await db.commit()
        logger.info("已同步内置角色与权限预设")


async def get_role(db: AsyncSession, code: str) -> Role | None:
    return (await db.execute(select(Role).where(Role.code == code))).scalar_one_or_none()


async def list_roles(db: AsyncSession) -> list[Role]:
    stmt = select(Role).order_by(Role.id.asc())
    return list((await db.execute(stmt)).scalars().all())


async def permissions_of(db: AsyncSession, user: User) -> list[str]:
    """取用户生效的权限点；角色缺失时回退只读权限。"""
    code = user.role or DEFAULT_ROLE
    role = await get_role(db, code)
    if role is not None:
        return [p for p in (role.permissions or []) if p in PERMISSIONS]
    preset = ROLE_PRESETS.get(code)
    if preset:
        return list(preset["permissions"])
    return list(ROLE_PRESETS[DEFAULT_ROLE]["permissions"])


async def has_permission(db: AsyncSession, user: User, perm: str) -> bool:
    return perm in await permissions_of(db, user)


async def role_name(db: AsyncSession, code: str) -> str:
    role = await get_role(db, code)
    if role is not None:
        return role.name
    preset = ROLE_PRESETS.get(code)
    return preset["name"] if preset else code


def serialize_role(role: Role) -> dict:
    return {
        "code": role.code,
        "name": role.name,
        "description": role.description,
        "permissions": list(role.permissions or []),
        "builtin": role.builtin,
    }


def serialize_user(user: User, role_label: str = "") -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
        "email": user.email or "",
        "role": user.role,
        "role_name": role_label,
        "auth_source": user.auth_source or "local",
        "enabled": user.enabled,
        "avatar": user.avatar,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


async def get_user(db: AsyncSession, user_id: int) -> User | None:
    return await db.get(User, user_id)


async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    return (await db.execute(
        select(User).where(User.username == username)
    )).scalar_one_or_none()


async def list_users(db: AsyncSession, keyword: str = "", page: int = 1,
                     page_size: int = 20) -> tuple[list[User], int]:
    stmt = select(User)
    count_stmt = select(func.count(User.id))
    if keyword:
        like = f"%{keyword}%"
        cond = User.username.like(like) | User.display_name.like(like) | User.email.like(like)
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    total = (await db.execute(count_stmt)).scalar_one()
    stmt = stmt.order_by(User.id.asc()).offset((page - 1) * page_size).limit(page_size)
    return list((await db.execute(stmt)).scalars().all()), total


async def _assert_role_exists(db: AsyncSession, code: str) -> None:
    if code not in ROLE_PRESETS and await get_role(db, code) is None:
        raise ValueError(f"未知角色: {code}")


async def count_enabled_super_admins(db: AsyncSession, exclude_id: int | None = None) -> int:
    stmt = select(func.count(User.id)).where(
        User.role == "super_admin", User.enabled.is_(True)
    )
    if exclude_id is not None:
        stmt = stmt.where(User.id != exclude_id)
    return (await db.execute(stmt)).scalar_one()


async def create_user(db: AsyncSession, *, username: str, password: str,
                      role: str = DEFAULT_ROLE, display_name: str = "",
                      email: str = "", enabled: bool = True) -> User:
    username = (username or "").strip()
    if not username:
        raise ValueError("用户名不能为空")
    if len(password or "") < 6:
        raise ValueError("密码至少 6 位")
    await _assert_role_exists(db, role)
    if await get_user_by_username(db, username) is not None:
        raise ValueError("用户名已存在")
    user = User(
        username=username,
        password_hash=hash_password(password),
        role=role,
        auth_source="local",
        display_name=(display_name or "").strip(),
        email=(email or "").strip(),
        enabled=enabled,
        avatar=None,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def update_user(db: AsyncSession, user: User, *, operator: str,
                      display_name: str | None = None, email: str | None = None,
                      role: str | None = None, enabled: bool | None = None) -> User:
    if role is not None and role != user.role:
        await _assert_role_exists(db, role)
        # 防止降级最后一个可用超管导致无人可管
        if (user.role == "super_admin" and role != "super_admin"
                and await count_enabled_super_admins(db, exclude_id=user.id) == 0):
            raise ValueError("系统至少保留一个启用的超级管理员")
        user.role = role
    if enabled is not None and enabled != user.enabled:
        if not enabled and user.username == operator:
            raise ValueError("不能禁用当前登录账号")
        if (not enabled and user.role == "super_admin"
                and await count_enabled_super_admins(db, exclude_id=user.id) == 0):
            raise ValueError("系统至少保留一个启用的超级管理员")
        user.enabled = enabled
    if display_name is not None:
        user.display_name = display_name.strip()
    if email is not None:
        user.email = email.strip()
    await db.commit()
    await db.refresh(user)
    return user


async def reset_password(db: AsyncSession, user: User, new_password: str) -> None:
    if len(new_password or "") < 6:
        raise ValueError("密码至少 6 位")
    user.password_hash = hash_password(new_password)
    await db.commit()
