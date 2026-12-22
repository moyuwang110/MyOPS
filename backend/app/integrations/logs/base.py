"""日志平台适配器基类与归一化结构。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.core.exceptions import IntegrationError


@dataclass
class LogQuery:
    start_ts: int
    end_ts: int
    keyword: str = ""          # 原始查询串（用户输入，平台原生语法）
    host: str = ""
    level: str = ""            # 日志级别筛选（中文标准值，如 严重/错误/警告/信息）
    source: str = ""           # 来源筛选（如 OpenObserve 日志流 / channel）
    limit: int = 100
    # 多关键词（任一匹配，OR 语义）；为空则回退到 keyword
    keywords: list[str] | None = None
    # 多选筛选：同一维度内取并集（OR），不同维度之间取交集（AND）
    levels: list[str] = field(default_factory=list)
    hosts: list[str] = field(default_factory=list)


class LogPlatformClient:
    platform = "base"

    def __init__(self, conf: dict) -> None:
        self.conf = conf
        self.timeout = float(conf.get("timeout") or 15)

    async def query(self, q: LogQuery) -> list[dict]:  # pragma: no cover - 抽象
        raise NotImplementedError

    async def test(self) -> int:
        """连通性测试：返回采样条数。"""
        now = int(datetime.now(timezone.utc).timestamp())
        rows = await self.query(LogQuery(now - 300, now, limit=5))
        return len(rows)

    def _filter_rows(self, rows: list[dict], q: LogQuery) -> list[dict]:
        """归一化后按 level / source 过滤（跨平台统一）。

        level 已在各适配器归一化为中文标准值，前端筛选项也是中文，
        此处做精确等值匹配；同时兼容英文关键词输入（自动转中文）。
        """
        levels: list[str] = []
        raw_levels = q.levels or ([q.level] if q.level else [])
        try:
            from app.integrations.logs.openobserve import normalize_level
            levels = [normalize_level(x) for x in raw_levels if str(x).strip()]
        except Exception:  # noqa: BLE001
            levels = [str(x).strip() for x in raw_levels if str(x).strip()]
        level_set = set(levels)
        src = q.source.strip().lower()
        out: list[dict] = []
        for r in rows:
            # 多选级别：命中任一即保留（并集）
            if level_set and (r.get("level") or "") not in level_set:
                continue
            if src and src not in (r.get("source") or "").lower():
                continue
            out.append(r)
        return out

    def _error(self, message: str, detail=None) -> IntegrationError:
        return IntegrationError(self.platform, message, detail=detail)

    @staticmethod
    def normalize(ts: int | float | None, host: str, source: str,
                  level: str, message: str, raw: dict | None = None) -> dict:
        if ts:
            iso = datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
        else:
            iso = ""
        return {
            "ts": int(ts) if ts else 0,
            "timestamp": iso,
            "host": host or "",
            "source": source or "",
            "level": str(level or ""),
            "message": message or "",
            "raw": raw or {},
        }
