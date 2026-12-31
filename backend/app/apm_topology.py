"""按对象关联真实监控数据，不将网段归属解释成物理连接。"""
import asyncio
import ipaddress
import json
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from app.services import model_mapping as mapping
from sqlalchemy import select, or_
from app.api.deps import require_permission
from app.core.database import get_db
from app.models.asset import CIInstance, CIType, CIRelation
from app.models.ipam import Subnet, Vlan
from app.services import zabbix_service, vmware_service
from app.apm_store import ch, directory, objects

router = APIRouter(prefix="/api/v1/apm", dependencies=[Depends(require_permission("log.view"))])

@router.get("/catalog")
def catalog(minutes:int=Query(60,ge=1,le=1440)):
    items={o['id']:{k:v for k,v in o.items() if k!='url'} for o in objects()}
    for o in items.values():
        o['nodes']=[]
    sql=f"""SELECT source,kind,target,count() n,sum(failed) errors,round(quantile(0.95)(ms),1) p95,
        toUnixTimestamp(max(ts)) seen FROM myops.calls WHERE ts>=now()-INTERVAL {minutes} MINUTE
        GROUP BY source,kind,target ORDER BY n DESC LIMIT 100 BY source FORMAT JSONEachRow"""
    try:
        for line in ch(sql).splitlines():
            row=json.loads(line)
            if row['source'] in items: items[row['source']]['nodes'].append(row)
    except Exception:
        raise HTTPException(503,'无法读取应用性能数据')
    return list(items.values())

def subnet_match(ip, rows):
    networks=[]
    for subnet,vlan in rows:
        try:
            network=ipaddress.ip_network(subnet.cidr,strict=False)
            if ipaddress.ip_address(ip) in network:
                networks.append((network.prefixlen,dict(cidr=subnet.cidr,gateway=subnet.gateway,
                    name=subnet.name,vlan=vlan.vlan_id if vlan else None)))
        except ValueError:
            continue
    return max(networks,key=lambda pair:pair[0])[1] if networks else {}

async def virtualization(db,ip):
    client=await vmware_service.get_vcenter_client(db)
    try:
        si=await client.connect()
        def locate():
            vm=si.content.searchIndex.FindByIp(datacenter=None,ip=ip,vmSearch=True)
            if not vm or not vm.guest or vm.guest.ipAddress!=ip: return {}
            host=vm.runtime.host
            return dict(name=vm.name,power=str(vm.runtime.powerState),esxi=host.name if host else '',
                        cluster=host.parent.name if host and host.parent else '')
        return await asyncio.to_thread(locate)
    finally:
        await client.disconnect()

async def monitor(db,o):
    client=await zabbix_service.get_zabbix_client(db)
    hid=o['host_id']
    hosts=await client.list_hosts_overview(keyword=o['host'],limit=100)
    h=next((h for h in hosts if str(h['host_id'])==hid),{})
    if not h: return {}
    items=await client._call("item.get",dict(hostids=[hid],monitored=True,
        output=['key_','lastvalue','units','lastclock','state'],
        search={'key_':['net.if.in[','net.if.out[','net.if.errors','icmppingloss']},searchByAny=True,limit=100))
    h['traffic']=[dict(key=i['key_'],value=i['lastvalue'],unit=i['units'],clock=i['lastclock'])
                  for i in items if i['state']=='0' and int(i['lastclock'])][:30]
    h.update((await client.host_usage_map()).get(hid,{}))
    return {k:h.get(k) for k in ['cpu','memory','disk','available_label','available','os','traffic','model','enabled']}

@router.get('/infra/{oid}',dependencies=[Depends(require_permission('asset.view'))])
async def infrastructure(oid:str,db=Depends(get_db),user=Depends(require_permission('log.view'))):
    from app.services.rbac_service import has_permission
    o=next((x for x in objects() if x['id']==oid),None)
    if not o: raise HTTPException(404)
    ip=o['ip']
    result=dict(mappings=[],relations=[],alerts=[],notes=[])
    if not ip:
        result['notes'].append('请在监控对象中关联具有 IP 的主机')
        return result
    try:
        snap=json.loads((directory/'topology.json').read_text())
        if snap['ip']==ip:
            result['local']=snap
            if time.time()-snap['time']>86400: result['notes'].append('宿主机映射快照已超过一天，请重新采集')
            if o['kind']=='local' or (o['kind']=='http' and str(urlsplit(o['url']).port or 80)==str(snap['port'])):
                result['entry']=snap['port']
    except (OSError,ValueError,KeyError):
        pass
    pairs=(await db.execute(select(Subnet,Vlan).outerjoin(Vlan,Subnet.vlan_ref==Vlan.id))).all()
    result['subnet']=subnet_match(ip,pairs)
    records=(await db.execute(select(CIInstance,CIType.code).join(CIType,CIType.id==CIInstance.type_id)
              .where(CIInstance.is_deleted.is_(False),CIInstance.status.notin_(['retired','missing'])))).all()
    if await mapping.active(db):
        roots=await mapping.resolve(db,await mapping.hosts(db),ip,[o.get('host')])
        if len(roots)>1:
            roots=set()
            result['notes'].append('多个候选资产，未自动关联')
    else:
        roots={ci.id for ci,t in records if t=='server' and ((ci.attributes or {}).get('primary_ip')==ip or
               (o['host'] and ci.identity_key==o['host']))}
    links=(await db.scalars(select(CIRelation).where(or_(CIRelation.src_id.in_(roots),CIRelation.dst_id.in_(roots))))).all()
    related={r.dst_id if r.src_id in roots else r.src_id:r for r in links}
    for ci,t in records:
        a=ci.attributes or {}
        if ci.id in roots:
            result['asset']=dict(name=ci.name,os=a.get('os') or a.get('os_version') or a.get('feilios'),cores=a.get('cpu_cores') or a.get('cpu_count'),ram=a.get('memory_gb') or a.get('ram_size'))
        elif mapping.role(t)=='port_mapping' and (ci.id in related or a.get('vserver_ip')==ip):
            result['mappings'].append(dict(public=a.get('Dst_IP'),port=a.get('internet_port'),inside=a.get('Intranet_port'),
                                           private=a.get('vserver_ip'),name=ci.name))
        elif ci.id in related and mapping.role(t) not in ('person','department'):
            r=related[ci.id]
            result['relations'].append(dict(name=ci.name,kind=t,rel=r.relation_type,source=r.source,
                inbound=r.dst_id in roots,confidence=r.confidence))
    can_alert=await has_permission(db,user,"alert.view")
    for key,call in [('monitor',monitor(db,o)),('vm',virtualization(db,ip))]:
        try:
            result[key]=await asyncio.wait_for(call,9)
        except Exception:
            result['notes'].append('未取得'+('主机指标' if key=='monitor' else '虚拟化关系'))
    if result.get('vm',{}).get('esxi'):
        try:
            name=result['vm']['esxi']
            rows=await asyncio.wait_for(zabbix_service.query_hosts(db,name,20),4)
            matches=[r for r in rows if name in (r.get('ip'),r.get('host'),r.get('name'))]
            if len(matches)==1:
                result['hypervisor']=await asyncio.wait_for(monitor(db,matches[0]),6)
        except Exception:
            result['notes'].append('ESXi 指标暂不可用')
    if can_alert:
        try:
            client=await zabbix_service.get_zabbix_client(db)
            result['alerts']=await asyncio.wait_for(client._call('problem.get',dict(hostids=[o['host_id']],
                output=['name','severity','clock'],recent=False,limit=20)),5)
        except Exception:
            result['notes'].append('未取得当前告警')
    return result
