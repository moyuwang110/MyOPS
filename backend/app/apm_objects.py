from app.apm_probe import probe
import asyncio, hashlib, json, secrets, sqlite3, ipaddress, time
from urllib.parse import urlsplit
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from app.api.deps import require_permission
from app.core.database import get_db
from app.services.zabbix_service import query_hosts
from app.apm_store import connect, objects, update_info, insert

router=APIRouter(prefix='/api/v1/apm',dependencies=[Depends(require_permission('log.view'))])
admin=[Depends(require_permission('config.edit'))]

class Spec(BaseModel):
    name:str=Field(pattern=r'^[\w.\-\u4e00-\u9fff]{1,60}$')
    host_id:str=Field(default='',pattern=r'^\d{0,24}$')
    kind:Literal['local','http','otel']
    enabled:bool=True
    url:str=Field(default='',max_length=400)
    interval:int=Field(default=60,ge=30,le=3600)
    timeout:int=Field(default=5,ge=1,le=15)
    expected:int=Field(default=200,ge=200,le=599)

@router.get('/objects')
def listing():
    return [{k:v for k,v in o.items() if k!='url'} for o in objects()]

@router.get('/manage',dependencies=admin)
def manage():
    return objects()

@router.put('/objects/{oid}',dependencies=admin)
async def save(oid:str,s:Spec,db=Depends(get_db)):
    old=next((o for o in objects() if o['id']==oid),None)
    if oid!='new' and not old: raise HTTPException(404,'对象不存在')
    if (old and old['kind']!=s.kind) or (s.kind=='local' and (oid!='MyOPS' or s.name!='MyOPS' or not s.enabled)):
        raise HTTPException(422,'内置对象仅允许关联主机')
    host={}
    if s.host_id:
        host=next((h for h in await query_hosts(db,'',500) if str(h['host_id'])==s.host_id),{})
        if not host: raise HTTPException(422,'请选择已登记的主机')
    ip=host.get('ip') or ''
    if s.kind=='http':
        try:
            u=urlsplit(s.url)
            addr=ipaddress.IPv4Address(ip)
            if (u.scheme not in ('http','https') or u.hostname!=ip or u.username is not None or
                u.query or u.fragment or addr.is_loopback or addr.is_link_local or addr.is_multicast or
                addr.is_unspecified or not 0<(u.port or 80)<65536 or '\\' in s.url or
                httpx.URL(s.url).host!=ip): raise ValueError()
        except Exception: raise HTTPException(422,'拨测需使用已关联主机的 IPv4 地址，禁止凭据、查询参数和跳转')
    else: s.url=''
    cfg=dict(s.model_dump(exclude={'name'}),host=host.get('host') or '',alias=host.get('name') or '',ip=ip)
    key=secrets.token_hex(24) if not old and s.kind=='otel' else ''
    try:
        with connect() as c:
            if old:
                c.execute('UPDATE objects SET name=?,config=? WHERE id=?',(s.name,json.dumps(cfg),oid))
            else:
                oid=secrets.token_hex(12)
                c.execute('INSERT INTO objects(id,name,config,signature) VALUES(?,?,?,?)',
                    (oid,s.name,json.dumps(cfg),hashlib.sha256(key.encode()).hexdigest() if key else ''))
    except sqlite3.IntegrityError: raise HTTPException(409,'名称已存在')
    return dict(id=oid,key=key)

@router.delete('/objects/{oid}',dependencies=admin)
def remove(oid:str):
    with connect() as c:
        if oid=='MyOPS' or not c.execute('DELETE FROM objects WHERE id=?',(oid,)).rowcount:
            raise HTTPException(409,'无法删除')
    return {'ok':True}

@router.post('/objects/{oid}/rotate',dependencies=admin)
def rotate(oid:str):
    if not any(o['id']==oid and o['kind']=='otel' for o in objects()): raise HTTPException(404)
    key=secrets.token_hex(24)
    with connect() as c: c.execute('UPDATE objects SET signature=? WHERE id=?',(hashlib.sha256(key.encode()).hexdigest(),oid))
    return dict(key=key)

@router.post('/objects/{oid}/test',dependencies=admin)
async def test(oid:str):
    o=next((o for o in objects() if o['id']==oid and o['kind']=='http' and o['enabled']),None)
    if not o: raise HTTPException(404)
    return await probe(o)
