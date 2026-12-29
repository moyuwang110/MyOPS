"""日志统一查询服务（多平台聚合，单平台失败不影响其他平台）。"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConfigMissingError
from app.core.timeutil import to_iso
from app.integrations.logs import build_platform_client
from app.integrations.logs.base import LogQuery
from app.models.asset import CIInstance
from app.models.constants import CFG_LOG_PLATFORM
from app.services.config_service import decrypt_settings, list_configs

logger = logging.getLogger(__name__)


async def _enabled_platform_rows(db: AsyncSession):
    rows = await list_configs(db, CFG_LOG_PLATFORM)
    return [r for r in rows if r.enabled]


def _split_ips(value: Any) -> list[str]:
    """拆分资产里的 IP 字段（可能是空格/逗号分隔的多 IP）。"""
    if isinstance(value, list):
        raw = [str(v) for v in value]
    else:
        raw = str(value or "").replace(",", " ").split()
    return [part.strip() for part in raw if part and part.strip()]


async def asset_host_ip_pairs(db: AsyncSession) -> list[tuple[str, str]]:
    """从资产中心提取 (主机名, IP) 对，用于日志主机名与 IP 的互相映射。

    日志存储的是主机名（如 outline），而用户通常按 IP（192.168.107.150）查找。
    取 server 的 hostname/primary_ip 与 vm 的 guest_hostname/guest_ip。
    """
    if db is None:
        return []
    try:
        rows = (
            await db.execute(
                select(CIInstance.attributes).where(CIInstance.is_deleted.is_(False))
            )
        ).scalars().all()
    except Exception as exc:  # noqa: BLE001
        logger.warning("读取资产主机 IP 映射失败: %s", exc)
        return []
    pairs: list[tuple[str, str]] = []
    for attrs in rows:
        if not isinstance(attrs, dict):
            continue
        host = str(attrs.get("hostname") or attrs.get("guest_hostname") or "").strip()
        if not host:
            continue
        hosts_ip = _split_ips(attrs.get("primary_ip") or attrs.get("guest_ip") or "")
        for ip in hosts_ip:
            pairs.append((host, ip))
    return pairs


async def host_ip_map(db: AsyncSession) -> dict[str, str]:
    """主机名（小写）→ 首个 IP 的映射。"""
    mapping: dict[str, str] = {}
    for host, ip in await asset_host_ip_pairs(db):
        mapping.setdefault(host.lower(), ip)
    return mapping


async def resolve_host_tokens(db: AsyncSession, tokens: list[str]) -> list[str]:
    """把日志主机筛选中的 IP 解析为主机名，主机名保持原样。"""
    tokens = [str(t).strip() for t in tokens if str(t).strip()]
    if not tokens:
        return []
    pairs = await asset_host_ip_pairs(db)
    if not pairs:
        return tokens
    ip_to_host = {ip: host for host, ip in pairs}
    return [ip_to_host.get(token, token) for token in tokens]


async def enabled_platforms(db: AsyncSession) -> list[dict[str, Any]]:
    return [
        {"provider": r.provider, "name": r.name,
         "last_test_ok": r.last_test_ok,
         "last_test_at": to_iso(r.last_test_at)}
        for r in await _enabled_platform_rows(db)
    ]


async def platform_streams(db: AsyncSession, provider: str = "openobserve") -> list[str]:
    """列出平台可用的日志流（当前仅 OpenObserve 支持）。"""
    from app.services.config_service import get_config_by_provider

    row = await get_config_by_provider(db, CFG_LOG_PLATFORM, provider)
    if row is None:
        raise ConfigMissingError(f"日志平台 {provider}（未配置）")
    client = build_platform_client(provider, decrypt_settings(row))
    if not hasattr(client, "list_streams"):
        return []
    return await client.list_streams()


async def log_filters(db: AsyncSession, provider: str = "openobserve",
                      hours: int = 24, stream: str = "") -> dict[str, Any]:
    """获取日志筛选下拉选项：最近 N 小时出现过的主机名与来源（按频次倒序）。"""
    from app.services.config_service import get_config_by_provider

    row = await get_config_by_provider(db, CFG_LOG_PLATFORM, provider)
    if row is None:
        return {"hosts": [], "sources": [], "host_ips": {}}
    client = build_platform_client(row.provider, decrypt_settings(row))
    if stream and stream != getattr(client, "stream", ""):
        client.stream = client._identifier(stream, "stream") if hasattr(client, "_identifier") else stream
    if not hasattr(client, "distinct_values"):
        return {"hosts": [], "sources": [], "host_ips": {}}
    hosts: list[str] = []
    sources: list[str] = []
    try:
        hosts = await client.distinct_values(client.host_field, hours=hours)
    except Exception as exc:  # noqa: BLE001
        logger.warning("获取主机名筛选选项失败: %s", exc)
    try:
        sources = await client.distinct_values(client.source_field, hours=hours)
    except Exception as exc:  # noqa: BLE001
        logger.warning("获取来源筛选选项失败: %s", exc)
    # 日志里存的是主机名，补充主机名 → IP 映射供前端展示和按 IP 搜索
    asset_map = await host_ip_map(db)
    host_ips = {h: asset_map[h.lower()] for h in hosts if h.lower() in asset_map}
    return {"hosts": hosts, "sources": sources, "host_ips": host_ips}


async def query_logs(db: AsyncSession, platform: str, start_ts: int, end_ts: int,
                     keyword: str, host: str, limit: int,
                     keywords: list[str] | None = None,
                     level: str = "", source: str = "",
                     stream: str = "",
                     levels: list[str] | None = None,
                     hosts: list[str] | None = None) -> dict[str, Any]:
    rows = await _enabled_platform_rows(db)
    target = next((r for r in rows if r.provider == platform), None)
    if target is None:
        raise ConfigMissingError(f"日志平台 {platform}（未配置或未启用）")

    client = build_platform_client(target.provider, decrypt_settings(target))
    # 允许查询时指定 stream（覆盖配置的默认 stream）
    if stream and stream != getattr(client, "stream", ""):
        # 通过标识符白名单校验，防止 SQL 注入
        client.stream = client._identifier(stream, "stream") if hasattr(client, "_identifier") else stream
    q = LogQuery(start_ts=start_ts, end_ts=end_ts, keyword=keyword or "",
                 host=(await resolve_host_tokens(db, [host]))[0] if host else "",
                 level=level or "", source=source or "",
                 limit=limit, keywords=keywords,
                 levels=levels or [],
                 hosts=await resolve_host_tokens(db, hosts or []))
    logs = await client.query(q)
    return {
        "platform": platform,
        "name": target.name,
        "total": len(logs),
        "start": start_ts,
        "end": end_ts,
        "logs": logs,
    }


async def collect_alert_logs(db: AsyncSession, host: str, start_ts: int,
                             end_ts: int, keywords: list[str],
                             per_platform_limit: int = 50) -> dict[str, Any]:
    """分析引擎用：跨全部已启用平台收集相关日志。"""
    result: dict[str, Any] = {"platforms": [], "logs": [], "errors": []}
    for row in await _enabled_platform_rows(db):
        try:
            client = build_platform_client(row.provider, decrypt_settings(row))
            q = LogQuery(start_ts=start_ts, end_ts=end_ts, host=host,
                         limit=per_platform_limit, keywords=keywords)
            logs = await client.query(q)
            result["platforms"].append({"provider": row.provider, "name": row.name,
                                        "count": len(logs)})
            for item in logs:
                item["platform"] = row.provider
            result["logs"].extend(logs)
        except Exception as exc:  # noqa: BLE001
            logger.warning("平台 %s 日志收集失败: %s", row.provider, exc)
            result["errors"].append({"provider": row.provider, "message": str(exc)})
    result["logs"].sort(key=lambda x: x.get("ts", 0))
    return result
