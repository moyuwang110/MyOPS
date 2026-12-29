"""日志中心 - 日志分析：按日志类型分发到独立分析模板，并支持 CSV 导出。

扩展约定：在 `app/services/log_analyzers/` 新增模块，实现
`analyze(rows, ctx) -> dict` 并用 `@register("sqlserver")` 注册，
即可获得独立分析模板与前端渲染，无需修改本文件或前端核心代码。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError
from app.integrations.logs import build_platform_client
from app.integrations.logs.base import LogQuery
from app.models.constants import CFG_LOG_PLATFORM
from app.services import log_analyzers
from app.services.config_service import decrypt_settings, get_config_by_provider
from app.services.log_service import resolve_host_tokens
from app.services.log_analyzers.common import build_axis

MAX_ROWS = 5000


async def _fetch(db: AsyncSession, platform: str, stream: str, hosts: list[str],
                 start_ts: int, end_ts: int, keyword: str) -> list[dict]:
    key = platform or "openobserve"
    row = await get_config_by_provider(db, CFG_LOG_PLATFORM, key)
    if row is None:
        raise BizError("未配置日志平台，请先在系统配置中启用", code="not_found")
    conf = decrypt_settings(row)
    if stream:
        conf["stream"] = stream
    client = build_platform_client(key, conf)
    hosts = await resolve_host_tokens(db, hosts)
    query = LogQuery(start_ts=start_ts, end_ts=end_ts, keyword=keyword or "",
                     hosts=hosts, limit=MAX_ROWS)
    return await client.query(query)


def build_result(rows: list[dict], stream: str, start_ts: int, end_ts: int,
                 truncated: bool = False) -> dict[str, Any]:
    """把已拉取的日志行交给对应分析模板，返回 cards + sections 结构。"""
    ctx = {"stream": stream, "start_ts": start_ts, "end_ts": end_ts,
           "axis": build_axis(start_ts, end_ts)}

    analyzer = log_analyzers.get_analyzer(stream) or log_analyzers.get_analyzer("generic")
    if analyzer is None:
        raise BizError("暂无可用日志分析器", code="not_supported")

    result = analyzer(rows, ctx)
    result.update({
        "stream": stream,
        "range": {"start": start_ts, "end": end_ts},
        "total": len(rows),
        "truncated": truncated,
        "template": result.get("template") or stream,
    })
    return result


async def analyze(db: AsyncSession, platform: str, stream: str, hosts: list[str],
                  start_ts: int, end_ts: int, keyword: str = "") -> dict[str, Any]:
    """拉取日志后交给对应类型的分析模板，返回 cards + sections 结构。"""
    rows = await _fetch(db, platform, stream, hosts, start_ts, end_ts, keyword)
    truncated = len(rows) >= MAX_ROWS
    rows = rows[:MAX_ROWS]
    return build_result(rows, stream, start_ts, end_ts, truncated)


def to_csv(result: dict[str, Any]) -> str:
    """通用导出：按模板卡片与各分析区块输出，适配任意新增日志类型。"""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([result.get("title") or "日志分析报告"])
    writer.writerow(["日志类型", result.get("stream", "")])
    writer.writerow([])
    writer.writerow(["核心指标", "数值"])
    for card in result.get("cards") or []:
        writer.writerow([card.get("label", ""), card.get("value", "")])

    for section in result.get("sections") or []:
        stype = section.get("type")
        writer.writerow([])
        writer.writerow([section.get("title", "")])
        if stype == "line":
            series = section.get("series") or []
            writer.writerow(["时间"] + [s.get("name", "") for s in series])
            for idx, label in enumerate(section.get("x") or []):
                writer.writerow([label] + [s["data"][idx] if idx < len(s.get("data") or []) else ""
                                           for s in series])
        elif stype in {"pie", "bar"}:
            writer.writerow(["名称", "数量", "其中异常"])
            for item in section.get("data") or []:
                writer.writerow([item.get("name", ""), item.get("value", ""),
                                 item.get("errors", "")])
        elif stype == "table":
            columns = section.get("columns") or []
            writer.writerow([c.get("label", "") for c in columns])
            for row in section.get("rows") or []:
                writer.writerow([row.get(c.get("prop"), "") for c in columns])
    return "\ufeff" + buf.getvalue()
