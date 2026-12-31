"""VEOPS 模型编码和字段适配。不同网络共用地址时不推断归属。"""
import ipaddress
import json
import re
from collections import defaultdict
from sqlalchemy import select
from app.models.asset import CIType, CIInstance, MonitorBinding, CIRelation
from app.core.timeutil import utcnow
from app.core.exceptions import BizError

LEGACY = {"server","app","database","person","department","domain","port_mapping"}
SOURCE = {s.lower():s for s in (
    "server yewu_vserver RAM harddisk NIC docker switch router firewall load_balance "
    "mysql postgresql mongodb mssql nginx apache tomcat datacenter dcim_server_room "
    "dcim_rack circuit bigip dcim_idc fc_switch dcim_region Redis ORACLE Exception "
    "internet_resources domain_name zichan app_ex deployed_website oa_vserver OA_network "
    "OA_MSSQL OA_ORAClE OA_Mysql feiliOracle FELIKS_MSSQL feiliservers Redis_conn "
    "employee bu PC_MAC product").split()}
ROLES = {}
for category, codes in {
    "server":"server feiliservers",
    "vm":"yewu_vserver oa_vserver",
    "database":"mysql postgresql mongodb mssql redis oracle oa_mssql oa_oracle oa_mysql feilioracle feliks_mssql",
    "app":"app_ex deployed_website product",
    "person":"employee", "department":"bu", "domain":"domain_name",
    "port_mapping":"internet_resources oa_network",
    "dcim":"datacenter dcim_region dcim_idc dcim_server_room dcim_rack",
    "component":"ram harddisk nic", "network":"circuit pc_mac",
    "inventory":"zichan", "exception":"exception", "connection":"redis_conn",
    "middleware":"nginx apache tomcat docker",
    "network_device":"router switch firewall load_balance fc_switch bigip",
}.items():
    for key in codes.split():
        ROLES["ve_"+key] = category

HOSTS = {k for k,v in ROLES.items() if v in ("server","vm")}
PORTS = {k for k,v in ROLES.items() if v=="port_mapping"}
IP_FIELDS = {code:"db_ip" for code,kind in ROLES.items() if kind=="database"}
IP_FIELDS.update(ve_server="private_ip",ve_feiliservers="ip",ve_yewu_vserver="vserver_ip",
                 ve_oa_vserver="vserver_ip",ve_feilioracle="hostip",ve_app_ex="app_IP",
                 ve_internet_resources="vserver_ip",ve_oa_network="vserver_ip",ve_domain_name="Dst_IP",
                 server="primary_ip",vm="guest_ip")
NAMES = {"ve_employee":"人员","ve_bu":"部门","ve_domain_name":"域名"}


async def active(db):
    import os
    if os.getenv("MYOPS_MODEL_PROFILE") == "veops":
        return True
    return bool(await db.scalar(select(CIType.id).where(CIType.code=="ve_server").limit(1)))


def role(code):
    return ROLES.get(code,code)


def addresses(value):
    if isinstance(value,str) and value.strip().startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    items = value if isinstance(value,list) else re.split(r"[\s,;，；]+",str(value or ""))
    result = set()
    for item in items:
        try:
            result.add(str(ipaddress.ip_address(str(item).strip())))
        except ValueError:
            continue
    return result


def ips(code, attrs):
    return addresses((attrs or {}).get(IP_FIELDS.get(code)))


def matches(rows, ip, names):
    """Intersect host evidence. Never select an arbitrary first match."""
    names = {str(n).strip().casefold() for n in names if n}
    by_name, by_ip = set(),set()
    for ci,t in rows:
        keys = [ci.name,ci.identity_key,(ci.attributes or {}).get(t.identity_attr)]
        if names.intersection(str(k).strip().casefold() for k in keys if k):
            by_name.add(ci.id)
        if ip and ip in ips(t.code,ci.attributes):
            by_ip.add(ci.id)
    if by_name and by_ip:
        return by_name & by_ip
    if by_name and ip:
        # A different known address needs a human decision.
        return {ci.id for ci,t in rows if ci.id in by_name and not ips(t.code,ci.attributes)}
    return by_name or by_ip


async def hosts(db, source=None):
    codes = [k for k in HOSTS if source!="vcenter" or role(k)=="vm"]
    return (await db.execute(select(CIInstance,CIType).join(CIType,CIType.id==CIInstance.type_id).where(
        CIType.code.in_(codes), CIType.enabled.is_(True),CIInstance.is_deleted.is_(False),
        CIInstance.status.notin_(["retired","missing"])))).all()


async def reconcile(db,source,records):
    candidates = await hosts(db,source)
    bound = {b.external_id:b for b in await db.scalars(select(MonitorBinding).filter_by(source=source))}
    valid = {ci.id:ci for ci,t in candidates}
    updated = pending = 0
    for record in records:
        vm = source=="vcenter"
        external = str((record.get("mor") if vm else record.get("host_id") or record.get("hostid") or record.get("host")) or "").strip()
        if not external:
            continue
        name = record.get("name") or record.get("host") or external
        ip = str(record.get("guest_ip" if vm else "ip") or "").strip()
        item = bound.get(external)
        if not item:
            item = MonitorBinding(source=source,external_id=external)
            db.add(item)
            bound[external]=item
        item.name,item.ip = name,ip
        if not item.confirmed or item.ci_id not in valid:
            item.confirmed=False
            ids=matches(candidates,ip,[name,record.get("guest_hostname" if vm else "host")])
            item.ci_id = next(iter(ids)) if len(ids)==1 else None
            item.reason = "唯一匹配" if item.ci_id else ("存在多个候选" if ids else "未匹配或信息冲突")
        if item.ci_id:
            ci=valid[item.ci_id]
            ci.last_synced_at,ci.sync_source=utcnow(),source
            updated+=1
        else:
            pending+=1
    await db.commit()
    return dict(source=source,created=0,updated=updated,missing=0,total=len(records),pending=pending)


async def infer(db):
    index = defaultdict(set)
    for ci,t in await hosts(db):
        for ip in ips(t.code,ci.attributes):
            index[ip].add(ci.id)
    existing={(r.src_id,r.dst_id,r.relation_type) for r in await db.scalars(select(CIRelation))}
    added=0
    for ci,t in await db.execute(select(CIInstance,CIType).join(CIType,CIType.id==CIInstance.type_id).where(
            CIInstance.is_deleted.is_(False),CIType.enabled.is_(True))):
        kind=role(t.code)
        if kind not in ("database","app","port_mapping"):
            continue
        rel="connected_to" if kind=="port_mapping" else "runs_on"
        for ip in ips(t.code,ci.attributes):
            if len(index[ip])!=1:
                continue
            dst=next(iter(index[ip]))
            key=(ci.id,dst,rel)
            if key not in existing:
                db.add(CIRelation(src_id=ci.id,dst_id=dst,relation_type=rel,confidence=0.7,
                                  source="inferred",remark="按模型映射的唯一主机 IP 匹配"))
                existing.add(key)
                added+=1
    if added:
        await db.commit()
    return added


async def resolve(db, rows, ip, names):
    """Confirmed host bindings take precedence over heuristic matches."""
    names = {str(n).casefold() for n in names if n}
    allowed = {ci.id for ci,t in rows}
    linked = await db.scalars(select(MonitorBinding).filter_by(confirmed=True))
    preferred = {b.ci_id for b in linked if b.ci_id in allowed and
                 ((ip and b.ip==ip) or (not ip and b.name.casefold() in names))}
    return preferred or matches(rows,ip,names)
