"""OpenObserve 查询适配：POST /api/{org}/_search（SQL）。

说明：
- OpenObserve 只提供 Loki 兼容的写入接口，没有 Loki 兼容查询，因此单独实现适配器；
- 时间范围使用微秒，响应中 `_timestamp` 也是微秒；
- 查询语句无参数绑定，所有字符串需转义，stream 与字段名需通过标识符白名单校验。
"""
from __future__ import annotations

import base64
import re
import time
from typing import Any

import httpx

from app.integrations.logs.base import LogPlatformClient, LogQuery
from app.integrations.logs.log_helpers import deep_get, guess_level, split_keywords

# 允许的 stream / 字段标识符（防止 SQL 结构注入）
_IDENT_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
# 关键词为空时用于检索全部字段的伪字段名
_ALL_FIELDS = "__all__"

# 日志级别归一化映射：无论中英文输入，统一输出中文标准值
_LEVEL_MAP = {
    "信息": "信息", "信息性": "信息", "information": "信息",
    "informational": "信息", "info": "信息",
    "警告": "警告", "warning": "警告", "warn": "警告",
    "错误": "错误", "error": "错误", "err": "错误",
    "严重": "严重", "关键": "严重", "critical": "严重", "fatal": "严重",
    "详细": "调试", "verbose": "调试", "debug": "调试",
    "审核成功": "信息", "审核失败": "警告",
    "trace": "追踪",
}

# 中文标准级别集合（供过滤白名单校验）
LEVEL_STANDARDS = {"严重", "错误", "警告", "信息", "调试", "追踪"}

# 不同采集器的字段差异：OTel filelog 用 body / host_name，
# systemd journal 用 body_message / body_priority，避免级别与内容取空
_MESSAGE_FALLBACK_FIELDS = ("message", "msg", "log", "body", "body_message",
                            "content", "text")
_LEVEL_FALLBACK_FIELDS = ("level", "severity", "loglevel", "log_level",
                          "levelname", "level_name", "body_level",
                          "priority", "body_priority")
# systemd journal 优先级（0 最高）：0/1/2 严重、3 错误、4 警告、5/6 信息、7 调试
_SYSLOG_PRIORITY = {"0": "严重", "1": "严重", "2": "严重", "3": "错误",
                    "4": "警告", "5": "信息", "6": "信息", "7": "调试"}
# Windows 事件日志 Level：1 严重、2 错误、3 警告、4 信息、5 详细、0 信息
_WINDOWS_LEVEL = {"0": "信息", "1": "严重", "2": "错误", "3": "警告",
                  "4": "信息", "5": "调试"}


def _pick_field(hit: dict, fields: tuple[str, ...]) -> tuple[str, str]:
    """按顺序取第一个非空字段，返回 (字段名, 值)。"""
    for field in fields:
        value = deep_get(hit, field)
        if value not in (None, ""):
            return field, value
    return "", ""


def _extract_level(hit: dict, level_field: str, message: str) -> str:
    """解析日志级别：配置字段 → 常见级别字段 → 消息关键字推断 → 兜底「信息」。

    兜底为「信息」可保证前端不再出现空级别（"-"），同时行为可预期。
    """
    field, value = "", deep_get(hit, level_field)
    if value not in (None, ""):
        field = level_field
    else:
        field, value = _pick_field(hit, _LEVEL_FALLBACK_FIELDS)
    text = str(value or "").strip()
    fname = field.lower()
    if text.isdigit() and "priority" in fname:
        return _SYSLOG_PRIORITY.get(text, "")
    if text.isdigit() and fname == "body_level":
        # Windows 事件日志的数字级别语义与 syslog 不同
        return _WINDOWS_LEVEL.get(text, "")
    level = normalize_level(text)
    if not level:
        level = normalize_level(guess_level(message))
    return level or "信息"


def normalize_level(value: str) -> str:
    """把中文/英文日志级别统一归一化为中文标准值。"""
    v = str(value or "").strip()
    if not v:
        return ""
    # 精确匹配
    mapped = _LEVEL_MAP.get(v)
    if mapped:
        return mapped
    # 忽略大小写匹配
    low = v.lower()
    mapped = _LEVEL_MAP.get(low)
    if mapped:
        return mapped
    # 子串匹配（兼容 "警告(Warning)" 等混合写法）
    for key, cn in _LEVEL_MAP.items():
        if key in low or key in v:
            return cn
    # 无法识别的原样返回小写
    return v.lower()


