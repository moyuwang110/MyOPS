"""日志分析公共工具：时间分桶、UA/来源解析、消息归一化。"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

ERROR_LEVELS = {"严重", "错误"}
WARN_LEVELS = {"警告"}
LEVEL_COLORS = {
    "严重": "#F56C6C",
    "错误": "#E6A23C",
    "警告": "#F7BA2A",
    "信息": "#409EFF",
    "调试": "#909399",
    "追踪": "#909399",
    "未知": "#C0C4CC",
}

_NUM_RE = re.compile(r"\b\d{2,}\b")
_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_HEX_RE = re.compile(r"\b0x[0-9a-f]+\b", re.I)


def bucket_step(span: int) -> int:
    if span <= 2 * 3600:
        return 300
    if span <= 12 * 3600:
        return 1800
    if span <= 2 * 86400:
        return 3600
    return 86400


def build_axis(start_ts: int, end_ts: int) -> dict[str, Any]:
    """构造完整时间轴（含空桶），供趋势图对齐。"""
    step = bucket_step(max(end_ts - start_ts, 60))
    start = start_ts - start_ts % step
    buckets: list[int] = []
    cursor = start
    while cursor <= end_ts and len(buckets) < 180:
        buckets.append(cursor)
        cursor += step
    labels = [
        datetime.fromtimestamp(ts).strftime("%m-%d %H:%M") if step < 86400
        else datetime.fromtimestamp(ts).strftime("%m-%d")
        for ts in buckets
    ]
    return {"step": step, "buckets": buckets, "labels": labels}


def bucket_pos(ts: int, axis: dict[str, Any]) -> int | None:
    step = axis["step"]
    start = axis["buckets"][0] if axis["buckets"] else 0
    pos = (ts - ts % step - start) // step
    return pos if 0 <= pos < len(axis["buckets"]) else None


def browser_of(ua: str) -> str:
    u = (ua or "").lower()
    if not u or u == "-":
        return "未知"
    if "micromessenger" in u:
        return "微信内置浏览器"
    if "edg/" in u:
        return "Edge"
    if "chrome/" in u or "crios" in u:
        return "Chrome"
    if "firefox/" in u:
        return "Firefox"
    if "safari/" in u and "chrome" not in u:
        return "Safari"
    if "curl/" in u:
        return "curl"
    if "postman" in u:
        return "Postman"
    if any(k in u for k in ("bot", "spider", "crawler")):
        return "爬虫"
    return "其他"


def os_of(ua: str) -> str:
    u = (ua or "").lower()
    if not u or u == "-":
        return "未知"
    if "windows nt" in u:
        return "Windows"
    if "android" in u:
        return "Android"
    if "iphone" in u or "ipad" in u or "ios" in u:
        return "iOS"
    if "mac os x" in u or "macintosh" in u:
        return "macOS"
    if "linux" in u:
        return "Linux"
    return "其他"


def referer_host(referer: str) -> str:
    ref = (referer or "").strip()
    if not ref or ref == "-":
        return "直接访问"
    try:
        return urlparse(ref).netloc or "直接访问"
    except ValueError:
        return "直接访问"


def normalize_message(message: str, max_len: int = 90) -> str:
    """把消息中的易变部分归一，便于错误聚类统计。"""
    text = (message or "").replace("\n", " ").strip()
    text = _UUID_RE.sub("<uuid>", text)
    text = _IP_RE.sub("<ip>", text)
    text = _HEX_RE.sub("<hex>", text)
    text = _NUM_RE.sub("<n>", text)
    return text[:max_len]


def level_of(item: dict) -> str:
    return (item.get("level") or "未知").strip() or "未知"


def is_error_level(level: str) -> bool:
    return level in ERROR_LEVELS


def human_bytes(size: float) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


def ts_text(ts: int) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else ""


def top_counter(counter: Counter, limit: int = 10,
                errors: Counter | None = None) -> list[dict[str, Any]]:
    items = []
    for name, value in counter.most_common(limit):
        item: dict[str, Any] = {"name": name, "value": value}
        if errors is not None:
            item["errors"] = errors.get(name, 0)
        items.append(item)
    return items


def pie_data(counter: Counter, limit: int = 8) -> list[dict[str, Any]]:
    return [{"name": str(name), "value": value}
            for name, value in counter.most_common(limit)]
