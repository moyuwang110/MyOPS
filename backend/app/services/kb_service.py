"""统一知识库服务：多来源知识抽取、多维检索、相似事件匹配、审核与版本管理。

性能设计（检索 <200ms）：
- 检索维度字段独立成列并建索引，host/service 等值条件走索引；
- 关键词匹配用 SQL LIKE 在 SQL 层预过滤（LIMIT 200），评分排序在 Python 层完成，
  千级数据量下全流程为纯数据库查询，无外部调用。

匹配准确率设计（目标 85%+）：
- 多通道加权评分：症状关键词 / 错误特征 / 标题 / 主机 / 业务系统 五路信号叠加；
- 仅已审核（approved）知识参与自动匹配，人工复盘来源权重最高。
"""
from __future__ import annotations

from uuid import uuid4

import logging
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import String, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow
from app.models.alert import Alert
from app.models.constants import ANALYSIS_SUCCESS
from app.models.kb import (
    KB_SOURCE_AI_REPORT,
    KB_SOURCE_MANUAL,
    KB_SOURCE_PATTERN,
    KB_SOURCE_REVIEW,
    KB_SOURCE_RUNBOOK,
    KB_SOURCE_TYPES,
    KB_STATUS_APPROVED,
    KB_STATUS_ARCHIVED,
    KB_STATUS_DRAFT,
    KB_STATUSES,
    KbItem,
    KbVersion,
)
from app.models.report import Report

logger = logging.getLogger(__name__)

# 候选集上限：SQL 预过滤后进入评分的记录数
SEARCH_CANDIDATE_LIMIT = 200
# 告警模式识别阈值：同一（主机, 标题）出现次数达到该值才沉淀为模式知识
PATTERN_MIN_COUNT = 3

# 来源可靠性权重（人工复盘 > AI 报告 > 告警模式 > Runbook）
SOURCE_WEIGHTS = {
    KB_SOURCE_REVIEW: 6,
    KB_SOURCE_AI_REPORT: 4,
    KB_SOURCE_PATTERN: 2,
    KB_SOURCE_RUNBOOK: 2,
    KB_SOURCE_MANUAL: 4,
}

# 运维常用术语（用于从告警标题/详情中提取有效关键词）
_KB_TERM_DICT = [
    "磁盘", "内存", "带宽", "硬盘", "分区", "主从", "集群", "磁盘空间",
    "CPU", "cpu", "内存使用率", "swap", "OOM", "oom", "load", "io", "IO",
    "超时", "timeout", "unreachable", "refused", "拒绝", "连接", "丢包",
    "服务", "进程", "端口", "进程数", "宕机", "不可用", "不可达", "无数据",
    "agent", "Agent", "zabbix", "Zabbix", "nginx", "mysql", "MySQL",
    "redis", "Redis", "java", "JVM", "证书", "过期", "备份", "慢查询",
    "高可用", "重启", "down", "Down", "error", "Error", "failed", "Failed",
    "磁盘IO", "inode", "连接数", "队列", "堆积", "雪崩", "限流", "熔断",
]

# 提取关键词时忽略的通用词
_STOPWORDS = {
    "的", "了", "在", "是", "和", "与", "或", "及", "对", "为", "告警", "问题",
    "提示", "出现", "超过", "高于", "低于", "已经", "可以", "请", "需要",
    "the", "a", "an", "is", "are", "was", "of", "on", "in", "to", "for", "and",
}


def _content_text(content: dict[str, Any] | None) -> str:
    """把 JSON 内容拍平成可检索文本。"""
    if not content:
        return ""
    parts: list[str] = []

    def walk(v: Any) -> None:
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk(content)
    return " ".join(parts)


def extract_keywords(text: str, max_keywords: int = 8) -> list[str]:
    """从告警标题/详情中提取检索关键词（词典命中 + 短语切分）。"""
    text = (text or "").strip()
    if not text:
        return []
    found: list[str] = []
    for term in _KB_TERM_DICT:
        if term in text and term.lower() not in {f.lower() for f in found}:
            found.append(term)
        if len(found) >= max_keywords:
            return found
    # 补充：切出较长的字母数字串（如错误码、服务名）
    for token in re.findall(r"[A-Za-z0-9_.\-]{4,}", text):
        low = token.lower()
        if low in _STOPWORDS or low in {f.lower() for f in found}:
            continue
        found.append(token)
        if len(found) >= max_keywords:
            break
    return found


