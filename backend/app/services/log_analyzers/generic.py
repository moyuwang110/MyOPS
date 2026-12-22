"""通用日志分析模板：未注册专用分析器时的兜底。"""
from __future__ import annotations

from collections import Counter
from typing import Any

from app.services.log_analyzers import register
from app.services.log_analyzers.common import (
    ERROR_LEVELS,
    WARN_LEVELS,
    bucket_pos,
    level_of,
    pie_data,
    top_counter,
    ts_text,
)


@register("default", "generic")
def analyze(rows: list[dict], ctx: dict) -> dict[str, Any]:
    axis = ctx["axis"]
    total = len(rows)
    trend_total = [0] * len(axis["buckets"])
    trend_error = [0] * len(axis["buckets"])
    levels: Counter = Counter()
    hosts: Counter = Counter()
    host_errors: Counter = Counter()
    anomalies: list[dict[str, Any]] = []
    error_count = warn_count = 0

    for item in rows:
        ts = int(item.get("ts") or 0)
        level = level_of(item)
        host = item.get("host") or "未知"
        message = item.get("message") or ""
        is_error = level in ERROR_LEVELS
        pos = bucket_pos(ts, axis)
        if pos is not None:
            trend_total[pos] += 1
            if is_error:
                trend_error[pos] += 1
        levels[level] += 1
        hosts[host] += 1
        if is_error:
            error_count += 1
            host_errors[host] += 1
        if level in WARN_LEVELS:
            warn_count += 1
        if is_error:
            anomalies.append({
                "ts": ts, "time": ts_text(ts), "host": host,
                "level": level, "message": message[:300],
            })

    return {
        "template": "generic",
        "title": "日志分析",
        "cards": [
            {"label": "总日志条数", "value": f"{total:,}", "color": "primary"},
            {"label": "错误日志", "value": f"{error_count:,}", "color": "danger"},
            {"label": "警告日志", "value": f"{warn_count:,}", "color": "warning"},
            {"label": "涉及主机", "value": f"{len(hosts):,}", "color": "success"},
        ],
        "sections": [
            {
                "type": "line", "title": "日志量趋势（总量 / 错误）", "span": 16,
                "x": axis["labels"],
                "series": [
                    {"name": "总量", "data": trend_total, "color": "#409EFF", "area": True},
                    {"name": "错误", "data": trend_error, "color": "#F56C6C"},
                ],
            },
            {"type": "pie", "title": "级别分布", "span": 8, "data": pie_data(levels, 8)},
            {"type": "bar", "title": "主机日志量 TOP10（含错误数）", "span": 24,
             "horizontal": True, "series_name": "日志数",
             "data": top_counter(hosts, 10, host_errors)},
            {
                "type": "table", "title": "错误日志明细", "span": 24,
                "empty": "所选时段无错误日志",
                "columns": [
                    {"prop": "time", "label": "时间", "width": 160},
                    {"prop": "host", "label": "主机", "width": 150},
                    {"prop": "level", "label": "级别", "width": 80},
                    {"prop": "message", "label": "日志内容", "minWidth": 360, "showOverflowTooltip": True},
                ],
                "rows": list(reversed(anomalies))[:100],
            },
        ],
        "summary": {
            "total": total, "errors": error_count, "abnormal": error_count,
            "error_rate": round(error_count * 100 / total, 2) if total else 0.0,
            "unique_ips": 0, "unique_urls": 0,
            "warnings": warn_count, "hosts": len(hosts),
        },
        "anomalies": list(reversed(anomalies))[:100],
    }
