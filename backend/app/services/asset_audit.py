"""Request-scoped audit for CMDB configuration writes."""
import json
import re

from sqlalchemy import inspect
from app.models.asset import (
    Rack, RackDevice, MonitorBinding,
    CIAttribute, CIChangeLog, CIModelGroup, CIModelMembership, CIRelation,
    CIRelationType, CIType,
)

KINDS = {
    MonitorBinding: "监控映射",
    Rack: "机柜", RackDevice: "设备上架",
    CIType: "模型", CIAttribute: "属性", CIModelGroup: "模型分组",
    CIModelMembership: "模型归属", CIRelationType: "关系类型", CIRelation: "资产关系",
}
PRIVATE = re.compile(r"password|passwd|secret|token|private.?key|credential|密码|口令|密钥|凭据", re.I)


def safe(field, value):
    if PRIVATE.search(field):
        return "******"
    if isinstance(value, dict):
        return {k: safe(str(k), v) for k, v in value.items()}
    if isinstance(value, list):
        return [safe(field, v) for v in value]
    return value


def encode(field, value):
    value = safe(field, value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return "" if value is None else str(value)


def snapshot(ci):
    return {key: getattr(ci, key) for key in (
        "name", "status", "business_system", "environment", "owner", "tags",
        "attributes", "is_deleted",
    )}


def label(row):
    if isinstance(row, RackDevice):
        return f"资产 #{row.ci_id} · 机柜 #{row.rack_id}"
    if isinstance(row, CIRelation):
        return f"#{row.src_id} → #{row.dst_id} ({row.relation_type})"
    if isinstance(row, CIModelMembership):
        return f"模型 #{row.type_id}"
    if isinstance(row, CIAttribute):
        return f"模型 #{row.type_id} · {row.name}"
    if isinstance(row, (CIType, CIRelationType)):
        return f"{row.name} ({row.code})"
    return row.name


def audit_flush(session, context):
    # after_flush retains both SQLAlchemy history and generated primary keys.
    for row in list(session.new) + list(session.dirty) + list(session.deleted):
        kind = KINDS.get(type(row))
        if not kind:
            continue
        state = inspect(row)
        action = "create" if row in session.new else "delete" if row in session.deleted else "update"
        before, after = {}, {}
        for col in state.mapper.column_attrs:
            key = col.key
            if key in ("created_at", "updated_at", "configured"):
                continue
            history = state.attrs[key].history
            if action == "update" and not history.has_changes():
                continue
            current = getattr(row, key)
            if action != "create":
                before[key] = history.deleted[0] if history.deleted else current
            if action != "delete":
                after[key] = current
        if before == after:
            continue
        session.add(CIChangeLog(
            ci_id=row.src_id if isinstance(row, CIRelation) else getattr(row, "ci_id", 0) or 0,
            ci_name=label(row), ci_type=kind, field=kind, action=action,
            operator=session.info["cmdb_actor"], detail=f"{kind} · {label(row)}",
            old_value=encode(kind, before) if before else "",
            new_value=encode(kind, after) if after else "",
        ))