def _short_host(host: str) -> str:
    """去域名后缀的主机短名。"""
    return (host or "").strip().split(".")[0].lower()


def score_item(item: KbItem, keywords: list[str], host: str = "",
               service: str = "", error_signature: str = "") -> float:
    """给候选知识条目打相似度分。"""
    score = float(SOURCE_WEIGHTS.get(item.source_type, 1))
    symptom = (item.symptom or "").lower()
    title = (item.title or "").lower()
    sig = (item.error_signature or "").lower()
    content = _content_text(item.content).lower()

    hit_any = False
    for kw in keywords:
        k = kw.lower()
        if k in _STOPWORDS or len(k) < 2:
            continue
        if k in symptom:
            score += 4
            hit_any = True
        if k in sig:
            score += 3
            hit_any = True
        if k in title:
            score += 2
            hit_any = True
        if k in content:
            score += 1
            hit_any = True

    # 维度等值命中加权
    q_host = _short_host(host)
    i_host = _short_host(item.host or "")
    if q_host and i_host and (q_host == i_host or (item.host or "").lower() == host.lower()):
        score += 5
        hit_any = True
    if service and (item.service or "").lower() == service.lower():
        score += 3
        hit_any = True
    if error_signature and error_signature.lower() in sig:
        score += 6
        hit_any = True

    if not hit_any:
        return 0.0
    return score


def serialize_item(item: KbItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "source_type": item.source_type,
        "source_id": item.source_id,
        "source_title": item.source_title,
        "title": item.title,
        "symptom": item.symptom,
        "host": item.host,
        "service": item.service,
        "error_signature": item.error_signature,
        "content": item.content or {},
        "status": item.status,
        "version": item.version,
        "change_note": item.change_note,
        "created_by": item.created_by,
        "updated_by": item.updated_by,
        "approved_by": item.approved_by,
        "approved_at": item.approved_at.isoformat() + "+00:00" if item.approved_at else None,
        "match_count": item.match_count,
        "last_matched_at": item.last_matched_at.isoformat() + "+00:00" if item.last_matched_at else None,
        "created_at": item.created_at.isoformat() + "+00:00" if item.created_at else None,
        "updated_at": item.updated_at.isoformat() + "+00:00" if item.updated_at else None,
    }


def serialize_version(v: KbVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "kb_id": v.kb_id,
        "version": v.version,
        "title": v.title,
        "symptom": v.symptom,
        "host": v.host,
        "service": v.service,
        "error_signature": v.error_signature,
        "content": v.content or {},
        "change_note": v.change_note,
        "operator": v.operator,
        "created_at": v.created_at.isoformat() + "+00:00" if v.created_at else None,
    }


# ---------- 多维搜索 ----------


