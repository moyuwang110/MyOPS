"""日志 AI 分析：对选定时间范围与筛选条件下的日志生成 AI 诊断报告。"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError
from app.core.timeutil import utcnow
from app.integrations.llm import LLMParserError, parse_structured_json
from app.services import log_analysis_service
from app.services.llm_service import get_llm_chain

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是资深 SRE 运维与日志分析专家。请基于用户提供的【分析条件】【统计分析】【原始日志样本】对日志进行诊断分析。

硬性要求：
1. 只能依据提供的日志与统计结果分析，严禁编造不存在的日志、主机或数据；证据不足时必须明确说明。
2. 关键发现、根因、建议均需可回溯到输入中的日志样本或统计信息。
3. 输出必须且只能是一个合法 JSON 对象（不要输出 markdown 代码围栏、不要输出解释文字），结构严格如下：
{
  "summary": "一句话总体结论",
  "severity": "正常/关注/警告/严重",
  "key_findings": [{"title": "发现标题", "detail": "详细说明", "severity": "高/中/低", "evidence": "支撑该发现的日志或统计摘要"}],
  "root_causes": [{"cause": "可能原因", "confidence": "高/中/低", "reason": "判断依据"}],
  "recommendations": ["处置建议1", "处置建议2"],
  "prevention": ["预防建议1"]
}
其中 severity 只能取 正常/关注/警告/严重；key_findings 至少 1 条、最多 8 条。"""

REPAIR_PROMPT = (
    "你上一次的输出无法解析为合法 JSON，错误：{error}。"
    "请仅输出一个合法 JSON 对象，严格包含 summary/severity/key_findings/"
    "root_causes/recommendations/prevention 字段，不要输出代码围栏或解释文字。"
    "上一次输出如下：\n{previous}"
)

_LEVEL_RANK = {"严重": 0, "错误": 1, "警告": 2, "信息": 3, "调试": 4, "追踪": 5}


def _fmt_ts(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _sample_logs(rows: list[dict], limit: int = 80) -> list[dict]:
    """按严重级别优先抽取日志样本，再按时间排序，避免信息日志淹没错误。"""
    ranked = sorted(
        enumerate(rows),
        key=lambda pair: (
            _LEVEL_RANK.get(str(pair[1].get("level") or ""), 9),
            -int(pair[1].get("ts") or 0),
        ),
    )
    chosen = [row for _, row in ranked[:limit]]
    chosen.sort(key=lambda r: int(r.get("ts") or 0))
    return chosen


def _stats_brief(stats: dict[str, Any]) -> str:
    """把统计模板的 cards/sections 压缩成适合放进 Prompt 的文本。"""
    lines: list[str] = []
    cards = stats.get("cards") or []
    if cards:
        lines.append("指标：" + "；".join(f"{c.get('label')}={c.get('value')}" for c in cards))
    for section in stats.get("sections") or []:
        title = section.get("title") or ""
        if not title:
            continue
        if section.get("type") == "table":
            rows = section.get("rows") or []
            lines.append(f"[{title}] {len(rows)} 条明细")
            for row in rows[:10]:
                lines.append("  " + json.dumps(row, ensure_ascii=False)[:400])
        elif section.get("type") == "line":
            series = section.get("series") or []
            lines.append(
                f"[{title}] " + "；".join(
                    f"{s.get('name')} 合计 {sum(v for v in (s.get('data') or []) if isinstance(v, (int, float)))}"
                    for s in series
                )
            )
        else:
            data = section.get("data") or []
            if data:
                lines.append(f"[{title}] " + json.dumps(data[:10], ensure_ascii=False)[:800])
    text = "\n".join(lines)
    return text[:5000]


def _build_messages(stream: str, hosts: list[str], start_ts: int, end_ts: int,
                    keyword: str, stats: dict[str, Any], rows: list[dict],
                    truncated: bool) -> list[dict[str, str]]:
    lines = ["【分析条件】"]
    lines.append(f"- 日志类型/流：{stream}")
    lines.append(f"- 主机：{'、'.join(hosts) if hosts else '全部主机'}")
    lines.append(f"- 时间范围：{_fmt_ts(start_ts)} ~ {_fmt_ts(end_ts)}")
    if keyword:
        lines.append(f"- 关键词：{keyword}")
    lines.append(f"- 命中日志：{len(rows)} 条" + ("（已达单次上限，仅分析最近 5000 条）" if truncated else ""))
    lines.append("\n【统计分析】")
    lines.append(_stats_brief(stats) or "无统计信息")
    lines.append("\n【原始日志样本】（按严重级别优先抽取，时间已按 UTC 显示）")
    sample = _sample_logs(rows)
    if sample:
        for idx, item in enumerate(sample, 1):
            ts = _fmt_ts(item.get("ts") or 0)
            lines.append(
                f"{idx}. [{ts}] [{item.get('level') or '-'}] "
                f"[{item.get('host') or '-'}] "
                f"{(item.get('message') or '')[:300]}"
            )
    else:
        lines.append("无日志样本")
    lines.append("\n请按系统消息约定的 JSON 结构输出日志分析报告。")
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(lines)},
    ]


