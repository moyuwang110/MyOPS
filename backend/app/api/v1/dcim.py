from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.exceptions import BizError
from app.models.asset import (Rack, RackDevice, CIInstance, CIType, CIChangeLog, CIRelation, CIRelationType)

router = APIRouter(prefix="/dcim")
edit = [Depends(require_permission("asset.edit"))]


class RackIn(BaseModel):
    name: str = Field(max_length=64, pattern=r"\S")
    room: str = Field(default="", max_length=128)
    units: int = Field(ge=1, le=100)


class Placement(BaseModel):
    rack_id: int
    start_u: int = Field(ge=1, le=100)
    height: int = Field(ge=1, le=100)
    previous_rack: int | None = None
    previous_start: int | None = None
    previous_height: int | None = None


async def commit(db):
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise BizError("机柜编号或设备重复", http_status=409) from exc
    return {"ok": True}


async def lock_rack(db, rid):
    rack = await db.get(Rack, rid, with_for_update=True)
    if not rack:
        raise BizError("机柜不存在", http_status=404)
    return rack


@router.get("/racks")
async def racks(db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(Rack).order_by(Rack.room, Rack.name))
    result = {r.id: dict(id=r.id,name=r.name,room=r.room,units=r.units,devices=[]) for r in rows}
    for d, name in await db.execute(select(RackDevice, CIInstance.name).join(CIInstance)):
        if d.rack_id in result:
            result[d.rack_id]["devices"].append(dict(ci_id=d.ci_id,name=name,start_u=d.start_u,height=d.height))
    if "asset_access" in db.info:
        # Count occupied units without exposing inaccessible asset names or IDs.
        slots = RackDevice.__table__.c
        visible = {rid: {d["start_u"] for d in rack["devices"]} for rid,rack in result.items()}
        for rid,start,height in await db.execute(select(slots.rack_id,slots.start_u,slots.height)):
            if rid in visible and start not in visible[rid]:
                result[rid]["devices"].append(dict(ci_id=None,name="已占用",start_u=start,height=height))
    return list(result.values())


@router.post("/racks", dependencies=edit)
async def create(payload: RackIn, db: AsyncSession = Depends(get_db)):
    rack = Rack(name=payload.name.strip(), room=payload.room.strip(), units=payload.units)
    db.add(rack)
    await commit(db)
    return {"id":rack.id}


@router.put("/racks/{rid}", dependencies=edit)
async def update(rid: int, payload: RackIn, db: AsyncSession = Depends(get_db)):
    rack = await lock_rack(db,rid)
    if await db.scalar(select(RackDevice.ci_id).where(RackDevice.rack_id==rid,
            RackDevice.start_u+RackDevice.height-1 > payload.units).limit(1)):
        raise BizError("缩容后已有设备会越界")
    rack.name,rack.room,rack.units = payload.name.strip(),payload.room.strip(),payload.units
    return await commit(db)


@router.delete("/racks/{rid}", dependencies=edit)
async def remove(rid: int, db: AsyncSession = Depends(get_db)):
    rack = await lock_rack(db,rid)
    if await db.scalar(select(RackDevice.ci_id).filter_by(rack_id=rid).limit(1)):
        raise BizError("请先下架设备")
    await db.delete(rack)
    return await commit(db)


async def sync_position(db, ci, old_rack, target, start=None, height=None):
    """Keep the imported VEOPS position and installed-in edges consistent with DCIM."""
    model = await db.get(CIType,ci.type_id)
    if model.code not in {"ve_server","ve_switch","ve_firewall"}:
        return
    before = dict(ci.attributes or {})
    after = dict(before)
    if target:
        after.update(u_start=start,u_count=height)
    else:
        after.pop("u_start",None)
    # The optional VEOPS rack attribute is a source reference, not a MYOPS rack ID.
    if old_rack and old_rack != target:
        after.pop("rack",None)
    if before != after:
        ci.attributes=after
        db.add(CIChangeLog(ci_id=ci.id,ci_type=model.code,ci_name=ci.name,action="update",
            field="u_start",old_value=str(before.get("u_start","")),new_value=str(after.get("u_start","")),
            operator=db.info.get("cmdb_actor","system"),detail="机柜位置变更"))
    await db.flush()
    for rid in sorted({old_rack,target} - {None}):
        rack=await db.get(Rack,rid)
        cabinet=await db.scalar(select(CIInstance).join(CIType,CIType.id==CIInstance.type_id).where(
            CIType.code=="ve_dcim_rack", CIInstance.is_deleted.is_(False),
            CIInstance.name==rack.name).with_for_update(of=CIInstance))
        if cabinet is None:
            continue
        used=await db.scalar(select(func.sum(RackDevice.height)).filter(RackDevice.rack_id==rid))
        cabinet.attributes={**cabinet.attributes,"free_u_count":rack.units-(used or 0)}
        if old_rack==target:
            continue
        rule=await db.scalar(select(CIRelationType).where(
            CIRelationType.src_type==cabinet.type_id, CIRelationType.dst_type==ci.type_id,
            CIRelationType.code.in_(["ve_rel_27","ve_rel_29","ve_rel_31"])))
        if not rule:
            continue
        link=await db.scalar(select(CIRelation).filter_by(src_id=cabinet.id,dst_id=ci.id,relation_type=rule.code))
        if rid==target and not link:
            db.add(CIRelation(src_id=cabinet.id,dst_id=ci.id,relation_type=rule.code,remark="DCIM"))
        elif rid==old_rack and link:
            await db.delete(link)


@router.put("/devices/{cid}", dependencies=edit)
async def place(cid: int, payload: Placement, db: AsyncSession = Depends(get_db)):
    ci = await db.get(CIInstance,cid,with_for_update=True)
    if not ci or ci.is_deleted:
        raise BizError("资产不存在或已删除")
    device = await db.get(RackDevice,cid)
    if (device.rack_id if device else None) != payload.previous_rack:
        raise BizError("设备已上架或位置已变化，请刷新后移位")
    if device and ((payload.previous_start is not None and payload.previous_start != device.start_u) or
                   (payload.previous_height is not None and payload.previous_height != device.height)):
        raise BizError("设备位置已变化，请刷新后移位")
    locked = {rid:await lock_rack(db,rid) for rid in sorted({payload.previous_rack,payload.rack_id}-{None})}
    rack = locked[payload.rack_id]
    end = payload.start_u + payload.height - 1
    if end > rack.units:
        raise BizError("设备超出机柜容量")
    if await db.scalar(select(RackDevice.ci_id).where(RackDevice.rack_id==rack.id,
            RackDevice.ci_id!=cid,RackDevice.start_u<=end,
            RackDevice.start_u+RackDevice.height>payload.start_u).limit(1)):
        raise BizError("所选 U 位已占用")
    device = device or RackDevice(ci_id=cid)
    device.rack_id,device.start_u,device.height = rack.id,payload.start_u,payload.height
    db.add(device)
    await sync_position(db,ci,payload.previous_rack,rack.id,payload.start_u,payload.height)
    return await commit(db)


@router.delete("/devices/{cid}", dependencies=edit)
async def unmount(cid: int, rack_id: int, db: AsyncSession = Depends(get_db)):
    ci = await db.get(CIInstance,cid,with_for_update=True)
    device = await db.get(RackDevice,cid)
    if not device or device.rack_id!=rack_id:
        raise BizError("设备位置已变化")
    await lock_rack(db,rack_id)
    await db.delete(device)
    await sync_position(db,ci,rack_id,None)
    return await commit(db)
