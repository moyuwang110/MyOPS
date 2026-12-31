"""Resource scoped workspace. Resolve Zabbix membership on every access."""
import asyncio
import time
import ipaddress
import json
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import JSON, ForeignKey, select, func
from sqlalchemy.orm import Mapped, mapped_column

from app.api.deps import get_current_user_obj
from app.core.database import get_db
from app.core.exceptions import BizError
from app.models.base import Base
from app.models.auth import User
from app.models.alert import Alert
from app.services import rbac_service, alert_service
from app.services.zabbix_service import get_zabbix_client

router = APIRouter(prefix="/api/v1/resources")


class Scope(Base):
    __tablename__ = "resource_scopes"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    rules: Mapped[dict] = mapped_column(JSON)


class Rules(BaseModel):
    groups: list[str] = Field(default_factory=list, max_length=500)
    hosts: list[str] = Field(default_factory=list, max_length=5000)
    servers: bool = False
    handle: bool = False
    ack: bool | None = None
    close: bool | None = None

    def allows(self, op):
        value = getattr(self, op)
        return self.handle if value is None else value
    apm: bool = False
    notify: bool = True
    severity: int = Field(3, ge=0, le=5)


def check(ok, msg="无权访问该资源"):
    if not ok:
        raise BizError(msg, code="forbidden", http_status=403)


async def admin(user=Depends(get_current_user_obj)):
    check(user.role == "super_admin")
    return user


async def inventory(c):
    rows = await c.call("host.get", dict(output=["hostid","name","status"],
        selectHostGroups=["groupid","name"], selectParentTemplates=["name"]))
    return [dict(id=h["hostid"], name=h["name"], enabled=h["status"]=="0",
                 groups=[g["groupid"] for g in h["hostgroups"]],
                 server=any(t["name"].startswith(("Windows by Zabbix agent","Linux by Zabbix agent"))
                            for t in h["parentTemplates"])) for h in rows]


def matches(h, r):
    return (h["id"] in r.hosts or (r.servers and h["server"])
            or bool(set(h["groups"]).intersection(r.groups)))


@router.get("/settings")
async def settings(operator=Depends(admin), db=Depends(get_db)):
    users = (await db.scalars(select(User).where(User.role != "super_admin"))).all()
    scopes = {s.user_id:s.rules for s in await db.scalars(select(Scope))}
    c = await get_zabbix_client(db)
    hosts = await inventory(c)
    groups = await c.call("hostgroup.get", dict(output=["groupid","name"]))
    return dict(hosts=hosts, groups=groups, users=[
        dict(id=u.id,name=u.display_name or u.username,login=u.username,
             role=u.role,rules=scopes.get(u.id)) for u in users])


@router.get("/suggestions")
async def suggestions(operator=Depends(admin), db=Depends(get_db)):
    c = await get_zabbix_client(db)
    actions = await c.call("action.get", dict(output=["name"], filter=dict(eventsource=0,status=0),
        selectFilter="extend", selectOperations="extend"))
    names = {u["userid"]:u["username"] for u in await c.call("user.get",dict(output=["userid","username"]))}
    out = []
    for a in actions:
        f = a["filter"]
        if f["evaltype"] != "0":
            continue
        r = Rules(severity=0)
        for cond in f["conditions"]:
            k,op,v = cond["conditiontype"],cond["operator"],cond["value"]
            if (k,op)==("0","0"):
                r.groups.append(v)
            elif (k,op)==("1","0"):
                r.hosts.append(v)
            elif (k,op)==("4","5"):
                r.severity=int(v)
            elif (k,op)!=("16","11"):
                break
        else:
            if bool(r.groups)==bool(r.hosts):
                continue
            for o in a["operations"]:
                if o["operationtype"]=="0":
                    for u in o.get("opmessage_usr",[]):
                        if u["userid"] in names:
                            out.append(dict(name=a["name"],recipient=names[u["userid"]],rules=r.model_dump()))
    return out


