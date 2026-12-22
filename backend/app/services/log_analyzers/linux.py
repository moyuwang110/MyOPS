"""Linux 系统日志（systemd journal）分析模板。

关注点：哪些服务在报错、错误聚类、错误时间分布、主机差异、最近错误原文。
"""
from __future__ import annotations

import os
from collections import Counter
from typing import Any

from app.services.log_analyzers import first_value, raw_of, register
from app.services.log_analyzers.common import (
    ERROR_LEVELS,
    WARN_LEVELS,
    bucket_pos,
    is_error_level,
    level_of,
    normalize_message,
    pie_data,
    top_counter,
    ts_text,
)


def _unit_of(item: dict) -> str:
    raw = raw_of(item)
    unit = first_value(raw, "body__unit", "body_unit", "body__syslog_identifier",
                       "body_syslog_identifier", "body__comm", "body_comm")
    if not unit:
        exe = first_value(raw, "body__exe", "body_exe")
        unit = os.path.basename(exe) if exe else "未知"
    return unit


@register("linux")
def analyze(rows: list[dict], ctx: dict) -> dict[str, Any]:
    axis = ctx["axis"]
    total = len(rows)

    trend_total = [0] * len(axis["buckets"])
    trend_error = [0] * len(axis["buckets"])
    trend_warn = [0] * len(axis["buckets"])

    levels: Counter = Counter()
    units: Counter = Counter()
    unit_errors: Counter = Counter()
    unit_alerts: Counter = Counter()
    hosts: Counter = Counter()
    host_errors: Counter = Counter()
    patterns: Counter = Counter()
    pattern_units: dict[str, Counter] = {}
    anomalies: list[dict[str, Any]] = []

    error_count = warn_count = 0
    for item in rows:
        ts = int(item.get("ts") or 0)
        level = level_of(item)
        message = item.get("message") or ""
        host = item.get("host") or "未知"
        unit = _unit_of(item)
        is_error = level in ERROR_LEVELS
        is_warn = level in WARN_LEVELS

        pos = bucket_pos(ts, axis)
        if pos is not None:
            trend_total[pos] += 1
            if is_error:
                trend_error[pos] += 1
            if is_warn:
                trend_warn[pos] += 1

        levels[level] += 1
        units[unit] += 1
        hosts[host] += 1
        if is_error:
            error_count += 1
            unit_errors[unit] += 1
            host_errors[host] += 1
        if is_warn:
            warn_count += 1

        if is_error or is_warn:
            unit_alerts[unit] += 1
            pattern = normalize_message(message)
            patterns[pattern] += 1
            pattern_units.setdefault(pattern, Counter())[unit] += 1

        if is_error:
            anomalies.append({
                "ts": ts, "time": ts_text(ts), "host": host, "unit": unit,
                "level": level, "message": message[:300],
            })

    cards = [
        {"label": "总日志条数", "value": f"{total:,}", "color": "primary"},
        {"label": "错误日志", "value": f"{error_count:,}", "color": "danger"},
        {"label": "警告日志", "value": f"{warn_count:,}", "color": "warning"},
        {"label": "涉及服务 / 主机", "value": f"{len(units):,} / {len(hosts):,}", "color": "success"},
    ]

    pattern_rows = []
    for pattern, count in patterns.most_common(10):
        top_unit = pattern_units.get(pattern, Counter()).most_common(1)
        pattern_rows.append({
            "name": pattern, "value": count,
            "unit": top_unit[0][0] if top_unit else "",
        })

    sections: list[dict[str, Any]] = [
        {
            "type": "line", "title": "日志量趋势（总量 / 错误 / 警告）", "span": 16,
            "x": axis["labels"],
            "series": [
                {"name": "总量", "data": trend_total, "color": "#409EFF", "area": True},
                {"name": "错误", "data": trend_error, "color": "#F56C6C"},
                {"name": "警告", "data": trend_warn, "color": "#E6A23C"},
            ],
        },
        {"type": "pie", "title": "级别分布", "span": 8, "data": pie_data(levels, 8)},
        {"type": "bar", "title": "报错最多的服务 TOP10（错误+警告）", "span": 12,
         "horizontal": True, "series_name": "告警日志数", "color": "#F56C6C",
         "data": top_counter(unit_alerts, 10, unit_errors)},
        {"type": "bar", "title": "错误日志聚类 TOP10", "span": 12,
         "horizontal": True, "series_name": "出现次数", "color": "#E6A23C",
         "data": pattern_rows},
        {"type": "bar", "title": "主机日志量 TOP10（含错误数）", "span": 12,
         "horizontal": True, "series_name": "日志数",
         "data": top_counter(hosts, 10, host_errors)},
        {"type": "pie", "title": "服务分布 TOP8", "span": 12, "data": pie_data(units, 8)},
        {
            "type": "table", "title": "最近错误日志明细", "span": 24,
            "empty": "所选时段无错误日志",
            "columns": [
                {"prop": "time", "label": "时间", "width": 160},
                {"prop": "host", "label": "主机", "width": 140},
                {"prop": "unit", "label": "服务/进程", "width": 160, "showOverflowTooltip": True},
                {"prop": "level", "label": "级别", "width": 80},
                {"prop": "message", "label": "日志内容", "minWidth": 320, "showOverflowTooltip": True},
            ],
            "rows": list(reversed(anomalies))[:100],
        },
    ]

    return {
        "template": "linux",
        "title": "Linux 系统日志分析",
        "cards": cards,
        "sections": sections,
        "summary": {
            "total": total, "errors": error_count, "abnormal": error_count,
            "error_rate": round(error_count * 100 / total, 2) if total else 0.0,
            "unique_ips": 0, "unique_urls": 0,
            "warnings": warn_count, "hosts": len(hosts), "units": len(units),
        },
        "anomalies": list(reversed(anomalies))[:100],
    }
