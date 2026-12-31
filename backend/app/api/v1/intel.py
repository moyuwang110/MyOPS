from collections import Counter
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission, get_current_user_obj
from app.core.database import get_db
from app.core.exceptions import BizError
from app.core.timeutil import utcnow, to_iso
from app.models.asset import CIInstance, CIType
from app.services import kev

router=APIRouter(prefix='/intel',tags=['安全情报'])
reader=Depends(get_current_user_obj)
admin=Depends(require_permission('user.manage'))
families={'SQL Server':['mssql','oa_mssql','feliks_mssql'],'Oracle':['oracle','oa_oracle','feilioracle'],
          'MySQL':['mysql','oa_mysql'],'Redis':['redis'],'Nginx':['nginx'],'MongoDB':['mongodb'],
          'PostgreSQL':['postgresql'],'Tomcat':['tomcat']}
codes={'ve_'+code:name for name,models in families.items() for code in models}


async def topics(db):
    # Only aggregate the current user's visible inventory by product family.
    counts=Counter()
    servers=['ve_yewu_vserver','ve_oa_vserver','ve_server','ve_feiliservers']
    for code,attrs in await db.execute(select(CIType.code,CIInstance.attributes).join(
            CIInstance,CIInstance.type_id==CIType.id).where(CIInstance.is_deleted.is_(False),
            CIInstance.status!='retired',CIType.code.in_([*servers,*codes]))):
        if code in codes:
            counts[codes[code]]+=1
        else:
            os=str(attrs.get('os_version') or attrs.get('feilios') or '').lower()
            for family in ('Windows','ESXi','Ubuntu','Rocky Linux'):
                if family.lower() in os:
                    counts[family]+=1
    return counts


class Config(BaseModel):
    enabled: bool
    hours: int=Field(ge=1,le=24)
    translate: bool
    relevance: bool


class Decision(BaseModel):
    state: Literal['pending','doing','done','safe','watch']
    note: str=Field(default='',max_length=500)


@router.put('/config')
async def settings(payload:Config, db:AsyncSession=Depends(get_db),user=admin):
    async with kev.lock:
        meta=await kev.catalog(db)
        meta.config=payload.model_dump()
        await db.commit()
    return meta.config


@router.post('/sync')
async def refresh(user=admin):
    if kev.lock.locked():
        raise BizError('正在同步，请稍后刷新',http_status=409)
    return {'ok':await kev.sync()}


@router.put('/{cve}/review')
async def review(cve:str,payload:Decision,db:AsyncSession=Depends(get_db),user=reader):
    if not await db.get(kev.Notice,cve):
        raise BizError('未找到情报',http_status=404)
    row=await db.get(kev.Review,(user.id,cve)) or kev.Review(user_id=user.id,cve=cve)
    row.state,row.note,row.updated=payload.state,payload.note.strip(),utcnow()
    db.add(row)
    await db.commit()
    return {'ok':True}


@router.get('')
async def listing(db:AsyncSession=Depends(get_db),user=reader,keyword:str='',state:str='',
                  scope:str='',page:int=Query(1,ge=1),size:int=Query(20,ge=1,le=50)):
    meta=await db.get(kev.Catalog,1)
    config=kev.defaults | (meta.config if meta else {})
    info=meta.info if meta else {}
    inventory=await topics(db) if config['relevance'] else Counter()
    reviews={r.cve:r for r in await db.scalars(select(kev.Review).filter_by(user_id=user.id))}
    recent=str(kev.today()-timedelta(days=30))
    today=str(kev.today())
    summary=Counter()
    rows=[]
    term=keyword.strip().lower()
    for n in await db.scalars(select(kev.Notice)):
        r=reviews.get(n.cve)
        status=r.state if r else 'pending'
        d=n.content
        related=inventory[d['family']]
        new=to_iso(n.first_seen)!=info.get('baseline') and str((n.first_seen+timedelta(hours=8)).date())==today
        active=status not in ('done','safe')
        priority=2 if related and d['ransom'] else 1 if related or d['ransom'] else 0
        focus=active and (n.added>=recent or new or status in ('doing','watch'))
        summary['new']+=new
        summary['pending']+=int(focus and status=='pending' and related>0)
        summary['doing']+=status=='doing'
        summary['translated']+=bool(n.zh)
        summary['total']+=1
        if state and status!=state:
            continue
        if scope=='focus' and not focus or scope=='related' and not related or scope=='new' and not new:
            continue
        if term and term not in ' '.join([n.cve,d['vendorProject'],d['product'],d['vulnerabilityName'],
                *(n.zh or {}).values()]).lower():
            continue
        rank=(focus,bool(related),new,priority,n.added,n.cve) if scope=='focus' else (n.added,n.cve)
        rows.append((rank,dict(cve=n.cve,**d,zh=n.zh,state=status,note=r.note if r else '',
                  reviewed=to_iso(r.updated) if r else None,related=related,new=new,priority=priority)))
    rows.sort(reverse=True,key=lambda x:x[0])
    return dict(items=[row for _,row in rows[(page-1)*size:page*size]],total=len(rows),summary=summary,
                info=info,config=config,syncing=kev.lock.locked())
