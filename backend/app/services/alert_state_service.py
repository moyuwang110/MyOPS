"""告警处理状态机：接入 → 认领 → 分析 → 处置 → 恢复 → 复盘。

设计要点：
- 处理状态（handling_state）独立于 Zabbix 同步状态（status），描述「人」的处理进度；
- 每次状态变更（用户操作或系统自动推进）写一条 AlertStateLog，记录操作者、时间与原因；
- 状态只允许按既有路径推进或显式回退（放弃认领 / 告警重开），不允许任意跳转；
- 终态：reviewed（已复盘，闭环完成）与 ignored（已忽略）。
"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError
from app.core.timeutil import to_iso, utcnow
from app.models.alert import Alert
from app.models.alert_state import AlertStateLog

logger = logging.getLogger(__name__)

# 状态元数据：标签 + 在进度条中的顺序（ignored 为分支终态，不进主进度）
STATE_META: dict[str, dict[str, str]] = {
    "new": {"label": "已接入"},
    "claimed": {"label": "已认领"},
    "analyzed": {"label": "已分析"},
    "handling": {"label": "处置中"},
    "resolved": {"label": "已恢复"},
    "reviewed": {"label": "已复盘"},
    "ignored": {"label": "已忽略"},
}
# 主线进度顺序（前端进度条用）
STATE_ORDER = ["new", "claimed", "analyzed", "handling", "resolved", "reviewed"]

# 用户动作：允许的起始状态 → 目标状态
USER_ACTIONS: dict[str, dict[str, object]] = {
    "claim": {"label": "认领", "from": ["new", "analyzed"], "to": "claimed"},
    "release": {"label": "放弃认领", "from": ["claimed", "analyzed", "handling"],
                "to": "new"},
    "ignore": {"label": "确认忽略", "from": ["new", "claimed", "analyzed"],
               "to": "ignored"},
    "review": {"label": "复盘", "from": ["resolved"], "to": "reviewed"},
}

# 系统事件：允许的起始状态 → 目标状态（只前进，不降级）
SYSTEM_EVENTS: dict[str, dict[str, object]] = {
    "analysis_success": {"label": "AI 分析完成", "from": ["new", "claimed"],
                         "to": "analyzed"},
    "remediation": {"label": "生成处置计划", "from": ["new", "claimed", "analyzed"],
                    "to": "handling"},
    "recovered": {"label": "告警恢复", "from": ["new", "claimed", "analyzed",
                                               "handling"],
                  "to": "resolved"},
    "manual_resolve": {"label": "手动关闭", "from": ["new", "claimed", "analyzed",
                                                     "handling"],
                       "to": "resolved"},
    "reopened": {"label": "告警重新触发", "from": ["resolved", "reviewed"],
                 "to": "new"},
}

# 复盘必填最小长度（原因即复盘记录）
REVIEW_MIN_LEN = 5


def state_label(state: str) -> str:
    return (STATE_META.get(state) or {}).get("label", state or "-")


def allowed_user_actions(state: str) -> list[dict[str, str]]:
    return [{"action": a, "label": spec["label"]}
            for a, spec in USER_ACTIONS.items() if state in spec["from"]]


async def history(db: AsyncSession, alert_id: int,
                  limit: int = 100) -> list[dict[str, object]]:
    stmt = (select(AlertStateLog).where(AlertStateLog.alert_id == alert_id)
            .order_by(AlertStateLog.id.desc()).limit(limit))
    rows = (await db.execute(stmt)).scalars().all()
    return [{
        "id": r.id,
        "from_state": r.from_state,
        "to_state": r.to_state,
        "from_label": state_label(r.from_state),
        "to_label": state_label(r.to_state),
        "action": r.action,
        "operator": r.operator,
        "source": r.source,
        "reason": r.reason or "",
        "created_at": to_iso(r.created_at),
    } for r in rows]


async def serialize_state(db: AsyncSession, alert: Alert) -> dict[str, object]:
    state = alert.handling_state or "new"
    return {
        "state": state,
        "state_label": state_label(state),
        "claimed_by": alert.claimed_by or "",
        "review_note": alert.review_note or "",
        "reviewed_by": alert.reviewed_by or "",
        "reviewed_at": to_iso(alert.reviewed_at),
        "order": STATE_ORDER,
        "allowed_actions": allowed_user_actions(state),
        "history": await history(db, alert.id),
    }


async def _log(db: AsyncSession, alert: Alert, action: str, from_state: str,
               to_state: str, operator: str, source: str, reason: str) -> None:
    db.add(AlertStateLog(
        alert_id=alert.id,
        from_state=from_state,
        to_state=to_state,
        action=action,
        operator=operator or "system",
        source=source,
        reason=(reason or "").strip(),
    ))


def _guard(alert: Alert, spec: dict[str, object], action: str,
           code: str) -> None:
    state = alert.handling_state or "new"
    if state not in spec["from"]:
        allowed = "、".join(state_label(s) for s in spec["from"])
        raise BizError(
            f"当前状态「{state_label(state)}」不允许执行「{spec['label']}」"
            f"（需处于：{allowed}）",
            code=code, http_status=409,
        )


async def apply_user_action(db: AsyncSession, alert: Alert, action: str,
                            operator: str, reason: str = "") -> Alert:
    """用户主动操作：认领 / 放弃认领 / 忽略 / 复盘。"""
    spec = USER_ACTIONS.get(action)
    if spec is None:
        raise BizError(f"不支持的处理操作「{action}」", code="invalid_action",
                       http_status=400)
    _guard(alert, spec, action, "invalid_transition")

    reason = (reason or "").strip()
    to_state = str(spec["to"])
    if action == "claim":
        alert.claimed_by = operator
    elif action == "release":
        alert.claimed_by = ""
    elif action == "ignore" and not reason:
        reason = "确认忽略"
    elif action == "review":
        if len(reason) < REVIEW_MIN_LEN:
            raise BizError(f"复盘记录至少 {REVIEW_MIN_LEN} 个字（原因与结论）",
                           code="review_required", http_status=400)
        alert.review_note = reason
        alert.reviewed_by = operator
        alert.reviewed_at = utcnow()

    from_state = alert.handling_state or "new"
    alert.handling_state = to_state
    await _log(db, alert, action, from_state, to_state, operator, "user",
               reason or f"{from_state} → {to_state}")
    await db.commit()
    await db.refresh(alert)
    return alert


async def apply_system_event(db: AsyncSession, alert: Alert, event: str,
                             reason: str = "",
                             operator: str = "system") -> Alert:
    """系统自动推进：分析成功 / 生成处置计划 / 恢复 / 重开。

    状态不符时不报错（幂等），直接跳过——同步与后台任务不应因状态机失败而中断。
    """
    spec = SYSTEM_EVENTS.get(event)
    if spec is None:
        return alert
    state = alert.handling_state or "new"
    if state not in spec["from"] or state == str(spec["to"]):
        return alert

    to_state = str(spec["to"])
    from_state = state
    alert.handling_state = to_state
    if event == "reopened":
        alert.claimed_by = ""
        alert.review_note = ""
        alert.reviewed_by = ""
        alert.reviewed_at = None
    await _log(db, alert, event, from_state, to_state, operator, "system", reason)
    await db.commit()
    await db.refresh(alert)
    logger.info("告警 %s 处理状态自动推进：%s → %s（%s）",
                alert.id, from_state, to_state, event)
    return alert
