"""业务影响分析：从告警主机出发，沿资产关系链路计算受影响的业务与责任人。

视角转换：告警不再只是"哪台主机异常"，而是"哪些业务受影响、谁来处理"。

计算逻辑（纯数据库查询，目标 10 秒内完成，实测毫秒级）：
1. 按主机名/IP 匹配资产（server 类型优先）；
2. 沿 ci_relations 反向遍历 2 层：主机 → 跑在其上的应用/数据库（runs_on）→ 依赖这些应用的上游应用（depends_on）；
3. 汇总受影响业务系统（business_system）、责任人（owner）、维护窗口（资产维护状态/维护窗口属性/告警抑制原因）；
4. 输出缺失项清单（缺责任人/缺业务系统/未建依赖关系），引导人工在资产中心补全。

关系方向约定（与 asset_sync_service.infer_relations 一致）：
- runs_on: src(应用/数据库) → dst(主机)，表示"跑在"；
- depends_on: src(调用方) → dst(被依赖方)，主机故障时调用方受影响；
- contains / connected_to: src → dst，按包含/连接理解，反向遍历即 dst 受影响时 src 可能受影响。
"""
from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import CIRelation, CIInstance
from app.services import model_mapping as mapping
from app.models.constants import (
    CI_REL_CONNECTED_TO,
    CI_REL_CONTAINS,
    CI_REL_DEPENDS_ON,
    CI_REL_RUNS_ON,
    CI_REL_SAME_ASSET,
    CI_STATUS_MAINTENANCE,
    CI_TYPE_APP,
    CI_TYPE_DATABASE,
    CI_TYPE_DEPARTMENT,
    CI_TYPE_DOMAIN,
    CI_TYPE_PERSON,
    CI_TYPE_PORT_MAPPING,
    CI_TYPE_SERVER,
    CI_TYPE_VM,
)

logger = logging.getLogger(__name__)

# 反向遍历的关系类型：dst 出问题时 src 受影响
_IMPACT_REL_TYPES = {CI_REL_RUNS_ON, CI_REL_DEPENDS_ON, CI_REL_CONTAINS, CI_REL_CONNECTED_TO}
# 影响链最大层数：0=主机，1=直接承载的应用/数据库，2=依赖这些应用的上游应用
IMPACT_MAX_DEPTH = 2

# 关系类型中文标签
REL_LABELS = {
    CI_REL_RUNS_ON: "运行于",
    CI_REL_DEPENDS_ON: "依赖",
    CI_REL_CONTAINS: "包含",
    CI_REL_SAME_ASSET: "同资产",
    CI_REL_CONNECTED_TO: "连接",
}


def _node(ci: CIInstance, relation: str = "", rel_confidence: float | None = None) -> dict[str, Any]:
    attrs = ci.attributes or {}
    return {
        "id": ci.id,
        "name": ci.name,
        "type_code": "",
        "type_name": "",
        "relation": relation,
        "relation_label": REL_LABELS.get(relation, relation),
        "rel_confidence": rel_confidence,
        "business_system": ci.business_system or "",
        "owner": ci.owner or "",
        "environment": ci.environment or "",
        "status": ci.status,
        "maintenance_window": str(attrs.get("maintenance_window") or ""),
    }


def _short(host: str) -> str:
    return (host or "").strip().split(".")[0].lower()


# ---------- 资产实际内容展示 ----------
# 网络映射等资产的 name 只是编号（如 "699"），链路上直接显示名称无法判断含义。
# 这里按类型把关键属性拼成「实际内容」：title 作为节点标题（为空时沿用资产名），
# detail 作为副标题补充公网/内网、版本、可用性等信息。


def _s(value: Any) -> str:
    return str(value or "").strip()


def _join(*parts: Any, sep: str = " · ") -> str:
    return sep.join(p for p in (_s(x) for x in parts) if p)


def _addr(ip: Any, port: Any) -> str:
    ip, port = _s(ip), _s(port)
    if ip and port:
        # 端口字段可能带协议描述（如 "TCP5672 (5672)"），此时用空格分隔避免误读
        return f"{ip}:{port}" if port.isdigit() else f"{ip} {port}"
    return ip or port