@router.put("/settings/{uid}")
async def save(uid:int, r:Rules, operator=Depends(admin), db=Depends(get_db)):
    u = await db.get(User,uid)
    check(u and u.role!="super_admin")
    await validate_scope(db,r)
    await db.merge(Scope(user_id=uid,rules=r.model_dump()))
    await db.commit()
    return {"ok":True}


async def validate_scope(db,r):
    c=await get_zabbix_client(db)
    hosts=await inventory(c)
    groups=await c.call("hostgroup.get",dict(output=["groupid"]))
    check(set(r.groups)<={g["groupid"] for g in groups} and set(r.hosts)<={h["id"] for h in hosts},"资源已变更，请刷新")


@router.delete("/settings/{uid}")
async def reset(uid:int, operator=Depends(admin), db=Depends(get_db)):
    s=await db.get(Scope,uid)
    if s:
        await db.delete(s)
        await db.commit()
    return {"ok":True}


async def access(user=Depends(get_current_user_obj), db=Depends(get_db)):
    s=await db.get(Scope,user.id)
    check(s and user.role!="super_admin")
    r=Rules(**s.rules)
    perms=await rbac_service.permissions_of(db,user)
    hosts=[h for h in await inventory(await get_zabbix_client(db)) if matches(h,r)]
    return r,perms,hosts,user


def alert_filter(hosts):
    return (Alert.source=="zabbix",Alert.host_id.in_([h["id"] for h in hosts]))


@router.get("/desk")
async def desk(page:int=1, state:Literal["problem","resolved"]="problem", host:str="",
               ctx=Depends(access),db=Depends(get_db)):
    r,p,hosts,user=ctx
    check("alert.view" in p)
    rows=[]
    total=0
    notices=[]
    if "alert.view" in p:
        cond=alert_filter(hosts)
        if r.notify:
            levels=["未分类","信息","警告","一般严重","严重","灾难"]
            notices=list(await db.scalars(select(Alert.event_id).where(*cond,Alert.status=="problem",
                Alert.acknowledged.is_(False),Alert.severity.in_(levels[r.severity:]+list(map(str,range(r.severity,6)))))
                .order_by(Alert.occurred_at.desc()).limit(500)))
        cond=(*cond,Alert.status==state)
        if host:
            cond+= (Alert.host_id==host,)
        total=await db.scalar(select(func.count()).select_from(Alert).where(*cond))
        alerts=await db.scalars(select(Alert).where(*cond).order_by(Alert.occurred_at.desc(),Alert.id.desc())
                                .offset(max(0,page-1)*30).limit(30))
        rows=[dict(id=a.event_id,host=a.host,title=a.title,time=a.occurred_at,severity=a.severity,
                   ack=a.acknowledged,hid=a.host_id) for a in alerts]
    usage={}
    if host and host in {h["id"] for h in hosts} and "asset.view" in p:
        client=await get_zabbix_client(db)
        usage=(await client.host_usage_map()).get(host,{})
    return dict(hosts=hosts,alerts=rows,total=total,notices=notices,usage=usage,
        ack=r.allows("ack") and "alert.acknowledge" in p,close=r.allows("close") and "alert.close" in p,
        apm=r.apm and "log.view" in p)


@router.post("/event/{eid}/{op}")
async def handle(eid:str,op:Literal["ack","close"],ctx=Depends(access),db=Depends(get_db)):
    r,p,hosts,user=ctx
    check(r.allows(op) and "alert.view" in p and ("alert.close" if op=="close" else "alert.acknowledge") in p)
    check(await db.scalar(select(Alert.id).where(*alert_filter(hosts),Alert.event_id==eid)))
    fn=alert_service.resolve_alert if op=="close" else alert_service.acknowledge_alert
    await fn(db,eid,operator=user.username)
    return {"ok":True}


