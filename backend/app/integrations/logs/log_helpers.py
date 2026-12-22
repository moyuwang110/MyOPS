"""日志工具：嵌套字段读取、级别猜测。"""
from __future__ import annotations

import re
from typing import Any

# HTTP 状态码匹配（如 "HTTP/1.1" 200 或 " 404 "）
_HTTP_STATUS_RE = re.compile(r'"\s*(\d{3})\s')


def deep_get(data: dict[str, Any], dotted_key: str, default: Any = "") -> Any:
    cur: Any = data
    for part in dotted_key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return default
    return cur


def split_keywords(text: str) -> list[str]:
    """多关键词切分：逗号（含中文逗号）或空白分隔，任一匹配（OR 语义）。"""
    import re as _re
    return [w.strip() for w in _re.split(r"[,\s，]+", text or "") if w.strip()]


def guess_level(text: str) -> str:
    low = text.lower()
    for lv in ("fatal", "panic", "error", "warn", "info", "debug", "trace"):
        if lv in low:
            if lv == "warn":
                return "warning"
            if lv == "panic":
                return "fatal"
            return lv
    # HTTP 访问日志无显式级别时，根据状态码推断：4xx→警告，5xx→错误，其余→信息
    http_match = _HTTP_STATUS_RE.search(text or "")
    if http_match:
        code = int(http_match.group(1))
        if code >= 500:
            return "错误"
        if code >= 400:
            return "警告"
        return "信息"
    return ""