def _type_display(type_code: str, ci: CIInstance,
                  attrs: dict[str, Any]) -> tuple[str, str]:
    """返回 (标题, 详情)；标题为空表示沿用资产名。"""
    original = type_code
    type_code = mapping.role(type_code)
    if original in mapping.ROLES:
        ip = ", ".join(sorted(mapping.ips(original,attrs)))
        attrs = {**attrs, "primary_ip":ip,"guest_ip":ip,"port":attrs.get("db_port"),
                 "version":attrs.get("db_version"),"os":attrs.get("os_version")}
    if type_code == CI_TYPE_PORT_MAPPING:
        public = _addr(attrs.get("Dst_IP"), attrs.get("internet_port"))
        private = _addr(attrs.get("vserver_ip"), attrs.get("Intranet_port"))
        title = " → ".join(p for p in (public, private) if p) or ci.name
        return title, _join(attrs.get("domain_name"), attrs.get("Memo"))
    if type_code == CI_TYPE_SERVER:
        return "", _join(attrs.get("os"), attrs.get("zabbix_available"))
    if type_code == CI_TYPE_VM:
        return "", _join(attrs.get("guest_ip"), attrs.get("power_state"),
                         attrs.get("guest_os"))
    if type_code == CI_TYPE_DATABASE:
        return "", _join(attrs.get("db_type"), attrs.get("version"),
                         _addr(attrs.get("primary_ip"), attrs.get("port")))
    if type_code == CI_TYPE_APP:
        return "", _join(attrs.get("app_name"), attrs.get("app_IP") or attrs.get("app_ip"))
    if type_code == CI_TYPE_DOMAIN:
        return "", _join(attrs.get("Dst_IP"), attrs.get("status"))
    if type_code == CI_TYPE_PERSON:
        return "", _join(attrs.get("real_name"), attrs.get("dept"), attrs.get("email"))
    if type_code == CI_TYPE_DEPARTMENT:
        return "", _join(attrs.get("bu_owner"), attrs.get("bu_owner_email"))
    return "", ""


async def _type_maps(db: AsyncSession) -> tuple[dict[int, str], dict[int, str]]:
    """类型 id → (code, name)。"""
    from app.models.asset import CIType
    rows = (await db.execute(select(CIType))).scalars().all()
    return ({t.id: t.code for t in rows}, {t.id: t.name for t in rows})


async def find_host_ci(db: AsyncSession, host: str, host_ip: str) -> CIInstance | None:
    """按主机名/IP 匹配宿主资产（server 类型优先，其次任意类型）。"""
    from sqlalchemy import func

    if await mapping.active(db):
        rows = await mapping.hosts(db)
        ids = await mapping.resolve(db, rows, host_ip, [host])
        return next((ci for ci,t in rows if ci.id in ids),None) if len(ids)==1 else None
    conds = []
    h = (host or "").strip()
    ip = (host_ip or "").strip()
    if h:
        conds.append(func.lower(CIInstance.name) == h.lower())
        sh = _short(h)
        if sh and sh != h.lower():
            conds.append(func.lower(CIInstance.name) == sh)
        conds.append(func.lower(CIInstance.identity_key) == h.lower())
        if sh:
            conds.append(func.lower(CIInstance.identity_key).like(f"%{sh}%"))
    if ip:
        conds.append(CIInstance.identity_key == ip)
    if not conds:
        return None
    rows = (await db.execute(
        select(CIInstance).where(CIInstance.is_deleted.is_(False), or_(*conds))
        .limit(50)
    )).scalars().all()
    if not rows:
        return None
    _, type_names = await _type_maps(db)
    # 服务器类型优先；同类中名称精确命中 > 身份键精确 > 模糊
    def rank(ci: CIInstance) -> tuple[int, int, int]:
        is_server = 0 if (type_names.get(ci.type_id) or "").find("服务器") >= 0 else 1
        exact_name = 0 if h and ci.name.lower() == h.lower() else 1
        exact_key = 0 if (ip and ci.identity_key == ip) or (h and ci.identity_key.lower() == h.lower()) else 1
        return (is_server, exact_name, exact_key)
    return sorted(rows, key=rank)[0]


