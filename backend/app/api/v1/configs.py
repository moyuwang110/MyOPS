"""集成配置与系统设置接口（均需登录）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.schemas.config import (
    ConfigUpsert,
    SystemSettingIn,
    SystemSettingOut,
    TestResult,
)
from app.services import config_service

router = APIRouter(prefix="/configs", tags=["configs"], dependencies=[Depends(require_permission("config.view"))])


def _system_setting_out(row) -> SystemSettingOut:
    """将系统设置行转换为统一的输出结构。"""
    return SystemSettingOut(
        auto_analysis=row.auto_analysis,
        before_minutes=row.before_minutes,
        after_minutes=row.after_minutes,
        log_keywords=row.log_keywords,
        auto_notify_channels=row.auto_notify_channels or [],
        dedup_enabled=row.dedup_enabled,
        dedup_window_minutes=row.dedup_window_minutes,
        suppression_enabled=row.suppression_enabled,
        correlation_enabled=row.correlation_enabled,
        storm_threshold=row.storm_threshold,
        storm_window_minutes=row.storm_window_minutes,
        auto_analysis_rules=row.auto_analysis_rules or [],
    )


@router.get("", summary="集成配置列表")
async def list_configs(
    type: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = await config_service.list_configs(db, type)
    return [config_service.to_out_dict(r) for r in rows]


@router.post("", summary="新增/更新集成配置（按 type+provider 幂等）")
async def upsert_config(
    payload: ConfigUpsert,
    db: AsyncSession = Depends(get_db),
    _perm=Depends(require_permission("config.edit")),
) -> dict:
    row = await config_service.upsert_config(db, payload)
    return config_service.to_out_dict(row)


@router.delete("/{config_id}", summary="删除集成配置")
async def delete_config(
    config_id: int,
    db: AsyncSession = Depends(get_db),
    _perm=Depends(require_permission("config.edit")),
) -> dict[str, bool]:
    await config_service.delete_config(db, config_id)
    return {"ok": True}


class AdTestIn(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


@router.post("/ad/test", summary="AD 域账号认证测试（用域账号验证绑定）")
async def test_ad_credentials(
    body: AdTestIn,
    db: AsyncSession = Depends(get_db),
    _perm=Depends(require_permission("config.edit")),
) -> dict:
    from app.services import ad_service
    ok, message, info = await ad_service.test_credentials(
        db, body.username, body.password
    )
    return {
        "ok": ok,
        "message": message,
        "user": {
            "username": info["username"],
            "display_name": info["display_name"],
            "email": info["email"],
        } if info else None,
    }


@router.post("/{config_id}/test", summary="连通性/测试发送", response_model=TestResult)
async def test_config(
    config_id: int,
    db: AsyncSession = Depends(get_db),
    _perm=Depends(require_permission("config.edit")),
) -> TestResult:
    ok, message = await config_service.test_config(db, config_id)
    return TestResult(ok=ok, message=message)


@router.get("/system", summary="获取系统分析设置")
async def get_system_setting(db: AsyncSession = Depends(get_db)) -> dict:
    row = await config_service.get_system_setting(db)
    return _system_setting_out(row).model_dump()


@router.put("/system", summary="更新系统分析设置")
async def update_system_setting(
    payload: SystemSettingIn, db: AsyncSession = Depends(get_db),
    _perm=Depends(require_permission("config.edit")),
) -> dict:
    row = await config_service.update_system_setting(db, payload)
    return _system_setting_out(row).model_dump()
