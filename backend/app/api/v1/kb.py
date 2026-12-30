"""统一知识库接口：多维搜索、手动录入、编辑、审核与版本管理、来源整合。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, PositiveInt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.models.kb import KB_SOURCE_TYPES, KB_STATUSES, KbItem
from app.services import kb_service

router = APIRouter(prefix="/kb", tags=["kb"], dependencies=[Depends(get_current_user)])


class KbCreateIn(BaseModel):
    title: str
    symptom: str = ""
    host: str = ""
    service: str = ""
    error_signature: str = ""
    content: dict = {}


class KbUpdateIn(BaseModel):
    title: str | None = None
    symptom: str | None = None
    host: str | None = None
    service: str | None = None
    error_signature: str | None = None
    content: dict | None = None
    change_note: str = ""


class KbReviewIn(BaseModel):
    action: str  # approve / reject / archive


class KbSyncIn(BaseModel):
    sources: list[str] = []


@router.get("/stats", summary="知识库统计")
async def kb_stats(db: AsyncSession = Depends(get_db)) -> dict:
    total = (await db.execute(select(func.count(KbItem.id)).where(KbItem.status != "deleted"))).scalar_one()
    by_status = dict((await db.execute(
        select(KbItem.status, func.count(KbItem.id))
        .where(KbItem.status != "deleted")
        .group_by(KbItem.status)
    )).all())
    by_source = dict((await db.execute(
        select(KbItem.source_type, func.count(KbItem.id))
        .where(KbItem.status != "deleted")
        .group_by(KbItem.source_type)
    )).all())
    return {"total": total, "by_status": by_status, "by_source": by_source}


@router.get("", summary="知识库列表 / 多维搜索")
async def list_kb(
    keyword: str = Query(default="", description="关键词（标题/症状/错误特征全文匹配）"),
    host: str = Query(default="", description="主机维度"),
    service: str = Query(default="", description="业务系统/服务维度"),
    error_signature: str = Query(default="", description="错误特征"),
    source_type: str = Query(default="", description="来源：ai_report/review/runbook/pattern/manual"),
    status: str = Query(default="", description="状态：draft/approved/archived"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await kb_service.search(
        db, keyword=keyword, host=host, service=service,
        error_signature=error_signature, source_type=source_type,
        status=status, page=page, page_size=page_size,
    )


@router.post("", summary="手动录入知识条目")
async def create_kb(payload: KbCreateIn, user: str = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db),
                    _perm=Depends(require_permission("kb.edit"))) -> dict:
    item = await kb_service.create_item(db, payload.model_dump(), operator=user)
    return kb_service.serialize_item(item)


@router.get("/meta/options", summary="可用的来源/状态枚举")
async def kb_options() -> dict:
    return {"source_types": sorted(KB_SOURCE_TYPES), "statuses": sorted(KB_STATUSES)}


@router.post("/sync", summary="整合知识来源（AI 报告/人工复盘/Runbook/告警模式）")
async def sync_kb(payload: KbSyncIn, user: str = Depends(get_current_user),
                  db: AsyncSession = Depends(get_db),
                  _perm=Depends(require_permission("kb.edit"))) -> dict:
    for s in payload.sources:
        if s not in KB_SOURCE_TYPES:
            from app.core.exceptions import BizError
            raise BizError(f"未知知识来源: {s}", code="invalid_param")
    return await kb_service.sync_all(db, payload.sources, operator=user)


class BatchDelete(BaseModel):
    ids: list[PositiveInt] = Field(min_length=1, max_length=100)


@router.post("/batch-delete", summary="批量软删除知识条目")
async def batch_delete(body: BatchDelete, user: str = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db),
                       _perm=Depends(require_permission("kb.edit"))):
    from app.core.exceptions import BizError
    ids = set(body.ids)
    items = (await db.scalars(select(KbItem).where(
        KbItem.id.in_(ids), KbItem.status != "deleted"
    ).order_by(KbItem.id).with_for_update())).all()
    if len(items) != len(ids):
        raise BizError("部分知识已不存在，请刷新后重新选择", code="conflict", http_status=409)
    for item in items:
        item.status = "deleted"
        item.updated_by = user
    await db.commit()
    return {"deleted": len(items)}


@router.get("/{kb_id}", summary="知识条目详情（含版本历史）")
async def kb_detail(kb_id: int, db: AsyncSession = Depends(get_db)) -> dict:
    item = await kb_service.get_item(db, kb_id)
    data = kb_service.serialize_item(item)
    data["versions"] = await kb_service.version_history(db, kb_id)
    return data


@router.put("/{kb_id}", summary="编辑知识条目（自动产生新版本）")
async def update_kb(kb_id: int, payload: KbUpdateIn,
                    user: str = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db),
                    _perm=Depends(require_permission("kb.edit"))) -> dict:
    item = await kb_service.update_item(
        db, kb_id, payload.model_dump(exclude_none=True),
        operator=user, change_note=payload.change_note,
    )
    return kb_service.serialize_item(item)


@router.post("/{kb_id}/review", summary="审核知识条目（通过/退回/归档）")
async def review_kb(kb_id: int, payload: KbReviewIn,
                    user: str = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db),
                    _perm=Depends(require_permission("kb.review"))) -> dict:
    if payload.action not in ("approve", "reject", "archive"):
        from app.core.exceptions import BizError
        raise BizError("action 必须是 approve/reject/archive", code="invalid_param")
    item = await kb_service.review_item(db, kb_id, payload.action, operator=user)
    return kb_service.serialize_item(item)


@router.get("/{kb_id}/versions", summary="版本历史")
async def kb_versions(kb_id: int, db: AsyncSession = Depends(get_db)) -> list[dict]:
    await kb_service.get_item(db, kb_id)
    return await kb_service.version_history(db, kb_id)