@router.get("/performance/{hid}")
async def performance(hid:str,ctx=Depends(access),db=Depends(get_db)):
    r,p,hosts,user=ctx
    check(r.apm and "log.view" in p and hid in {h["id"] for h in hosts})
    from app.apm_store import evidence, ch, objects
    end=int(time.time())
    data=await asyncio.to_thread(evidence,"",hid,end-3600,end)
    rows=[{k:i[k] for k in ("name","kind","operation","n","errors","p95")} for i in data["rows"]]
    client=await get_zabbix_client(db)
    addresses=await client.get_hosts_ip_map([hid])
    try:
        ip=str(ipaddress.ip_address(addresses.get(hid,"")))
    except ValueError:
        ip=""
    if ip and "%" not in ip:
        # Only aggregate calls explicitly addressed to this host, never infer by database type.
        def incoming():
            names={o["id"]:o["name"] for o in objects()}
            sql=f"""SELECT source,kind,operation,count() AS n,sum(failed) AS errors,
                    round(quantile(0.95)(ms),2) AS p95 FROM myops.calls
                    WHERE ts>=toDateTime({end-3600}) AND ts<=toDateTime({end})
                    AND target='{ip}' AND kind!='server' GROUP BY source,kind,operation
                    ORDER BY n DESC LIMIT 15 FORMAT JSONEachRow"""
            for line in ch(sql).splitlines():
                record=json.loads(line)
                name=names.get(record.pop("source"))
                if name:
                    rows.append(dict(name=name+" → 本机",**record))
        await asyncio.to_thread(incoming)
    return dict(reason="" if rows else "近一小时无绑定服务或精确匹配目标 IP 的调用",rows=rows)


@router.get('/pages/{key}')
async def scoped_page(key: Literal['reports','output','apm','vms'], host: str = '',
                      page: int = 1, ctx=Depends(access), db=Depends(get_db)):
    from app.services.menu_access import options
    from app.models.report import Report
    rules, perms, hosts, user = ctx
    items = await options(db, user, True, perms)
    check(any(i['key'] == key and i['checked'] for i in items))
    choices = [dict(id=h['id'], name=h['name']) for h in hosts]
    if host:
        hosts = [h for h in hosts if h['id'] == host]
        check(hosts)
    if not hosts:
        return dict(hosts=[], rows=[], total=0)
    if key == 'apm':
        if not host:
            return dict(hosts=choices, rows=[])
        # This menu grants its own summary. The desk switch remains independent.
        result = await performance(host, (rules.model_copy(update={'apm':True}), perms, hosts, user), db)
        return dict(hosts=choices, **result)
    if key == 'vms':
        from app.services import vmware_service
        from collections import Counter
        client = await get_zabbix_client(db)
        addresses = await client.get_hosts_ip_map([h['id'] for h in hosts])
        ips = {addresses.get(h['id']) for h in hosts}
        ips = {ip for ip in ips if ip and ip not in ('0.0.0.0','127.0.0.1','::1','::')}
        if not ips:
            return dict(hosts=choices, rows=[])
        vc = await vmware_service.get_vcenter_client(db)
        try:
            machines = await vmware_service.list_vms_safe(vc)
        finally:
            await vc.disconnect()
        counts = Counter(m.get('guest_ip') for m in machines)
        rows = [{k:m.get(k) for k in ('name','guest_ip','power_state','guest_os')}
                for m in machines if m.get('guest_ip') in ips and counts[m['guest_ip']] == 1]
        return dict(hosts=choices, rows=rows)
    cond = alert_filter(hosts)
    if key == 'output':
        query = select(Alert.host_id, Alert.severity, Alert.status, func.count()).where(*cond).group_by(
            Alert.host_id, Alert.severity, Alert.status).order_by(func.count().desc())
        names = {h['id']:h['name'] for h in hosts}
        rows = [dict(name=names[hid], severity=level, status=status, count=n)
                for hid,level,status,n in await db.execute(query)]
        return dict(hosts=choices, rows=rows)
    query = select(Alert, Report).join(Report, Report.alert_id == Alert.id).where(*cond)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = [dict(name=a.host, title=a.title, severity=a.severity, time=a.occurred_at,
                 report=report.markdown or json.dumps(report.result, ensure_ascii=False))
            for a,report in await db.execute(query.order_by(Alert.id.desc()).offset(max(page-1,0)*20).limit(20))]
    return dict(hosts=choices, rows=rows, total=total)
