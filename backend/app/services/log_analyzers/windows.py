"""Windows 事件日志分析模板。

关注点：错误/警告事件量、事件 ID 与来源（通道）分布、具体主机差异、错误事件原文。
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from app.services.log_analyzers import first_value, raw_of, register
from app.services.log_analyzers.common import (
    ERROR_LEVELS,
    WARN_LEVELS,
    bucket_pos,
    level_of,
    pie_data,
    top_counter,
    ts_text,
)


def _event_id(item: dict) -> str:
    return first_value(raw_of(item), "body_event_id_id", "body_eventid",
                       "body_event_id", "event_id", "eventid") or "未知"


def _channel(item: dict) -> str:
    return first_value(raw_of(item), "body_channel", "channel") or "未知"


@register("windows")
def analyze(rows: list[dict], ctx: dict) -> dict[str, Any]:
    axis = ctx["axis"]
    total = len(rows)

    trend_total = [0] * len(axis["buckets"])
    trend_error = [0] * len(axis["buckets"])
    trend_warn = [0] * len(axis["buckets"])

    levels: Counter = Counter()
    event_ids: Counter = Counter()
    event_id_errors: Counter = Counter()
    alert_ids: Counter = Counter()
    channels: Counter = Counter()
    hosts: Counter = Counter()
    host_errors: Counter = Counter()
    anomalies: list[dict[str, Any]] = []

    error_count = warn_count = 0
    for item in rows:
        ts = int(item.get("ts") or 0)
        level = level_of(item)
        message = item.get("message") or ""
        host = item.get("host") or first_value(raw_of(item), "body_computer") or "未知"
        event_id = _event_id(item)
        channel = _channel(item)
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
        event_ids[event_id] += 1
        channels[channel] += 1
        hosts[host] += 1
        if is_error:
            error_count += 1
            event_id_errors[event_id] += 1
            host_errors[host] += 1
        if is_warn:
            warn_count += 1
        if is_error or is_warn:
            alert_ids[event_id] += 1

        if is_error or is_warn:
            anomalies.append({
                "ts": ts, "time": ts_text(ts), "host": host, "channel": channel,
                "event_id": event_id, "level": level, "message": message[:300],
            })

    cards = [
        {"label": "总事件数", "value": f"{total:,}", "color": "primary"},
        {"label": "错误事件", "value": f"{error_count:,}", "color": "danger"},
        {"label": "警告事件", "value": f"{warn_count:,}", "color": "warning"},
        {"label": "涉及主机 / 事件 ID", "value": f"{len(hosts):,} / {len(event_ids):,}", "color": "success"},
    ]

    sections: list[dict[str, Any]] = [
        {
            "type": "line", "title": "事件量趋势（总量 / 错误 / 警告）", "span": 16,
            "x": axis["labels"],
            "series": [
                {"name": "总量", "data": trend_total, "color": "#409EFF", "area": True},
                {"name": "错误", "data": trend_error, "color": "#F56C6C"},
                {"name": "警告", "data": trend_warn, "color": "#E6A23C"},
            ],
        },
        {"type": "pie", "title": "事件级别分布", "span": 8, "data": pie_data(levels, 8)},
        {"type": "bar", "title": "异常事件 ID TOP10（错误+警告）", "span": 12,
         "horizontal": True, "series_name": "事件数", "color": "#F56C6C",
         "data": top_counter(alert_ids, 10, event_id_errors)},
        {"type": "pie", "title": "事件通道分布", "span": 12, "data": pie_data(channels, 8)},
        {"type": "bar", "title": "主机事件数 TOP10（含错误数）", "span": 12,
         "horizontal": True, "series_name": "事件数",
         "data": top_counter(hosts, 10, host_errors)},
        {"type": "bar", "title": "全部事件 ID TOP10", "span": 12,
         "horizontal": True, "series_name": "事件数", "color": "#909399",
         "data": top_counter(event_ids, 10)},
        {
            "type": "table", "title": "错误 / 警告事件明细", "span": 24,
            "empty": "所选时段无错误或警告事件",
            "columns": [
                {"prop": "time", "label": "时间", "width": 160},
                {"prop": "host", "label": "主机", "width": 150, "showOverflowTooltip": True},
                {"prop": "channel", "label": "通道", "width": 110},
                {"prop": "event_id", "label": "事件 ID", "width": 90},
                {"prop": "level", "label": "级别", "width": 80},
                {"prop": "message", "label": "事件内容", "minWidth": 340, "showOverflowTooltip": True},
            ],
            "rows": list(reversed(anomalies))[:100],
        },
    ]

    return {
        "template": "windows",
        "title": "Windows 事件日志分析",
        "cards": cards,
        "sections": sections,
        "summary": {
            "total": total, "errors": error_count, "abnormal": error_count,
            "error_rate": round(error_count * 100 / total, 2) if total else 0.0,
            "unique_ips": 0, "unique_urls": 0,
            "warnings": warn_count, "hosts": len(hosts), "event_ids": len(event_ids),
        },
        "anomalies": list(reversed(anomalies))[:100],
    }