class OpenObserveClient(LogPlatformClient):
    platform = "openobserve"

    def __init__(self, conf: dict) -> None:
        super().__init__(conf)
        url = (conf.get("url") or "").rstrip("/")
        if not url:
            raise self._error("OpenObserve 地址未配置")
        self.url = url
        self.org = self._identifier(conf.get("org") or "default", "org")
        self.stream = self._identifier(conf.get("stream") or "default", "stream")
        self.host_field = self._identifier(conf.get("host_field") or "host", "host_field")
        self.message_field = conf.get("message_field") or "message"
        if self.message_field != _ALL_FIELDS:
            self.message_field = self._identifier(self.message_field, "message_field")
        self.level_field = self._identifier(conf.get("level_field") or "level", "level_field")
        self.source_field = self._identifier(conf.get("source_field") or "service", "source_field")
        self.username = conf.get("username", "")
        self.password = conf.get("password", "")
        self.verify_ssl = bool(conf.get("verify_ssl", True))

    def _identifier(self, value: str, name: str) -> str:
        value = str(value or "").strip()
        if not _IDENT_RE.match(value):
            raise self._error(f"{name} 含非法字符：{value!r}")
        return value

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.username:
            raw = f"{self.username}:{self.password}".encode()
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
        return headers

    @staticmethod
    def _quote(value: str) -> str:
        """SQL 单引号字符串转义（O2 查询接口无参数绑定）。"""
        return "'" + str(value).replace("'", "''") + "'"

    def _build_sql(self, q: LogQuery) -> str:
        conditions: list[str] = []
        words = q.keywords if q.keywords is not None else split_keywords(q.keyword)
        if not words and q.keyword.strip():
            words = [q.keyword.strip()]
        words = [w for w in words if w]
        if words:
            if self.message_field == _ALL_FIELDS:
                conds = [f"match_all({self._quote(w)})" for w in words]
            else:
                conds = [
                    f'str_match("{self.message_field}", {self._quote(w)})' for w in words
                ]
            conditions.append("(" + " OR ".join(conds) + ")")
        hosts = [h.strip() for h in (q.hosts or ([q.host] if q.host else [])) if h.strip()]
        if hosts:
            # 多选主机：同一维度内 OR，与关键词条件之间 AND
            host_conds = [f'"{self.host_field}" = {self._quote(h)}' for h in hosts]
            conditions.append("(" + " OR ".join(host_conds) + ")")
        sql = f'SELECT * FROM "{self.stream}"'
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        return sql + " ORDER BY _timestamp ASC"

    async def list_streams(self) -> list[str]:
        """列出组织下所有日志流（stream_type=logs）。"""
        try:
            async with httpx.AsyncClient(verify=self.verify_ssl,
                                        timeout=self.timeout) as http:
                resp = await http.get(
                    f"{self.url}/api/{self.org}/streams", headers=self._headers(),
                )
        except httpx.HTTPError as exc:
            raise self._error(f"请求 OpenObserve 失败: {exc}") from exc
        if resp.status_code != 200:
            raise self._error(f"HTTP {resp.status_code}", resp.text[:300])
        try:
            data = resp.json()
        except ValueError as exc:
            raise self._error("返回非 JSON", resp.text[:300]) from exc
        return sorted(
            s.get("name", "") for s in (data.get("list") or [])
            if s.get("stream_type") == "logs" and s.get("name")
        )

    async def _stream_not_found(self, detail: str) -> None:
        """日志流不存在时，把可用日志流补充到提示里，便于排查。"""
        try:
            streams = await self.list_streams()
        except Exception:  # noqa: BLE001
            streams = []
        hint = f"，可用日志流：{', '.join(streams)}" if streams else ""
        raise self._error(f"日志流 {self.stream!r} 不存在{hint}", detail)

    async def distinct_values(self, field: str, limit: int = 200,
                              hours: int = 24) -> list[str]:
        """获取某字段的去重值列表（按出现次数倒序），用于下拉筛选。

        使用 GROUP BY 而非 DISTINCT，兼容更多 SQL 方言；时间范围默认最近 24 小时。
        """
        field = self._identifier(field, "field")
        now = int(time.time())
        sql = (
            f'SELECT "{field}", count(*) AS _cnt FROM "{self.stream}" '
            f'WHERE "{field}" IS NOT NULL AND "{field}" != \'\' '
            f'GROUP BY "{field}" ORDER BY _cnt DESC LIMIT {int(limit)}'
        )
        body: dict[str, Any] = {
            "query": {
                "sql": sql,
                "start_time": (now - hours * 3600) * 1_000_000,
                "end_time": now * 1_000_000,
                "from": 0,
                "size": limit,
            },
            "search_type": "ui",
            "timeout": int(self.timeout),
        }
        try:
            async with httpx.AsyncClient(verify=self.verify_ssl,
                                        timeout=self.timeout) as http:
                resp = await http.post(
                    f"{self.url}/api/{self.org}/_search",
                    json=body, headers=self._headers(),
                )
        except httpx.HTTPError as exc:
            raise self._error(f"请求 OpenObserve 失败: {exc}") from exc
        if resp.status_code != 200:
            if "stream not found" in (resp.text or "").lower():
                await self._stream_not_found(resp.text[:300])
            raise self._error(f"HTTP {resp.status_code}", resp.text[:300])
        try:
            data = resp.json()
        except ValueError as exc:
            raise self._error("返回非 JSON", resp.text[:300]) from exc
        if data.get("error"):
            raise self._error("OpenObserve 返回错误", str(data)[:300])
        values: list[str] = []
        for hit in data.get("hits") or []:
            v = hit.get(field)
            if v is not None and str(v).strip():
                values.append(str(v))
        return values

    async def query(self, q: LogQuery) -> list[dict]:
        body: dict[str, Any] = {
            "query": {
                "sql": self._build_sql(q),
                "start_time": q.start_ts * 1_000_000,
                "end_time": q.end_ts * 1_000_000,
                "from": 0,
                "size": min(q.limit, 5000),
            },
            "search_type": "ui",
            "timeout": int(self.timeout),
        }
        try:
            async with httpx.AsyncClient(verify=self.verify_ssl,
                                        timeout=self.timeout) as http:
                resp = await http.post(
                    f"{self.url}/api/{self.org}/_search",
                    json=body, headers=self._headers(),
                )
        except httpx.HTTPError as exc:
            raise self._error(f"请求 OpenObserve 失败: {exc}") from exc
        if resp.status_code != 200:
            if "stream not found" in (resp.text or "").lower():
                await self._stream_not_found(resp.text[:300])
            raise self._error(f"HTTP {resp.status_code}", resp.text[:300])
        try:
            data = resp.json()
        except ValueError as exc:
            raise self._error("返回非 JSON", resp.text[:300]) from exc
        if data.get("error"):
            raise self._error("OpenObserve 返回错误", str(data)[:300])

        rows: list[dict] = []
        for hit in data.get("hits") or []:
            try:
                ts = int(hit.get("_timestamp") or 0) // 1_000_000
            except (TypeError, ValueError):
                ts = 0
            host = (deep_get(hit, self.host_field) or hit.get("host")
                    or hit.get("host_name") or deep_get(hit, "body__hostname") or "")
            message = deep_get(hit, self.message_field, "") if self.message_field != _ALL_FIELDS else ""
            if not message:
                _, message = _pick_field(hit, _MESSAGE_FALLBACK_FIELDS)
            level = _extract_level(hit, self.level_field, str(message))
            # host 取不到时（如 nginx 访问日志无 host 字段）回退到 stream 名
            if not host:
                host = self.stream
            source = deep_get(hit, self.source_field) or hit.get("service") or self.stream
            rows.append(self.normalize(
                ts=ts,
                host=str(host),
                source=str(source),
                level=str(level or ""),
                message=str(message),
                raw=hit,
            ))
        rows.sort(key=lambda r: r["ts"])
        return self._filter_rows(rows, q)
