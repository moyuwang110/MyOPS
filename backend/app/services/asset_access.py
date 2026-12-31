"""Per-request CMDB isolation. Background tasks have their own unscoped sessions."""
from sqlalchemy import event, select
from sqlalchemy.orm import with_loader_criteria
from app.core.exceptions import BizError
from app.models.asset import (AssetGrant,CIType,CIInstance,CIAttribute,CIRelation,CIRelationType,
    CIChangeLog,CIModelGroup,CIModelMembership,RackDevice,MonitorBinding)
from app.services.rbac_service import permissions_of


def denied():
    raise BizError("没有该资产的操作权限",code="forbidden",http_status=403)


async def install(db,user):
    if user.role=="super_admin" or "asset_access" in db.info:
        return
    perms=await permissions_of(db,user)
    grants={}
    if "asset.view" in perms:
        for grant in await db.scalars(select(AssetGrant).filter_by(user_id=user.id)):
            if grant.access in ("read","write"):
                grants[grant.type_id]="write" if grant.access=="write" and "asset.edit" in perms else "read"
    db.info["asset_access"]=grants
    ids=list(grants)
    visible=select(CIInstance.id).where(CIInstance.type_id.in_(ids)).correlate(None)
    groups=select(CIModelMembership.group_id).where(CIModelMembership.type_id.in_(ids)).correlate(None)
    codes=select(CIType.code).where(CIType.id.in_(ids)).correlate(None)
    criteria={
        CIType: CIType.id.in_(ids),
        CIInstance: CIInstance.type_id.in_(ids),
        CIAttribute: CIAttribute.type_id.in_(ids),
        CIModelMembership: CIModelMembership.type_id.in_(ids),
        CIModelGroup: CIModelGroup.id.in_(groups),
        CIRelation: CIRelation.src_id.in_(visible) & CIRelation.dst_id.in_(visible),
        CIRelationType: CIRelationType.src_type.in_(ids) & CIRelationType.dst_type.in_(ids),
        CIChangeLog: CIChangeLog.ci_id.in_(visible) & CIChangeLog.ci_type.in_(codes),
        RackDevice: RackDevice.ci_id.in_(visible),
        MonitorBinding: MonitorBinding.ci_id.in_(visible),
    }
    options=[with_loader_criteria(cls,expr,include_aliases=True) for cls,expr in criteria.items()]

    @event.listens_for(db.sync_session,"do_orm_execute")
    def scope(state):
        if state.is_select and not state.is_column_load:
            state.statement=state.statement.options(*options)


async def check_ids(db,ids):
    grants=db.info.get("asset_access")
    if grants is None:
        return
    writable=[key for key,value in grants.items() if value=="write"]
    found=set(await db.scalars(select(CIInstance.id).where(
        CIInstance.id.in_(ids),CIInstance.type_id.in_(writable))))
    if not ids or found!=set(ids):
        denied()


async def check_code(db,code):
    grants=db.info.get("asset_access")
    if grants is not None:
        tid=await db.scalar(select(CIType.id).filter_by(code=code.strip()))
        if grants.get(tid)!="write":
            denied()


async def guard(request,db):
    if "asset_access" not in db.info:
        return
    name=request.scope["endpoint"].__name__
    if name in ("monitor_bindings","bind_monitor"):
        denied()
    if request.method=="GET":
        return
    if name in ("create_instance","bulk_update","bulk_delete","create_relation","import_instances"):
        return  # Validated payload checked in the handler.
    if name in ("update_instance","delete_instance","restore_instance"):
        await check_ids(db,[int(request.path_params["ci_id"])])
        return
    if name in ("delete_relation","adopt_relation"):
        rel=await db.get(CIRelation,int(request.path_params["rel_id"]))
        if not rel:
            denied()
        await check_ids(db,[rel.src_id,rel.dst_id])
        return
    denied()


async def check_import(db,code,rows):
    if "asset_access" not in db.info:
        return
    await check_code(db,code)
    names={t.name:t.code for t in await db.scalars(select(CIType).order_by(CIType.sort_order,CIType.id))}
    for label in {str(row.get("类型") or "").strip() for row in rows}:
        if label:
            if label not in names:
                denied()
            await check_code(db,names[label])
