from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from app.models.asset import CIRelationType, CIRelation, CIType
from app.core.exceptions import BizError

BUILTIN = {"runs_on", "depends_on", "contains", "same_asset", "connected_to"}


async def in_use(db, code):
    return await db.scalar(select(CIRelation.id).filter_by(relation_type=code).limit(1))


async def configure(db, code, payload=None, create=False):
    if code in BUILTIN:
        raise BizError("内置关系不可修改")
    rule = await db.get(CIRelationType, code, with_for_update=True)
    if create:
        if rule or await in_use(db, code):
            raise BizError("关系编码已使用")
        rule = CIRelationType(code=code)
    elif not rule:
        raise BizError("关系类型不存在")
    if not payload:
        if await in_use(db, code):
            raise BizError("请先解除已有关系")
        await db.delete(rule)
    else:
        if not create and await in_use(db, code) and any(
            getattr(rule, k) != payload[k] for k in ("src_type", "dst_type", "cardinality")
        ):
            raise BizError("已使用的关系只能修改名称")
        for key in ("src_type", "dst_type"):
            if not await db.get(CIType, payload[key]):
                raise BizError("资产模型不存在")
        for key in ("name", "src_type", "dst_type", "cardinality"):
            setattr(rule, key, payload[key])
        db.add(rule)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise BizError("关系编码重复或模型已变化") from exc
    return {"ok": True}


async def validate(db, code, src, dst):
    if code in BUILTIN:
        return
    rule = await db.get(CIRelationType, code, with_for_update=True)
    if not rule:
        raise BizError("未知关系类型")
    if (rule.src_type, rule.dst_type) != (src.type_id, dst.type_id):
        raise BizError("源或目标资产模型与关系定义不符")
    limits = []
    if rule.cardinality.endswith("1"):
        limits.append(CIRelation.src_id == src.id)
    if rule.cardinality.startswith("1"):
        limits.append(CIRelation.dst_id == dst.id)
    if limits and await db.scalar(select(CIRelation.id).where(
        CIRelation.relation_type == code, or_(*limits)).limit(1)):
        raise BizError("超出关系数量限制 " + rule.cardinality)
