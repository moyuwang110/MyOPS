"""统一日志查询接口。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.exceptions import BizError
from app.integrations.logs.log_helpers import split_keywords
from app.services import log_ai_service, log_analysis_service, log_service, zabbix_service

router = APIRouter(prefix="/logs", tags=["logs"],
                   dependencies=[Depends(get_current_user),
                                 Depends(require_permission("log.view"))])


class LogAIRequest(BaseModel):
    platform: str = "openobserve"
    stream: str = "linux"
    hosts: str = ""
    start: str | None = None
    end: str | None = None
    keyword: str = ""


@router.get("/platforms", summary="已启用日志平台列表")
async def platforms(db: AsyncSession = Depends(get_db)) -> list[dict]:
    return await log_service.enabled_platforms(db)


@router.get("/streams", summary="日志流列表（OpenObserve）")
async def streams(
    platform: str = Query(default="openobserve", description="日志平台（当前仅 openobserve）"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return {"streams": await log_service.platform_streams(db, platform)}


@router.get("/filters", summary="日志筛选选项（主机名 / 来源）")
async def filters(
    platform: str = Query(default="openobserve", description="日志平台（当前仅 openobserve）"),
    hours: int = Query(default=24, ge=1, le=24 * 7, description="统计最近多少小时的数据"),
    stream: str = Query(default="", description="日志流（为空则用配置的默认流）"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await log_service.log_filters(db, platform, hours=hours, stream=stream or "")


@router.get("/query", summary="统一日志查询")
async def query(
    platform: str = Query(..., description="日志平台（当前仅 openobserve）"),
    start: str | None = None,
    end: str | None = None,
    keyword: str = "",
    host: str = "",
    level: str = Query(default="", description="日志级别，如 严重/错误/警告/信息"),
    levels: str = Query(default="", description="多选级别，逗号分隔（与 level 取并集）"),
    hosts: str = Query(default="", description="多选主机，逗号分隔（与 host 取并集）"),
    source: str = Query(default="", description="来源，如 input/job/index"),
    stream: str = Query(default="", description="日志流（为空则用配置的默认流）"),
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> dict:
    now = int(time.time())
    try:
        start_ts = zabbix_service.parse_time(start) or now - 1800
        end_ts = zabbix_service.parse_time(end) or now
    except ValueError as exc:
        raise BizError(str(exc), code="bad_time")
    keywords = split_keywords(keyword)
    level_list = split_keywords(levels) if levels else []
    host_list = split_keywords(hosts) if hosts else []
    return await log_service.query_logs(
        db, platform=platform, start_ts=start_ts, end_ts=end_ts,
        keyword=keyword, host=host, level=level, source=source,
        limit=limit, keywords=keywords or None, stream=stream or "",
        levels=level_list, hosts=host_list,
    )


@router.get("/analysis", summary="日志分析（多维统计）")
async def analysis(
    platform: str = Query(default="openobserve", description="日志平台（当前仅 openobserve）"),
    stream: str = Query(default="nginx", description="日志类型/日志流，如 nginx/应用日志"),
    hosts: str = Query(default="", description="多选主机，逗号分隔"),
    start: str | None = None,
    end: str | None = None,
    keyword: str = "",
    db: AsyncSession = Depends(get_db),
) -> dict:
    now = int(time.time())
    try:
        start_ts = zabbix_service.parse_time(start) or now - 3600
        end_ts = zabbix_service.parse_time(end) or now
    except ValueError as exc:
        raise BizError(str(exc), code="bad_time")
    host_list = split_keywords(hosts) if hosts else []
    return await log_analysis_service.analyze(
        db, platform, stream or "nginx", host_list, start_ts, end_ts, keyword)


@router.get("/analysis/export", summary="导出日志分析结果（CSV）")
async def analysis_export(
    platform: str = Query(default="openobserve"),
    stream: str = Query(default="nginx"),
    hosts: str = Query(default=""),
    start: str | None = None,
    end: str | None = None,
    keyword: str = "",
    db: AsyncSession = Depends(get_db),
) -> Response:
    now = int(time.time())
    try:
        start_ts = zabbix_service.parse_time(start) or now - 3600
        end_ts = zabbix_service.parse_time(end) or now
    except ValueError as exc:
        raise BizError(str(exc), code="bad_time")
    result = await log_analysis_service.analyze(
        db, platform, stream or "nginx",
        split_keywords(hosts) if hosts else [], start_ts, end_ts, keyword)
    filename = f"log-analysis-{stream or 'all'}-{now}.csv"
    return Response(
        content=log_analysis_service.to_csv(result),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/analysis/ai", summary="日志 AI 分析报告")
async def analysis_ai(
    payload: LogAIRequest,
    db: AsyncSession = Depends(get_db),
    _perm=Depends(require_permission("analysis.run")),
) -> dict:
    now = int(time.time())
    try:
        start_ts = zabbix_service.parse_time(payload.start) or now - 3600
        end_ts = zabbix_service.parse_time(payload.end) or now
    except ValueError as exc:
        raise BizError(str(exc), code="bad_time")
    host_list = split_keywords(payload.hosts) if payload.hosts else []
    return await log_ai_service.analyze_logs(
        db,
        platform=payload.platform or "openobserve",
        stream=payload.stream or "linux",
        hosts=host_list,
        start_ts=start_ts,
        end_ts=end_ts,
        keyword=payload.keyword or "",
    )
