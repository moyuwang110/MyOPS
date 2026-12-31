"""User menu overrides. The resource scope and role still bound access."""
from sqlalchemy import ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base
from app.services import rbac_service


class MenuAccess(Base):
    __tablename__ = 'user_menu_access'
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    overrides: Mapped[dict] = mapped_column(JSON, nullable=False)


# key -> (label, role requirement). Intelligence is a standalone opt-in.
MENUS = {
    'intel': ('安全情报', None),
    'reports': ('告警中心 · AI 分析报告', 'report.view'),
    'apm': ('监控中心 · 应用性能与服务拓扑', 'log.view'),
    'vms': ('监控中心 · 虚拟化监控', 'asset.view'),
    'output': ('报表中心', 'report.view'),
}
MODULES = {
    'app.api.v1.intel': 'intel',
    'app.api.v1.reports': 'reports',
    'app.api.v1.report_output': 'output',
    'app.api.v1.host_runtime': 'output',
    'app.api.v1.vmware': 'vms',
    'app.apm': 'apm',
    'app.apm_topology': 'apm',
}


def menu_key(key, limited):
    return 'scoped.' + key if limited and key != 'intel' else key


async def options(db, user, limited, permissions=None):
    if permissions is None:
        permissions = await rbac_service.permissions_of(db, user)
    record = await db.get(MenuAccess, user.id)
    settings = record.overrides if record else {}
    result = []
    for key, (label, perm) in MENUS.items():
        reason = ''
        if perm and perm not in permissions:
            reason = '角色无此权限'
        default = not limited and key != 'intel'
        storage = menu_key(key, limited)
        checked = user.role == 'super_admin' or (not reason and settings.get(storage, default))
        result.append(dict(key=key, label=label, checked=checked, reason=reason, default=default))
    return result


async def enforce(db, user, limited, endpoint):
    module = getattr(endpoint, '__module__', '')
    key = MODULES.get(module)
    if module == 'app.apm_objects' and getattr(endpoint, '__name__', '') == 'listing':
        key = 'apm'
    if not key or user.role == 'super_admin':
        return
    items = await options(db, user, limited)
    if not any(item['key'] == key and item['checked'] for item in items):
        from app.core.exceptions import BizError
        raise BizError('未授权访问该菜单', code='forbidden', http_status=403)
