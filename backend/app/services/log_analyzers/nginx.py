"""Nginx 访问日志分析模板。

关注点（日常排障习惯）：请求量趋势、错误/异常请求、状态码、慢/大请求来源、
高频 URL 与客户端 IP、来源与终端分布、异常请求明细。
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.services.log_analyzers import register
from app.services.log_analyzers.common import (
    browser_of,
    bucket_pos,
    human_bytes,
    is_error_level,
    level_of,
    os_of,
    pie_data,
    referer_host,
    top_counter,
    ts_text,
)

_NGINX_RE = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<url>\S+)[^"]*" (?P<status>\d{3}) (?P<bytes>\d+|-)'
    r'(?: "(?P<referer>[^"]*)" "(?P<ua>[^"]*)")?'
)


def parse_line(message: str) -> dict[str, Any] | None:
    match = _NGINX_RE.match((message or "").strip())
    if not match:
        return None
    data = match.groupdict()
    data["url"] = (data.get("url") or "").split("?")[0]
    return data


@register("nginx")
def analyze(rows: list[dict], ctx: dict) -> dict[str, Any]:
    axis = ctx["axis"]
    step = axis["step"]
    total = len(rows)

    trend_total = [0] * len(axis["buckets"])
    trend_4xx = [0] * len(axis["buckets"])
    trend_5xx = [0] * len(axis["buckets"])

    status_codes: Counter = Counter()
    methods: Counter = Counter()
    referers: Counter = Counter()
    browsers: Counter = Counter()
    os_counter: Counter = Counter()
    urls: Counter = Counter()
    url_errors: Counter = Counter()
    ips: Counter = Counter()
    ip_errors: Counter = Counter()

    error_count = abnormal_count = 0
    total_bytes = 0
    parsed_count = 0
    anomalies: list[dict[str, Any]] = []

    for item in rows:
        ts = int(item.get("ts") or 0)
        level = level_of(item)
        message = item.get("message") or ""
        host = item.get("host") or ""
        parsed = parse_line(message)
        status = int(parsed["status"]) if parsed else None
        pos = bucket_pos(ts, axis)

        is_error = is_error_level(level) or (status is not None and status >= 500)
        is_abnormal = is_error or (status is not None and status >= 400)
        if pos is not None:
            trend_total[pos] += 1
            if status is not None and 400 <= status < 500:
                trend_4xx[pos] += 1
            if status is not None and status >= 500:
                trend_5xx[pos] += 1
        if is_error:
            error_count += 1
        if is_abnormal:
            abnormal_count += 1

        if parsed:
            parsed_count += 1
            status_codes[parsed["status"]] += 1
            methods[parsed.get("method") or "未知"] += 1
            referers[referer_host(parsed.get("referer") or "")] += 1
            browsers[browser_of(parsed.get("ua") or "")] += 1
            os_counter[os_of(parsed.get("ua") or "")] += 1
            urls[parsed["url"]] += 1
            ips[parsed["ip"]] += 1
            if parsed.get("bytes", "-").isdigit():
                total_bytes += int(parsed["bytes"])
            if is_abnormal:
                url_errors[parsed["url"]] += 1
                ip_errors[parsed["ip"]] += 1

        if is_abnormal:
            anomalies.append({
                "ts": ts,
                "time": ts_text(ts),
                "host": host,
                "ip": (parsed or {}).get("ip", ""),
                "method": (parsed or {}).get("method", ""),
                "url": (parsed or {}).get("url", ""),
                "status": status if status is not None else "",
                "size": (parsed or {}).get("bytes", ""),
                "referer": (parsed or {}).get("referer", ""),
                "ua": (parsed or {}).get("ua", ""),
                "level": level,
                "message": message[:300],
            })

    error_rate = round(error_count * 100 / total, 2) if total else 0.0
    avg_bytes = total_bytes / parsed_count if parsed_count else 0

    status_groups: Counter = Counter()
    for code, count in status_codes.items():
        status_groups[f"{code[0]}xx"] += count

    cards = [
        {"label": "总请求数", "value": f"{total:,}", "color": "primary"},
        {"label": "异常请求（4xx/5xx）", "value": f"{abnormal_count:,}", "color": "warning"},
        {"label": "服务端错误（5xx）", "value": f"{sum(v for k, v in status_codes.items() if k.startswith('5')):,}",
         "color": "danger"},
        {"label": "错误率 / 独立 IP", "value": f"{error_rate}% / {len(ips):,}", "color": "success"},
        {"label": "总流量 / 平均响应", "value": f"{human_bytes(total_bytes)} / {human_bytes(avg_bytes)}",
         "color": "info"},
        {"label": "独立 URL", "value": f"{len(urls):,}", "color": "primary"},
    ]

    sections: list[dict[str, Any]] = [
        {
            "type": "line", "title": "请求趋势（总量 / 4xx / 5xx）", "span": 16,
            "x": axis["labels"],
            "series": [
                {"name": "请求数", "data": trend_total, "color": "#409EFF", "area": True},
                {"name": "4xx", "data": trend_4xx, "color": "#E6A23C"},
                {"name": "5xx", "data": trend_5xx, "color": "#F56C6C"},
            ],
        },
        {"type": "pie", "title": "状态码分布", "span": 8,
         "data": pie_data(status_codes, 8)},
        {"type": "bar", "title": "高频访问地址 TOP10（含异常次数）", "span": 12,
         "horizontal": True, "series_name": "请求数",
         "data": top_counter(urls, 10, url_errors)},
        {"type": "bar", "title": "客户端 IP TOP10（含异常次数）", "span": 12,
         "horizontal": True, "series_name": "请求数", "color": "#67C23A",
         "data": top_counter(ips, 10, ip_errors)},
        {"type": "pie", "title": "请求来源", "span": 8, "data": pie_data(referers, 8)},
        {"type": "pie", "title": "客户端浏览器", "span": 8, "data": pie_data(browsers, 8)},
        {"type": "pie", "title": "客户端操作系统", "span": 8, "data": pie_data(os_counter, 8)},
        {"type": "bar", "title": "请求方法分布", "span": 12, "horizontal": False,
         "series_name": "请求数", "data": top_counter(methods, 6)},
        {"type": "bar", "title": "状态码分组", "span": 12, "horizontal": False,
         "series_name": "请求数", "color": "#909399", "data": [
             {"name": k, "value": v} for k, v in sorted(status_groups.items())
         ]},
        {
            "type": "table", "title": "异常请求明细", "span": 24,
            "empty": "所选时段无 4xx / 5xx 请求",
            "columns": [
                {"prop": "time", "label": "时间", "width": 160},
                {"prop": "ip", "label": "客户端 IP", "width": 130},
                {"prop": "method", "label": "方法", "width": 70},
                {"prop": "url", "label": "URL", "minWidth": 220, "showOverflowTooltip": True},
                {"prop": "status", "label": "状态码", "width": 80},
                {"prop": "size", "label": "大小(B)", "width": 90},
                {"prop": "referer", "label": "来源", "width": 170, "showOverflowTooltip": True},
                {"prop": "ua", "label": "User-Agent", "minWidth": 220, "showOverflowTooltip": True},
                {"prop": "host", "label": "日志主机", "width": 110},
            ],
            "rows": list(reversed(anomalies))[:100],
        },
    ]

    return {
        "template": "nginx",
        "title": "Nginx 访问日志分析",
        "cards": cards,
        "sections": sections,
        "summary": {
            "total": total, "errors": error_count, "abnormal": abnormal_count,
            "error_rate": error_rate, "unique_ips": len(ips), "unique_urls": len(urls),
        },
        "anomalies": list(reversed(anomalies))[:100],
    }
