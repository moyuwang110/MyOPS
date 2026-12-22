"""日志分析器注册表。

扩展方式：在 `app/services/log_analyzers/` 下新增模块，实现
`analyze(rows, ctx) -> dict`（返回 cards/sections 模板结果），
并用 `@register("sqlserver")` 注册即可，无需改动核心服务与前端。
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Callable

REGISTRY: dict[str, Callable[[list[dict], dict], dict]] = {}


def register(*names: str) -> Callable:
    """把分析函数注册到指定日志类型（可多个别名，大小写不敏感）。"""

    def decorator(fn: Callable[[list[dict], dict], dict]):
        for name in names:
            REGISTRY[name.lower()] = fn
        return fn

    return decorator


def get_analyzer(stream: str) -> Callable[[list[dict], dict], dict] | None:
    return REGISTRY.get((stream or "").lower())


def raw_of(item: dict) -> dict[str, Any]:
    """取日志原始字段（不同采集器字段名不同，分析时按需回退）。"""
    raw = item.get("raw")
    return raw if isinstance(raw, dict) else {}


def first_value(raw: dict, *fields: str) -> str:
    for field in fields:
        value = raw.get(field)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def top_counter(counter: Counter, limit: int = 10,
                errors: Counter | None = None) -> list[dict[str, Any]]:
    from app.services.log_analyzers.common import top_counter as _impl
    return _impl(counter, limit, errors)


def _autoload() -> None:
    """自动发现并导入本包内的分析器模块（放入新文件即可完成注册）。"""
    import importlib
    import pkgutil

    for module in pkgutil.iter_modules(__path__):
        if module.name in {"common"}:
            continue
        importlib.import_module(f"{__name__}.{module.name}")


_autoload()
