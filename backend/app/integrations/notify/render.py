"""报告 → 精简通知内容渲染。"""
from __future__ import annotations

from typing import Any

_SEVERITY_COLOR = {
    "灾难": "red", "严重": "red", "一般严重": "orange",
    "警告": "orange", "信息": "blue", "未分类": "grey",
}


def severity_color(severity: str) -> str:
    return _SEVERITY_COLOR.get(severity or "", "orange")


def truncate(text: str, limit: int = 1200) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + " …（内容已截断，详情见报告链接）"


def _pick(result: dict[str, Any], key: str) -> list[Any]:
    value = result.get(key) or []
    return value if isinstance(value, list) else []


def build_notify_view(alert_dict: dict[str, Any], result: dict[str, Any],
                      link: str) -> dict[str, Any]:
    # 修复建议：优先取 remediation 列表（支持 dict {step/action} 或纯字符串），
    # 不足时兜底根因和影响描述，保证至少有一段可读文本
    remediation: list[str] = []
    for item in _pick(result, "remediation")[:5]:
        text = (
            str(item).strip()
            if not isinstance(item, dict)
            else str(item.get("step") or item.get("action") or "").strip()
        )
        if text:
            remediation.append(text)

    # 兜底：没有 remediation 时，用 root_causes 作为修复建议的起点说明
    if not remediation:
        for item in _pick(result, "root_causes")[:2]:
            if isinstance(item, dict):
                cause = str(item.get("cause") or item.get("root_cause") or "").strip()
                if cause:
                    remediation.append(f"排查方向：{cause}")
            elif item:
                remediation.append(f"排查方向：{item}")

    host_display = alert_dict.get("host_ip") or alert_dict.get("host") or ""

    return {
        "title": alert_dict.get("title") or "Zabbix 告警",
        "severity": alert_dict.get("severity") or "",
        "host": alert_dict.get("host") or "",
        "host_ip": alert_dict.get("host_ip") or "",
        "host_display": host_display,
        "status": alert_dict.get("status") or "problem",
        "time": alert_dict.get("occurred_at") or "",
        "message": alert_dict.get("message") or alert_dict.get("title") or "",
        "remediation": remediation,
        "link": link,
    }


def render_markdown(view: dict[str, Any], max_len: int = 3600) -> str:
    # 用户定制模板：四字段 + 可选链接
    host = view.get("host_display") or view.get("host_ip") or view.get("host") or "-"
    time_ = view.get("time") or "-"
    message = view.get("message") or view.get("title") or "-"
    fixes = view.get("remediation") or []

    lines = [
        f"**告警主机**：{host}",
        f"**告警时间**：{time_}",
        f"**告警信息**：{message}",
        "",
        "**修复建议**：",
    ]
    if fixes:
        for i, s in enumerate(fixes, 1):
            lines.append(f"> {i}. {s}")
    else:
        lines.append("> 暂无 AI 修复建议，请登录平台查看详情")

    if view.get("link"):
        lines.append("")
        lines.append(f"[查看完整分析报告]({view['link']})")

    text = "\n".join(lines)
    return truncate(text, max_len)