async def search(db: AsyncSession, *, keyword: str = "", host: str = "",
                 service: str = "", error_signature: str = "",
                 source_type: str = "", status: str = "",
                 page: int = 1, page_size: int = 20) -> dict[str, Any]:
    """多维条件搜索知识条目，按相关度排序。"""
    conds = []
    keywords = []
    if keyword.strip():
        keywords = [keyword.strip()] + extract_keywords(keyword.strip())
        for kw in set(keywords):
            k = kw.strip()
            if not k:
                continue
            like = f"%{k}%"
            conds.append(or_(
                KbItem.title.like(like),
                KbItem.symptom.like(like),
                KbItem.error_signature.like(like),
                KbItem.source_title.like(like),
                # 结构化内容（根因/处置步骤等）中的关键词也参与预过滤
                func.cast(KbItem.content, String).like(like),
            ))
    if host.strip():
        h = host.strip()
        conds.append(or_(KbItem.host == h, KbItem.host.like(f"%{_short_host(h)}%")))
    if service.strip():
        conds.append(KbItem.service.like(f"%{service.strip()}%"))
    if error_signature.strip():
        conds.append(KbItem.error_signature.like(f"%{error_signature.strip()}%"))
    if source_type:
        conds.append(KbItem.source_type == source_type)
    if status:
        conds.append(KbItem.status == status)

    stmt = select(KbItem).where(KbItem.status != "deleted")
    if conds:
        # 多关键词之间取并集（命中任一关键词即进入候选），评分阶段再区分强弱
        stmt = stmt.where(or_(*conds))

    rows = (await db.execute(
        stmt.order_by(KbItem.updated_at.desc()).limit(SEARCH_CANDIDATE_LIMIT)
    )).scalars().all()

    def _updated_ts(it: KbItem) -> float:
        ts = it.updated_at or it.created_at
        return ts.timestamp() if ts else 0.0

    # Python 层评分排序（候选已由 SQL 预过滤，量级有限）
    kw_list = list(dict.fromkeys(keywords))
    scored = []
    for it in rows:
        s = score_item(it, kw_list, host=host, service=service,
                       error_signature=error_signature)
        scored.append((s, it))
    scored.sort(key=lambda x: (-x[0], -_updated_ts(x[1])))

    total = len(scored)
    start = (page - 1) * page_size
    items = [serialize_item(it) for _, it in scored[start:start + page_size]]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


async def get_item(db: AsyncSession, kb_id: int) -> KbItem:
    item = await db.get(KbItem, kb_id)
    if item is None or item.status == "deleted":
        from app.core.exceptions import BizError
        raise BizError(f"知识条目 {kb_id} 不存在", code="not_found", http_status=404)
    return item


async def version_history(db: AsyncSession, kb_id: int) -> list[dict[str, Any]]:
    rows = (await db.execute(
        select(KbVersion).where(KbVersion.kb_id == kb_id)
        .order_by(KbVersion.version.desc())
    )).scalars().all()
    return [serialize_version(v) for v in rows]