async def compute_impact(db: AsyncSession, *, host: str, host_ip: str = "",
                         suppress_reason: str = "") -> dict[str, Any]:
    """计算告警的业务影响范围。

    返回：宿主资产、影响链路（层级）、受影响业务、责任人、维护窗口、缺失项。
    """
    start = time.time()
    type_codes, type_names = await _type_maps(db)
    host_ci = await find_host_ci(db, host, host_ip)
    if host_ci is None:
        return {
            "matched": False,
            "reason": f"未在资产中心找到主机 {host or host_ip} 对应的资产，"
                      f"请到「资产中心」录入或同步后重试",
            "host_ci": None,
            "chain": [],
            "affected_business_systems": [],
            "owners": [],
            "maintenance": [],
            "missing_links": [f"主机 {host} 未接入资产中心（CMDB），无法计算业务影响"],
            "computed_ms": int((time.time() - start) * 1000),
        }

    def node_of(ci: CIInstance, relation: str = "",
                rel_confidence: float | None = None) -> dict[str, Any]:
        n = _node(ci, relation, rel_confidence)
        code = type_codes.get(ci.type_id, "")
        n["type_code"] = code
        n["type_name"] = type_names.get(ci.type_id, "")
        title, detail = _type_display(code, ci, ci.attributes or {})
        # label：节点标题（网络映射等用实际内容替代编号）；display：补充详情
        n["label"] = title or n["name"]
        n["display"] = detail
        return n

    host_node = node_of(host_ci)
    host_node["relation"] = ""
    host_node["relation_label"] = "告警主机"

    # ---- 层级遍历：dst in 当前层 → src 受影响 ----
    layers: list[list[dict[str, Any]]] = [[host_node]]
    visited: set[int] = {host_ci.id}
    current_ids = {host_ci.id}
    missing_links: list[str] = []

    for depth in range(1, IMPACT_MAX_DEPTH + 1):
        rel_rows = (await db.execute(
            select(CIRelation).where(
                CIRelation.dst_id.in_(current_ids),
                CIRelation.relation_type.in_(_IMPACT_REL_TYPES),
            )
        )).scalars().all()
        # same_asset 双向等价：src/dst 任一端命中都纳入
        same_rows = (await db.execute(
            select(CIRelation).where(
                CIRelation.relation_type == CI_REL_SAME_ASSET,
                or_(CIRelation.dst_id.in_(current_ids), CIRelation.src_id.in_(current_ids)),
            )
        )).scalars().all()
        candidate_ids: dict[int, tuple[str, float]] = {}
        for r in rel_rows:
            if r.src_id not in visited:
                candidate_ids[r.src_id] = (r.relation_type, r.confidence)
        for r in same_rows:
            other = r.src_id if r.dst_id in current_ids else r.dst_id
            if other not in visited:
                candidate_ids[other] = ("same_asset", r.confidence)
        if not candidate_ids:
            break
        cis = (await db.execute(
            select(CIInstance).where(CIInstance.id.in_(list(candidate_ids)))
        )).scalars().all()
        layer_nodes = []
        for ci in cis:
            rel, conf = candidate_ids.get(ci.id, ("", None))
            layer_nodes.append(node_of(ci, rel, conf))
            visited.add(ci.id)
        layers.append(layer_nodes)
        current_ids = set(candidate_ids.keys())

    # ---- 汇总 ----
    all_nodes = [n for layer in layers for n in layer]
    affected_biz: list[str] = []
    owners: list[str] = []
    maintenance: list[dict[str, Any]] = []
    for n in all_nodes:
        if n["business_system"] and n["business_system"] not in affected_biz:
            affected_biz.append(n["business_system"])
        if n["owner"] and n["owner"] not in owners:
            owners.append(n["owner"])
        if n["status"] == CI_STATUS_MAINTENANCE or n["maintenance_window"]:
            maintenance.append({
                "name": n["label"],
                "status": n["status"],
                "window": n["maintenance_window"],
            })
    if suppress_reason and "维护" in suppress_reason:
        maintenance.append({"name": "告警", "status": "suppressed",
                            "window": suppress_reason})

    # ---- 缺失项检查（引导人工补全，提升链路完整度） ----
    for n in all_nodes:
        label = f"{n['type_name'] or '资产'}「{n['label']}」"
        if n["id"] != host_ci.id and not n["owner"]:
            missing_links.append(f"{label} 未配置责任人，请到资产中心补充")
        if n["id"] != host_ci.id and not n["business_system"]:
            missing_links.append(f"{label} 未关联业务系统，请到资产中心补充")
    direct_layer = layers[1] if len(layers) > 1 else []
    if not direct_layer:
        missing_links.append(
            f"主机「{host_ci.name}」上未登记任何应用/数据库（缺少 runs_on 关系），"
            f"业务影响链路不完整，请到「资产中心-关系拓扑」补全")

    return {
        "matched": True,
        "host_ci": host_node,
        "chain": [{"depth": i, "nodes": layer} for i, layer in enumerate(layers)],
        "affected_business_systems": affected_biz,
        "owners": owners,
        "maintenance": maintenance,
        "missing_links": missing_links[:20],
        "computed_ms": int((time.time() - start) * 1000),
    }