def _str_list(value: Any, limit: int = 10) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value[:limit]:
        if isinstance(item, dict):
            item = item.get("step") or item.get("action") or item.get("text") or ""
        text = str(item or "").strip()
        if text:
            out.append(text)
    return out


def _normalize_report(raw: dict[str, Any]) -> dict[str, Any]:
    severity = str(raw.get("severity") or "关注").strip()
    if severity not in ("正常", "关注", "警告", "严重"):
        severity = "关注"

    findings: list[dict[str, str]] = []
    items = raw.get("key_findings") or raw.get("findings") or []
    if isinstance(items, list):
        for item in items[:8]:
            if isinstance(item, dict):
                title = str(item.get("title") or "").strip()
                detail = str(item.get("detail") or "").strip()
                if not title and not detail:
                    continue
                findings.append({
                    "title": title or "发现",
                    "detail": detail,
                    "severity": str(item.get("severity") or "中").strip(),
                    "evidence": str(item.get("evidence") or "").strip(),
                })
            elif item:
                findings.append({"title": "发现", "detail": str(item).strip(),
                                 "severity": "中", "evidence": ""})

    causes: list[dict[str, str]] = []
    for item in (raw.get("root_causes") or [])[:8]:
        if isinstance(item, dict):
            cause = str(item.get("cause") or item.get("root_cause") or "").strip()
            if not cause:
                continue
            causes.append({
                "cause": cause,
                "confidence": str(item.get("confidence") or "中").strip(),
                "reason": str(item.get("reason") or "").strip(),
            })
        elif item:
            causes.append({"cause": str(item).strip(), "confidence": "中", "reason": ""})

    return {
        "summary": str(raw.get("summary") or "").strip() or "模型未返回总体结论",
        "severity": severity,
        "key_findings": findings,
        "root_causes": causes,
        "recommendations": _str_list(raw.get("recommendations") or raw.get("remediation")),
        "prevention": _str_list(raw.get("prevention")),
    }