async def create_item(db: AsyncSession, payload: dict[str, Any],
                      operator: str) -> KbItem:
    """手动创建知识条目（source_type=manual），初始版本写入版本表。"""
    title = (payload.get("title") or "").strip()
    if not title:
        from app.core.exceptions import BizError
        raise BizError("标题不能为空", code="invalid_param")
    item = KbItem(
        source_type=KB_SOURCE_MANUAL,
        source_id=f"manual-{uuid4().hex}",
        title=title,
        symptom=(payload.get("symptom") or "").strip(),
        host=(payload.get("host") or "").strip(),
        service=(payload.get("service") or "").strip(),
        error_signature=(payload.get("error_signature") or "").strip(),
        content=payload.get("content") or {},
        status=KB_STATUS_DRAFT,
        version=1,
        created_by=operator,
        updated_by=operator,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    db.add(KbVersion(
        kb_id=item.id, version=1, title=item.title, symptom=item.symptom,
        host=item.host, service=item.service, error_signature=item.error_signature,
        content=item.content, change_note="初始创建", operator=operator,
    ))
    await db.commit()
    return item


async def update_item(db: AsyncSession, kb_id: int, payload: dict[str, Any],
                      operator: str, change_note: str = "") -> KbItem:
    """人工编辑知识条目：版本 +1 并写版本快照。"""
    item = await get_item(db, kb_id)
    for field in ("title", "symptom", "host", "service", "error_signature"):
        if field in payload and payload[field] is not None:
            setattr(item, field, str(payload[field]).strip())
    if "content" in payload and payload["content"] is not None:
        item.content = payload["content"]
    item.version += 1
    item.change_note = (change_note or "").strip()[:250]
    item.updated_by = operator
    await db.commit()
    await db.refresh(item)
    db.add(KbVersion(
        kb_id=item.id, version=item.version, title=item.title, symptom=item.symptom,
        host=item.host, service=item.service, error_signature=item.error_signature,
        content=item.content, change_note=item.change_note, operator=operator,
    ))
    await db.commit()
    return item


async def review_item(db: AsyncSession, kb_id: int, action: str,
                      operator: str) -> KbItem:
    """审核操作：approve（通过）/ reject（退回草稿）/ archive（归档）。"""
    item = await get_item(db, kb_id)
    now = utcnow()
    if action == "approve":
        item.status = KB_STATUS_APPROVED
        item.approved_by = operator
        item.approved_at = now
    elif action == "reject":
        item.status = KB_STATUS_DRAFT
        item.approved_by = ""
        item.approved_at = None
    elif action == "archive":
        item.status = KB_STATUS_ARCHIVED
    else:
        from app.core.exceptions import BizError
        raise BizError(f"不支持的审核操作: {action}", code="invalid_param")
    item.updated_by = operator
    await db.commit()
    await db.refresh(item)
    return item


async def increment_match_stats(db: AsyncSession, kb_ids: list[int]) -> None:
    """记录匹配命中统计（被自动匹配时调用）。"""
    if not kb_ids:
        return
    rows = (await db.execute(
        select(KbItem).where(KbItem.id.in_(kb_ids))
    )).scalars().all()
    now = utcnow()
    for it in rows:
        it.match_count = (it.match_count or 0) + 1
        it.last_matched_at = now
    await db.commit()


# ---------- 来源抽取 ----------


def _root_causes_text(result: dict[str, Any]) -> str:
    parts = []
    for c in result.get("root_causes") or []:
        if isinstance(c, dict):
            parts.append(str(c.get("cause") or ""))
        else:
            parts.append(str(c))
    return "；".join(p for p in parts if p)


async def sync_ai_reports(db: AsyncSession, operator: str = "system") -> dict[str, int]:
    """从 AI 分析报告抽取知识（每条成功分析的报告沉淀一条）。"""
    rows = (await db.execute(
        select(Report, Alert).join(Alert, Report.alert_id == Alert.id)
    )).all()
    created = updated = 0
    for report, alert in rows:
        result = report.result or {}
        if not result:
            continue
        causes = _root_causes_text(result)
        remediation = [str(s) for s in (result.get("remediation") or [])]
        prevention = [str(s) for s in (result.get("prevention") or [])]
        content = {
            "root_cause": causes,
            "impact": str(result.get("impact") or ""),
            "resolution_steps": remediation,
            "prevention": prevention,
            "confidence": [
                {"cause": c.get("cause"), "confidence": c.get("confidence")}
                for c in (result.get("root_causes") or []) if isinstance(c, dict)
            ],
            "report_id": report.id,
        }
        item = await _upsert(
            db, KB_SOURCE_AI_REPORT, str(report.id),
            defaults=dict(
                source_title=alert.title or "",
                title=(alert.title or "")[:500],
                symptom=" ".join(extract_keywords(f"{alert.title} {alert.detail_text}")),
                host=alert.host or "",
                service=alert.host or "",
                error_signature=(alert.title or "")[:500],
                content=content,
            ),
            operator=operator,
        )
        if item is True:
            updated += 1
        elif item is False:
            created += 1
    await db.commit()
    return {"created": created, "updated": updated}


async def sync_reviews(db: AsyncSession, operator: str = "system") -> dict[str, int]:
    """从人工复盘记录抽取知识（review_note 即最终处理结果）。"""
    rows = (await db.execute(
        select(Alert).where(Alert.review_note != "", Alert.review_note.isnot(None))
    )).scalars().all()
    created = updated = 0
    for alert in rows:
        content = {
            "root_cause": "",
            "outcome": alert.review_note or "",
            "resolution_steps": [],
            "reviewed_by": alert.reviewed_by or "",
        }
        item = await _upsert(
            db, KB_SOURCE_REVIEW, alert.event_id,
            defaults=dict(
                source_title=alert.title or "",
                title=(alert.title or "")[:500],
                symptom=" ".join(extract_keywords(f"{alert.title} {alert.detail_text}")),
                host=alert.host or "",
                service=alert.host or "",
                error_signature=(alert.title or "")[:500],
                content=content,
            ),
            operator=operator,
        )
        if item is True:
            updated += 1
        elif item is False:
            created += 1
    await db.commit()
    return {"created": created, "updated": updated}


async def sync_runbooks(db: AsyncSession, operator: str = "system") -> dict[str, int]:
    """把内置 Runbook 收录为知识（处置预案）。"""
    from app.services.remediation_service import BUILTIN_RUNBOOKS, risk_meta
    created = updated = 0
    for rb in BUILTIN_RUNBOOKS:
        meta = risk_meta(rb["risk"])
        content = {
            "resolution_steps": [rb["description"]],
            "risk": rb["risk"],
            "risk_label": meta["label"],
            "zabbix_script": rb["zabbix_script"],
            "runbook_id": rb["id"],
        }
        item = await _upsert(
            db, KB_SOURCE_RUNBOOK, rb["id"],
            defaults=dict(
                source_title=rb["name"],
                title=rb["name"],
                symptom=" ".join(rb.get("keywords") or []),
                host="",
                service="",
                error_signature=" ".join(rb.get("keywords") or []),
                content=content,
            ),
            operator=operator,
        )
        if item is True:
            updated += 1
        elif item is False:
            created += 1
    await db.commit()
    return {"created": created, "updated": updated}


async def sync_patterns(db: AsyncSession, operator: str = "system") -> dict[str, int]:
    """聚合告警模式：同一（主机, 标题）反复出现的告警沉淀为模式知识。"""
    rows = (await db.execute(
        select(
            Alert.host, Alert.title,
            func.count(Alert.id).label("cnt"),
            func.max(Alert.occurred_at).label("last_at"),
        )
        .where(Alert.host != "", Alert.title != "")
        .group_by(Alert.host, Alert.title)
        .having(func.count(Alert.id) >= PATTERN_MIN_COUNT)
    )).all()
    created = updated = 0
    for host, title, cnt, last_at in rows:
        fingerprint = f"{host}|{title}"[:120]
        content = {
            "occurrence_count": int(cnt or 0),
            "last_occurred_at": last_at.isoformat() + "+00:00" if last_at else None,
            "pattern": f"主机 {host} 上的「{title}」累计出现 {cnt} 次，属反复发生的告警模式",
        }
        item = await _upsert(
            db, KB_SOURCE_PATTERN, fingerprint,
            defaults=dict(
                source_title=f"模式：{title}",
                title=f"【反复出现】{title}"[:500],
                symptom=" ".join(extract_keywords(title)),
                host=host or "",
                service=host or "",
                error_signature=(title or "")[:500],
                content=content,
            ),
            operator=operator,
        )
        if item is True:
            updated += 1
        elif item is False:
            created += 1
    await db.commit()
    return {"created": created, "updated": updated}


async def _upsert(db: AsyncSession, source_type: str, source_id: str, *,
                  defaults: dict[str, Any], operator: str = "system"):
    """按 (source_type, source_id) upsert。

    返回：False=新建，True=内容未变跳过，KbItem=内容变化已更新。
    """
    item = (await db.execute(
        select(KbItem).where(KbItem.source_type == source_type,
                             KbItem.source_id == source_id)
    )).scalar_one_or_none()
    if item is None:
        db.add(KbItem(
            source_type=source_type, source_id=source_id,
            created_by=operator, updated_by=operator,
            **defaults,
        ))
        return False
    if item.status == "deleted":
        return True
    # 内容有变化才更新，避免反复同步刷 updated_at
    changed = False
    for field, value in defaults.items():
        if field == "content":
            if (item.content or {}) != (value or {}):
                changed = True
        elif (getattr(item, field) or "") != (value or ""):
            changed = True
    if not changed:
        return True
    for field, value in defaults.items():
        setattr(item, field, value)
    item.updated_by = operator
    return item


async def sync_all(db: AsyncSession, sources: list[str] | None = None,
                   operator: str = "system") -> dict[str, Any]:
    """整合知识来源。sources 为空时同步全部四个自动来源。"""
    valid = [s for s in (sources or []) if s in KB_SOURCE_TYPES and s != KB_SOURCE_MANUAL]
    if not valid:
        valid = [KB_SOURCE_AI_REPORT, KB_SOURCE_REVIEW, KB_SOURCE_RUNBOOK, KB_SOURCE_PATTERN]
    results: dict[str, Any] = {}
    for src in valid:
        if src == KB_SOURCE_AI_REPORT:
            results[src] = await sync_ai_reports(db, operator)
        elif src == KB_SOURCE_REVIEW:
            results[src] = await sync_reviews(db, operator)
        elif src == KB_SOURCE_RUNBOOK:
            results[src] = await sync_runbooks(db, operator)
        elif src == KB_SOURCE_PATTERN:
            results[src] = await sync_patterns(db, operator)
    results["sources"] = valid
    return results


# ---------- 告警相似事件匹配 ----------


async def match_for_alert(db: AsyncSession, alert: Alert,
                          top_n: int = 5) -> list[dict[str, Any]]:
    """新告警触发分析时自动匹配相似历史事件及其最终处理结果。

    只检索已审核（approved）与待审核（draft，评分折半）条目；
    返回按相似度排序的 top_n 条，附匹配依据与处理结果摘要。
    """
    keywords = extract_keywords(f"{alert.title} {alert.detail_text}", max_keywords=10)
    if not keywords and not alert.host:
        return []

    conds = []
    for kw in set(keywords):
        like = f"%{kw}%"
        conds.append(or_(
            KbItem.title.like(like),
            KbItem.symptom.like(like),
            KbItem.error_signature.like(like),
        ))
    h = (alert.host or "").strip()
    if h:
        conds.append(or_(KbItem.host == h, KbItem.host.like(f"%{_short_host(h)}%")))
    if not conds:
        return []

    rows = (await db.execute(
        select(KbItem).where(
            KbItem.status.notin_([KB_STATUS_ARCHIVED, "deleted"]), or_(*conds)
        ).limit(SEARCH_CANDIDATE_LIMIT)
    )).scalars().all()

    scored: list[tuple[float, KbItem]] = []
    for it in rows:
        s = score_item(it, keywords, host=alert.host or "",
                       service=alert.host or "", error_signature=alert.title or "")
        if s <= 0:
            continue
        # 未审核知识降权（0.5），仍可展示但排后
        if it.status == KB_STATUS_DRAFT:
            s *= 0.5
        scored.append((s, it))
    scored.sort(key=lambda x: -x[0])

    matched: list[dict[str, Any]] = []
    max_score = scored[0][0] if scored else 1.0
    seen_titles: set[str] = set()
    for s, it in scored:
        # 同标题去重：同一经验不同主机/版本只保留相似度最高的一条
        title_key = (it.title or "").strip().lower()
        if title_key and title_key in seen_titles:
            continue
        seen_titles.add(title_key)
        matched.append({
            "kb_id": it.id,
            "title": it.title,
            "source_type": it.source_type,
            "source_id": it.source_id,
            "host": it.host,
            "service": it.service,
            "status": it.status,
            "similarity": round(min(s / max(max_score, 1.0), 1.0) * 100, 1),
            "score": round(s, 1),
            "root_cause": str((it.content or {}).get("root_cause") or ""),
            "outcome": str((it.content or {}).get("outcome") or ""),
            "resolution_steps": list((it.content or {}).get("resolution_steps") or [])[:5],
            "occurrence_count": (it.content or {}).get("occurrence_count"),
        })
        if len(matched) >= top_n:
            break
    await increment_match_stats(db, [m["kb_id"] for m in matched])
    return matched


def kb_context_for_prompt(matched: list[dict[str, Any]]) -> list[str]:
    """把匹配到的历史知识格式化为注入分析 Prompt 的文本段。"""
    if not matched:
        return []
    lines = ["【相似历史事件知识库匹配】以下是知识库中匹配到的相似历史事件与处理结果，分析时请参考："]
    for i, m in enumerate(matched[:5], 1):
        lines.append(f"{i}. [{m['source_type']}] {m['title']}（相似度 {m['similarity']}%）")
        if m.get("root_cause"):
            lines.append(f"   历史根因：{str(m['root_cause'])[:300]}")
        if m.get("outcome"):
            lines.append(f"   最终处理结果：{str(m['outcome'])[:300]}")
        steps = m.get("resolution_steps") or []
        if steps:
            lines.append("   历史处置步骤：" + " → ".join(str(x)[:80] for x in steps[:3]))
    return lines
