"""Retire only empty legacy models following VEOPS configuration import."""
import asyncio
import sys
from sqlalchemy import select, event, text
from app.core.database import AsyncSessionLocal
from app.models.asset import CIType, CIAttribute, CIInstance, CIRelation, CIRelationType
from app.services.model_mapping import LEGACY, SOURCE, IP_FIELDS, NAMES
from app.services.asset_audit import audit_flush


async def retire(db, apply=False):
    if db.bind.dialect.name=="postgresql":
        await db.execute(text("SET LOCAL lock_timeout='5s'"))
        await db.execute(text("LOCK TABLE ci_types,ci_attributes,ci_instances,ci_relations IN SHARE ROW EXCLUSIVE MODE"))
    models={t.code:t for t in await db.scalars(select(CIType))}
    expected={"ve_"+s for s in SOURCE}
    if not expected.issubset(models):
        raise RuntimeError("目标模型缺失 "+str(expected-set(models)))
    fields={(a.type_id,a.name) for a in await db.scalars(select(CIAttribute))}
    for code in expected:
        t=models[code]
        for key in [t.identity_attr,IP_FIELDS.get(code)]:
            if key and (t.id,key) not in fields:
                raise RuntimeError(f"缺少字段 {code}.{key}")
    old={t.id for t in models.values() if t.code in LEGACY and t.is_builtin}
    if not old and not LEGACY.intersection(models):
        print("already retired")
        return
    if len(old)!=7 or await db.scalar(select(CIInstance.id).limit(1)) or await db.scalar(select(CIRelation.id).limit(1)):
        raise RuntimeError("不是预期的七个空模型")
    if any(r.src_type in old or r.dst_type in old for r in await db.scalars(select(CIRelationType))):
        raise RuntimeError("关系定义仍引用旧模型")
    session=db.sync_session
    session.info["cmdb_actor"]="system:retire-models"
    event.listen(session,"after_flush",audit_flush)
    try:
        for a in await db.scalars(select(CIAttribute).where(CIAttribute.type_id.in_(old))):
            await db.delete(a)
        for code in LEGACY:
            await db.delete(models[code])
        for code,name in NAMES.items():
            if models[code].name == f"{name} ({code})":
                models[code].name=name
        await db.flush()
        print("retiring",sorted(LEGACY),"verified",len(expected),"apply",apply)
        if apply:
            await db.commit()
        else:
            await db.rollback()
    finally:
        event.remove(session,"after_flush",audit_flush)
        session.info.pop("cmdb_actor",None)


async def main():
    async with AsyncSessionLocal() as db:
        await retire(db,sys.argv[1:]==["--apply"])


if __name__=="__main__":
    asyncio.run(main())
