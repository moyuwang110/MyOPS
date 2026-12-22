"""清理 OpenObserve 非错误级别日志：仅保留「错误」及以上级别。

OpenObserve 不支持按条件删除，采用「导出保留数据 → 删除流 → 回灌 → 校验」流程：
1. 用 SQL 宽口径粗筛可能的错误日志（宁可多取，避免误删）；
2. 按系统日志页同一套归一化规则精确判定级别（严重/错误 才保留）；
3. 备份保留记录到 NDJSON（含 _timestamp，可原样恢复）；
4. 删除日志流后通过 /_json 批量回灌；
5. 校验条数、时间范围与级别分布。

用法（在 backend 容器内执行）：
    python /tmp/purge_openobserve_non_error.py --dry-run     # 仅导出备份与统计
    python /tmp/purge_openobserve_non_error.py --execute     # 执行删除并回灌
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import time
from typing import Any

import httpx

from app.core.database import AsyncSessionLocal
from app.integrations.logs.openobserve import (
    _MESSAGE_FALLBACK_FIELDS,
    _extract_level,
    _pick_field,
)
from app.models.constants import CFG_LOG_PLATFORM
from app.services.config_service import decrypt_settings, get_config_by_provider

KEEP_LEVELS = {"严重", "错误"}
BATCH = 1000
WINDOW_DAYS = 90
BACKUP_DIR = os.environ.get("O2_BACKUP_DIR", "/tmp/o2_backup")

# 各流的宽口径粗筛条件（覆盖级别字段与消息关键字，避免漏掉错误日志）
COARSE_FILTERS = {
    "default": (
        "str_match(\"body\", 'error') OR str_match(\"body\", 'critical') "
        "OR str_match(\"body\", 'fatal') OR str_match(\"body\", 'panic') "
        "OR str_match(\"body\", 'severe')"
    ),
    "linux": (
        "\"body_priority\" IN ('0','1','2','3') "
        "OR str_match(\"body_message\", 'error') OR str_match(\"body_message\", 'fatal') "
        "OR str_match(\"body_message\", 'crit') OR str_match(\"body_message\", 'panic')"
    ),
    "nginx": (
        "str_match(\"log\", 'error') OR str_match(\"log\", 'crit') "
        "OR str_match(\"log\", 'emerg') OR str_match(\"log\", 'alert')"
    ),
    "windows": "\"body_level\" IN ('0','1','2','错误','严重')",
}


def _headers(conf: dict[str, Any]) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    user, password = conf.get("username", ""), conf.get("password", "")
    if user:
        raw = f"{user}:{password}".encode()
        headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
    return headers


async def _search(conf: dict[str, Any], sql: str,
                  start_us: int, end_us: int) -> list[dict]:
    body = {"query": {"sql": sql, "start_time": start_us, "end_time": end_us,
                      "from": 0, "size": BATCH}}
    url = f"{conf['url'].rstrip('/')}/api/{conf.get('org', 'default')}/_search"
    async with httpx.AsyncClient(verify=False, timeout=180) as http:
        resp = await http.post(url, json=body, headers=_headers(conf))
    if not resp.text.strip():
        # 流刚重建时可能返回空响应，按无数据处理
        return []
    try:
        data = resp.json()
    except ValueError as exc:
        raise RuntimeError(
            f"查询响应异常（HTTP {resp.status_code}）：{resp.text[:200]}"
        ) from exc
    if data.get("code") not in (None, 200) or data.get("error"):
        raise RuntimeError(f"查询失败：{data}")
    return data.get("hits") or []


def _hit_level(hit: dict) -> str:
    message = _pick_field(hit, _MESSAGE_FALLBACK_FIELDS)[1]
    return _extract_level(hit, "level", str(message))


async def export_keep(conf: dict[str, Any], stream: str) -> list[dict]:
    """导出该流中级别为「严重/错误」的记录（含原始字段与 _timestamp）。"""
    cond = COARSE_FILTERS.get(stream)
    if cond is None:
        raise RuntimeError(f"未定义 {stream} 的粗筛条件")
    now = int(time.time())
    start_us, end_us = (now - WINDOW_DAYS * 86400) * 1_000_000, now * 1_000_000
    last_ts, kept, scanned = 0, [], 0
    while True:
        sql = (f'SELECT * FROM "{stream}" WHERE ({cond}) AND _timestamp > {last_ts} '
               f'ORDER BY _timestamp ASC')
        hits = await _search(conf, sql, start_us, end_us)
        if not hits:
            break
        scanned += len(hits)
        for hit in hits:
            if _hit_level(hit) in KEEP_LEVELS:
                kept.append(hit)
        last_ts = int(hits[-1].get("_timestamp") or 0)
        if len(hits) < BATCH:
            break
    print(f"[{stream}] 粗筛 {scanned} 条，保留错误及以上 {len(kept)} 条")
    return kept


async def delete_stream(conf: dict[str, Any], stream: str) -> None:
    url = f"{conf['url'].rstrip('/')}/api/{conf.get('org', 'default')}/streams/{stream}"
    async with httpx.AsyncClient(verify=False, timeout=180) as http:
        resp = await http.delete(url, headers=_headers(conf))
    print(f"[{stream}] 删除流 HTTP {resp.status_code} {resp.text[:120]}")


async def restore_rows(conf: dict[str, Any], stream: str, rows: list[dict]) -> None:
    """回灌保留记录；删除流是异步操作，遇到 being deleted 时等待重试。"""
    if not rows:
        print(f"[{stream}] 无需回灌（保留 0 条）")
        return
    url = f"{conf['url'].rstrip('/')}/api/{conf.get('org', 'default')}/{stream}/_json"
    for i in range(0, len(rows), 500):
        chunk = rows[i:i + 500]
        payload = json.dumps(chunk, ensure_ascii=False)
        for attempt in range(24):
            async with httpx.AsyncClient(verify=False, timeout=180) as http:
                resp = await http.post(url, content=payload, headers=_headers(conf))
            if resp.status_code < 300:
                break
            if "being deleted" in resp.text and attempt < 23:
                await asyncio.sleep(5)
                continue
            raise RuntimeError(f"[{stream}] 回灌失败 HTTP {resp.status_code}: {resp.text[:200]}")
    print(f"[{stream}] 已回灌 {len(rows)} 条")


async def _fetch_range(conf: dict[str, Any], stream: str,
                       min_ts: int, max_ts: int) -> list[dict]:
    """按时间范围分页读取记录（_timestamp 为微秒；单次查询上限 BATCH 条）。"""
    start_us, end_us = min_ts, max_ts + 1
    last, out = min_ts - 1, []
    while True:
        hits = await _search(
            conf,
            f'SELECT * FROM "{stream}" WHERE _timestamp > {last} AND _timestamp <= {max_ts} '
            f'ORDER BY _timestamp ASC',
            start_us, end_us,
        )
        if not hits:
            break
        out.extend(hits)
        last = int(hits[-1].get("_timestamp") or 0)
        if len(hits) < BATCH:
            break
    return out


async def verify(conf: dict[str, Any], stream: str, rows: list[dict]) -> bool:
    """校验备份时间范围内数据完整性与级别正确性（排除清理后新采集的日志）。"""
    if not rows:
        return True
    mn = min(int(r["_timestamp"]) for r in rows)
    mx = max(int(r["_timestamp"]) for r in rows)
    hits: list[dict] = []
    for attempt in range(12):
        try:
            hits = await _fetch_range(conf, stream, mn, mx)
        except RuntimeError:
            await asyncio.sleep(5)
            continue
        if len(hits) >= len(rows):
            break
        await asyncio.sleep(5)
    levels: dict[str, int] = {}
    for hit in hits:
        level = _hit_level(hit)
        levels[level] = levels.get(level, 0) + 1
    bad = {k: v for k, v in levels.items() if k not in KEEP_LEVELS}
    ok = bad == {} and len(hits) == len(rows)
    print(f"[{stream}] 校验：剩余 {len(hits)} 条（预期 {len(rows)}），级别 {levels}，非错误残留 {bad}")
    return ok


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true", help="执行删除与回灌")
    parser.add_argument("--dry-run", action="store_true", help="仅导出备份与统计")
    parser.add_argument("--streams", default="", help="仅处理指定流，逗号分隔")
    args = parser.parse_args()
    if not args.execute and not args.dry_run:
        parser.error("必须指定 --dry-run 或 --execute")

    async with AsyncSessionLocal() as db:
        row = await get_config_by_provider(db, CFG_LOG_PLATFORM, "openobserve")
        if row is None:
            raise RuntimeError("未配置 OpenObserve")
        conf = decrypt_settings(row)
    conf["verify_ssl"] = False

    streams = [s.strip() for s in args.streams.split(",") if s.strip()] or list(COARSE_FILTERS)
    os.makedirs(BACKUP_DIR, exist_ok=True)

    # 第一步：优先复用已有备份（避免重复执行时覆盖已导出的保留数据）
    backups: dict[str, list[dict]] = {}
    for stream in streams:
        path = os.path.join(BACKUP_DIR, f"{stream}.ndjson")
        existing: list[dict] = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                existing = [json.loads(line) for line in fh if line.strip()]
        if existing:
            backups[stream] = existing
            print(f"[{stream}] 复用已有备份 {path}（{len(existing)} 条）")
            continue
        rows = await export_keep(conf, stream)
        with open(path, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        backups[stream] = rows
        print(f"[{stream}] 备份写入 {path}（{len(rows)} 条）")

    if args.dry_run:
        print("dry-run 完成，未修改任何数据")
        return

    print("开始删除并回灌……")
    all_ok = True
    for stream in streams:
        await delete_stream(conf, stream)
        await restore_rows(conf, stream, backups[stream])
    # OpenObserve 索引为异步写入，稍等后校验
    await asyncio.sleep(5)
    for stream in streams:
        if not await verify(conf, stream, backups[stream]):
            all_ok = False
    print("清理完成：" + ("全部校验通过" if all_ok else "存在校验不通过项，请检查备份文件"))


if __name__ == "__main__":
    asyncio.run(main())