def _render_markdown(report: dict[str, Any], meta: dict[str, Any]) -> str:
    window = meta.get("window") or {}
    lines = [
        "# 日志 AI 分析报告",
        "",
        f"- 日志类型/流：{meta.get('stream') or '-'}",
        f"- 主机：{('、'.join(meta.get('hosts') or [])) or '全部主机'}",
        f"- 时间范围：{_fmt_ts(window.get('start', 0))} ~ {_fmt_ts(window.get('end', 0))}",
        f"- 命中日志：{meta.get('log_total', 0)} 条",
        f"- 结论级别：{report.get('severity') or '-'}",
        f"- 生成时间：{meta.get('generated_at') or ''}",
        f"- 模型：{meta.get('provider') or '-'} / {meta.get('model') or '-'}",
        "",
        "## 总体结论",
        "",
        str(report.get("summary") or ""),
        "",
        "## 关键发现",
        "",
    ]
    findings = report.get("key_findings") or []
    if findings:
        for i, item in enumerate(findings, 1):
            lines.append(f"### {i}. {item.get('title')}（{item.get('severity') or '-'}）")
            if item.get("detail"):
                lines.append(str(item["detail"]))
            if item.get("evidence"):
                lines.append(f"> 证据：{item['evidence']}")
            lines.append("")
    else:
        lines += ["暂无", ""]

    lines += ["## 可能根因", ""]
    causes = report.get("root_causes") or []
    if causes:
        for i, item in enumerate(causes, 1):
            reason = f"：{item['reason']}" if item.get("reason") else ""
            lines.append(
                f"{i}. {item.get('cause')}（置信度 {item.get('confidence') or '-'}）{reason}"
            )
    else:
        lines.append("暂无")
    lines.append("")

    for title, key in (("处置建议", "recommendations"), ("预防建议", "prevention")):
        lines += [f"## {title}", ""]
        values = report.get(key) or []
        if values:
            lines.extend(f"{i}. {v}" for i, v in enumerate(values, 1))
        else:
            lines.append("暂无")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


async def analyze_logs(db: AsyncSession, platform: str, stream: str,
                       hosts: list[str], start_ts: int, end_ts: int,
                       keyword: str = "", progress=None) -> dict[str, Any]:
    """拉取选定日志并调用大模型生成 AI 诊断报告。"""
    start = time.time()
    rows = await log_analysis_service._fetch(
        db, platform, stream, hosts, start_ts, end_ts, keyword)
    truncated = len(rows) >= log_analysis_service.MAX_ROWS
    rows = rows[:log_analysis_service.MAX_ROWS]
    if not rows:
        raise BizError(
            "所选时间范围和筛选条件下没有日志数据，无法生成 AI 报告",
            code="no_logs",
        )
    if progress:
        await progress("stats")
    stats = log_analysis_service.build_result(
        rows, stream, start_ts, end_ts, truncated)

    chain = await get_llm_chain(db)
    messages = _build_messages(stream, hosts, start_ts, end_ts, keyword,
                               stats, rows, truncated)
    if progress:
        await progress("model")
    resp = await chain.chat(messages, json_mode=True, max_tokens=4096)
    try:
        raw = parse_structured_json(resp.content)
    except LLMParserError as exc:
        if progress:
            await progress("repair")
        logger.warning("日志 AI 报告解析失败，发起修复重试: %s", exc)
        resp = await chain.chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": REPAIR_PROMPT.format(
                    error=str(exc)[:200], previous=(resp.content or "")[:6000])},
            ],
            json_mode=True,
            max_tokens=4096,
        )
        raw = parse_structured_json(resp.content)

    if progress:
        await progress("render")
    if not isinstance(raw, dict) or not any(raw.get(k) for k in (
        "summary", "key_findings", "findings", "root_causes", "recommendations", "prevention"
    )):
        raise BizError("模型返回为空")
    report = _normalize_report(raw)
    duration_ms = int((time.time() - start) * 1000)
    meta = {
        "stream": stream,
        "hosts": hosts,
        "keyword": keyword,
        "window": {"start": start_ts, "end": end_ts},
        "log_total": len(rows),
        "truncated": truncated,
        "provider": resp.provider,
        "model": resp.model,
        "degraded_from": resp.degraded_from,
        "duration_ms": duration_ms,
        "generated_at": utcnow().isoformat(timespec="seconds") + "+00:00",
    }
    markdown = _render_markdown(report, meta)
    return {"report": report, "meta": meta, "markdown": markdown,
            "stats": {"cards": stats.get("cards") or [],
                      "total": stats.get("total", len(rows))}}
