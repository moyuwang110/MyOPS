"""Read-only process evidence for one host, using snapshot time, not ingest time."""
import asyncio
import json
import math
import time
import logging
from app.services import log_service
from app.core.timeutil import to_epoch

log = logging.getLogger(__name__)
KEYS = ('cpu_pct', 'rss_mb', 'read_bps', 'write_bps')
# Verified pilot identity missing from CMDB. Use only for the exact pilot IP.
PILOTS = {'192.168.107.27': 'PGSQL', '192.168.107.212': 'nginx02',
          '192.168.107.213': 'nginx03', '192.168.106.162': 'PD12',
          '192.168.107.120': 'SQL2016'}


def summarize(logs, hosts, start, end, center):
    allowed = {h.casefold() for h in hosts}
    samples = {}
    for record in logs:
        try:
            data = json.loads(record['message'])
            host = data['host'].strip()
            ts = int(data['ts'])
            if host.casefold() not in allowed or not start <= ts <= end:
                continue
            if str(record['host']).casefold() != host.casefold():
                continue
            rows = []
            for p in data['processes'][:50]:
                if not isinstance(p, dict) or type(p.get('pid')) is not int or p['pid'] <= 0:
                    continue
                row = {'name': str(p.get('name') or '?')[:64], 'pid': p['pid'], 'ts': ts}
                for key in KEYS + ('threads',):
                    val = p.get(key)
                    if type(val) in (float, int) and 0 <= val < 1e18 and math.isfinite(val):
                        row[key] = val
                if any(k in row for k in KEYS):
                    rows.append(row)
            if rows:
                samples[host.casefold(), ts] = rows
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            continue
    if len({h for h, _ in samples}) > 1:
        return {'reason': '匹配多台主机，已停止合并，请核对资产映射'}
    if not samples:
        return {'reason': '此时间段没有匹配的进程快照，请核对主机名、采集时间和保留期限'}
    frames = [{'ts': t, 'rows': rows} for (_, t), rows in sorted(samples.items())]
    ranks = {}
    for key in KEYS:
        best = {}
        for frame in frames:
            for row in frame['rows']:
                if row.get(key, 0) <= 0:
                    continue
                ident = (row['name'], row['pid'])
                if ident not in best or row[key] > best[ident][key]:
                    best[ident] = row
        ranks[key] = sorted(best.values(), key=lambda r: -r[key])[:10]
    return dict(host=next(iter(samples))[0], start=start, end=end, center=center,
                count=len(frames), frames=frames, ranks=ranks)


async def _lookup(db, alert, recent):
    now = int(time.time())
    if not recent and not alert.occurred_at:
        return {'reason': '缺少告警时间，无法定位历史快照'}
    center = now if recent else int(to_epoch(alert.occurred_at))
    start, end = center - 900, min(now, center + (0 if recent else 900))
    if end <= start:
        return {'reason': '告警时间超出查询范围'}
    host = (alert.host or '').strip()
    ip = (getattr(alert, 'host_ip', '') or host).strip()
    names = {h for h, addr in await log_service.asset_host_ip_pairs(db) if ip and addr == ip}
    if len({h.lower() for h in names}) > 1 and host.lower() not in {h.lower() for h in names}:
        return {'reason': 'IP 对应多个主机名，请先核对资产映射'}
    if not names and ip in PILOTS:
        names.add(PILOTS[ip])
    if host:
        names.add(host)
    names = {v for h in names for v in (h, h.upper(), h.lower()) if v and ',' not in v}
    if not names:
        return {'reason': '缺少可用的主机标识'}
    result = await log_service.query_logs(db, 'openobserve', start-90, min(now, end+90),
                                          '', '', 200, stream='process_metrics', hosts=sorted(names))
    return summarize(result['logs'], names, start, end, center)


async def collect(db, alert, recent=False):
    try:
        return await asyncio.wait_for(_lookup(db, alert, recent), timeout=8)
    except Exception as exc:
        log.warning('Process evidence unavailable: %s', type(exc).__name__)
        return {'reason': '进程查询暂不可用，请检查 OpenObserve 或重试'}


def evidence(data):
    if not data.get('frames'):
        return {'reason': data.get('reason', '缺少快照')}
    from datetime import datetime, timezone
    out = {'host': data['host'], 'samples': data['count']}
    for key in KEYS:
        out[key] = [
            dict(name=r['name'], pid=r['pid'], value=r[key],
                 UTC=datetime.fromtimestamp(r['ts'], timezone.utc).isoformat(),
                 seconds_from_alert=r['ts'] - data['center'])
            for r in data['ranks'][key][:3]
        ]
    return out
