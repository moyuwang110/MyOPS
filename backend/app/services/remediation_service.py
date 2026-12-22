"""自动处置：Runbook 白名单、执行计划与 Zabbix 脚本执行。

安全设计：
- AI / 前端只能从内置 Runbook 白名单中选择，不能指定任意脚本或命令；
- 计划生成与执行分离，执行前必须由人工确认；
- 风险分级（低/中/高）驱动差异化执行保护：执行原因、确认词、并发互斥、冷却期；
- 执行记录完整落库（谁、何时、对哪台主机、哪个脚本、结果如何），可用于审计回放。
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizError, ConfigMissingError
from app.core.timeutil import to_iso, utcnow
from app.models.alert import Alert
from app.models.constants import ALERT_RESOLVED
from app.models.remediation import RemediationAction
from app.services.zabbix_service import get_zabbix_client

logger = logging.getLogger(__name__)

# 风险分级元数据：驱动前端展示与后端执行保护策略
RISK_META: dict[str, dict[str, Any]] = {
    "low": {
        "label": "低风险", "tag": "success", "cooldown_minutes": 0,
        "require_reason": False, "require_confirm_word": False,
        "desc": "只读/探测类操作，对业务无影响",
    },
    "medium": {
        "label": "中风险", "tag": "warning", "cooldown_minutes": 5,
        "require_reason": True, "require_confirm_word": False,
        "desc": "影响单机组件，需填写执行原因，冷却 5 分钟",
    },
    "high": {
        "label": "高风险", "tag": "danger", "cooldown_minutes": 10,
        "require_reason": True, "require_confirm_word": True,
        "desc": "影响业务服务，需填写执行原因、输入确认词，冷却 10 分钟",
    },
}


def risk_meta(risk: str) -> dict[str, Any]:
    return RISK_META.get(risk, RISK_META["low"])


# Runbook 白名单：每一项对应 Zabbix 中一个预置脚本（脚本名需在 Zabbix 中存在并允许手动执行）
BUILTIN_RUNBOOKS: list[dict[str, Any]] = [
    {
        "id": "ping_host",
        "name": "Ping 主机连通性",
        "description": "调用 Zabbix 内置 Ping 脚本探测目标主机，用于快速判断网络可达性（只读操作）。",
        "risk": "low",
        "zabbix_script": "Ping",
        "keywords": ["ping", "不可达", "网络", "timeout", "超时", "unreachable"],
    },
    {
        "id": "restart_agent",
        "name": "重启 Zabbix Agent",
        "description": "在目标主机重启 Zabbix Agent（仅监控组件，不影响业务），适用于 Agent 不可用 / 无监控数据。",
        "risk": "low",
        "zabbix_script": "Restart Zabbix agent",
        "keywords": ["agent", "不可用", "not available", "无数据", "采集"],
    },
    {
        "id": "clear_temp",
        "name": "清理临时文件",
        "description": "清理目标主机临时目录，适用于磁盘使用率过高（需在 Zabbix 中预置脚本）。",
        "risk": "medium",
        "zabbix_script": "Clear temp files",
        "keywords": ["磁盘", "disk", "空间", "space", "inode", "临时"],
    },
    {
        "id": "restart_service",
        "name": "重启业务服务",
        "description": "重启目标主机上的业务服务，直接影响业务进程，需谨慎评估（服务名固定写在 Zabbix 脚本中）。",
        "risk": "high",
        "zabbix_script": "Restart service",
        "keywords": ["服务", "service", "进程", "process", "down", "停止"],
    },
]

_RUNBOOK_MAP = {r["id"]: r for r in BUILTIN_RUNBOOKS}


def get_runbook(runbook_id: str) -> dict[str, Any] | None:
    return _RUNBOOK_MAP.get(runbook_id)


def list_runbooks() -> list[dict[str, Any]]:
    return [dict(r) for r in BUILTIN_RUNBOOKS]


def suggest_runbooks(alert: Alert | None, result: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """按告警标题 + AI 处置建议关键词给 Runbook 打分，命中越多越靠前。"""
    text = " ".join([
        alert.title if alert else "",
        alert.detail_text if alert else "",
        " ".join(str(s) for s in ((result or {}).get("remediation") or [])),
    ]).lower()

    scored: list[dict[str, Any]] = []
    for rb in BUILTIN_RUNBOOKS:
        hits = [kw for kw in rb["keywords"] if kw.lower() in text]
        meta = risk_meta(rb["risk"])
        scored.append({
            "id": rb["id"],
            "name": rb["name"],
            "description": rb["description"],
            "risk": rb["risk"],
            "risk_label": meta["label"],
            "cooldown_minutes": meta["cooldown_minutes"],
            "require_reason": meta["require_reason"],
            "require_confirm_word": meta["require_confirm_word"],
            "zabbix_script": rb["zabbix_script"],
            "match_keywords": hits,
            "recommended": bool(hits),
            "score": len(hits),
        })
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored


def serialize_action(action: RemediationAction) -> dict[str, Any]:
    meta = risk_meta(action.risk)
    return {
        "id": action.id,
        "alert_id": action.alert_id,
        "report_id": action.report_id,
        "runbook_id": action.runbook_id,
        "runbook_name": action.runbook_name,
        "risk": action.risk,
        "risk_label": meta["label"],
        "require_confirm_word": meta["require_confirm_word"],
        "cooldown_minutes": meta["cooldown_minutes"],
        "zabbix_script": action.zabbix_script,
        "targets": action.targets or [],
        "params": action.params or {},
        "precheck": action.precheck or [],
        "status": action.status,
        "result": action.result or [],
        "error": action.error or "",
        "triggered_by": action.triggered_by,
        "executed_by": action.executed_by,
        "executed_at": to_iso(action.executed_at),
        "finished_at": to_iso(action.finished_at),
        "created_at": to_iso(action.created_at),
        "updated_at": to_iso(action.updated_at),
    }


def _action_hosts(action: RemediationAction) -> set[str]:
    return {str((t or {}).get("host") or "") for t in (action.targets or [])} - {""}


async def _check_duplicate_plan(db: AsyncSession, runbook_id: str, host: str) -> int | None:
    """同主机 + 同 Runbook 已有待执行/执行中计划时返回其 id（并发互斥）。"""
    stmt = select(RemediationAction).where(
        RemediationAction.runbook_id == runbook_id,
        RemediationAction.status.in_(["pending", "executing"]),
    ).order_by(RemediationAction.id.desc()).limit(50)
    for other in (await db.execute(stmt)).scalars():
        if host in _action_hosts(other):
            return other.id
    return None


async def _check_cooldown(db: AsyncSession, runbook_id: str, host: str,
                          cooldown_minutes: int) -> int | None:
    """同主机 + 同 Runbook 在冷却期内执行过（成功或失败）时返回其 id。"""
    if cooldown_minutes <= 0:
        return None
    stmt = select(RemediationAction).where(
        RemediationAction.runbook_id == runbook_id,
        RemediationAction.status.in_(["success", "failed"]),
    ).order_by(RemediationAction.id.desc()).limit(50)
    deadline = utcnow() - timedelta(minutes=cooldown_minutes)
    for other in (await db.execute(stmt)).scalars():
        if other.finished_at and other.finished_at >= deadline and host in _action_hosts(other):
            return other.id
    return None


def _build_precheck(alert: Alert, runbook: dict[str, Any], reason: str = "",
                    duplicate_plan_id: int | None = None,
                    cooldown_plan_id: int | None = None) -> list[dict[str, Any]]:
    meta = risk_meta(runbook["risk"])
    checks: list[dict[str, Any]] = []
    checks.append({
        "name": "告警未恢复",
        "ok": alert.status != ALERT_RESOLVED,
        "message": "" if alert.status != ALERT_RESOLVED else "告警已恢复，无需执行",
    })
    checks.append({
        "name": "目标主机",
        "ok": bool(alert.host),
        "message": alert.host or "告警未关联主机",
    })
    checks.append({
        "name": "风险等级",
        "ok": True,
        "message": f"{meta['label']}：{meta['desc']}",
    })
    checks.append({
        "name": "执行原因",
        "ok": bool(reason) or not meta["require_reason"],
        "message": reason or ("无需填写" if not meta["require_reason"] else "未填写"),
    })
    checks.append({
        "name": "并发互斥",
        "ok": duplicate_plan_id is None,
        "message": "无进行中的同类计划" if duplicate_plan_id is None
        else f"已存在计划 #{duplicate_plan_id}",
    })
    checks.append({
        "name": "冷却期",
        "ok": cooldown_plan_id is None,
        "message": "通过" if cooldown_plan_id is None
        else f"计划 #{cooldown_plan_id} 于冷却期内（{meta['cooldown_minutes']} 分钟）",
    })
    if meta["require_confirm_word"]:
        checks.append({
            "name": "高危确认词",
            "ok": True,
            "message": f"执行时需输入确认词「{runbook['id']}」",
        })
    return checks


async def create_plan(
    db: AsyncSession,
    *,
    alert_id: int,
    report_id: int | None,
    runbook_id: str,
    triggered_by: str = "manual",
    reason: str = "",
) -> RemediationAction:
    """生成执行计划（不执行）：校验白名单、告警状态、目标主机与风险保护策略。"""
    alert = await db.get(Alert, alert_id)
    if alert is None:
        raise BizError("告警不存在", code="not_found", http_status=404)
    if alert.status == ALERT_RESOLVED:
        raise BizError("告警已恢复，无需执行处置", code="alert_resolved", http_status=400)

    runbook = get_runbook(runbook_id)
    if runbook is None:
        raise BizError("不支持的 Runbook，请从白名单中选择", code="invalid_runbook", http_status=400)

    if not alert.host:
        raise BizError("告警未关联主机，无法生成执行计划", code="no_target", http_status=400)

    meta = risk_meta(runbook["risk"])
    reason = (reason or "").strip()
    if meta["require_reason"] and not reason:
        raise BizError(f"「{runbook['name']}」为{meta['label']}，生成计划前请填写执行原因",
                       code="reason_required", http_status=400)

    # 并发互斥：同主机 + 同 Runbook 已有待执行/执行中计划时拒绝重复生成
    duplicate_id = await _check_duplicate_plan(db, runbook["id"], alert.host)
    if duplicate_id is not None:
        raise BizError(
            f"主机「{alert.host}」已有同类计划 #{duplicate_id}（待执行/执行中），"
            "请先完成或取消后再生成新计划",
            code="duplicate_plan", http_status=409,
        )
    # 冷却期：同主机 + 同 Runbook 刚执行过时拒绝（防止反复重启）
    cooldown_id = await _check_cooldown(db, runbook["id"], alert.host,
                                       meta["cooldown_minutes"])
    if cooldown_id is not None:
        raise BizError(
            f"主机「{alert.host}」最近一次执行「{runbook['name']}」距今不足 "
            f"{meta['cooldown_minutes']} 分钟（冷却期），请稍后再试",
            code="cooldown", http_status=429,
        )

    action = RemediationAction(
        alert_id=alert.id,
        report_id=report_id,
        runbook_id=runbook["id"],
        runbook_name=runbook["name"],
        risk=runbook["risk"],
        zabbix_script=runbook["zabbix_script"],
        targets=[{
            "host": alert.host,
            "host_id": alert.host_id or "",
            "ip": alert.host_ip or "",
        }],
        params={"reason": reason} if reason else {},
        precheck=_build_precheck(alert, runbook, reason, duplicate_id, cooldown_id),
        status="pending",
        triggered_by=triggered_by,
    )
    db.add(action)
    await db.commit()
    await db.refresh(action)

    # 处理状态机自动推进：已接入/已认领/已分析 → 处置中
    try:
        from app.services import alert_state_service
        await alert_state_service.apply_system_event(
            db, alert, "remediation",
            reason=f"生成处置计划 #{action.id}（{runbook['name']}，"
                   f"{meta['label']}，原因：{reason or '未填写'}）",
            operator=triggered_by)
    except Exception:  # noqa: BLE001  状态推进不影响处置主流程
        logger.exception("处理状态推进失败 alert_id=%s", alert.id)
    return action


async def list_plans(
    db: AsyncSession,
    *,
    alert_id: int | None = None,
    report_id: int | None = None,
    limit: int = 20,
) -> list[RemediationAction]:
    stmt = select(RemediationAction)
    if alert_id is not None:
        stmt = stmt.where(RemediationAction.alert_id == alert_id)
    if report_id is not None:
        stmt = stmt.where(RemediationAction.report_id == report_id)
    stmt = stmt.order_by(RemediationAction.id.desc()).limit(limit)
    return list((await db.execute(stmt)).scalars().all())


async def cancel_plan(db: AsyncSession, action_id: int) -> RemediationAction:
    action = await db.get(RemediationAction, action_id)
    if action is None:
        raise BizError("执行计划不存在", code="not_found", http_status=404)
    if action.status != "pending":
        raise BizError("仅待执行状态的计划可以取消", code="invalid_status", http_status=400)
    action.status = "cancelled"
    await db.commit()
    await db.refresh(action)
    return action


async def _resolve_host_id(client: Any, target: dict[str, Any]) -> str:
    host_id = str(target.get("host_id") or "")
    if host_id:
        return host_id
    host = str(target.get("host") or "")
    hits = await client.search_hosts(keyword=host, limit=5)
    for h in hits:
        if h.get("host") == host or h.get("name") == host:
            return str(h["host_id"])
    if hits:
        return str(hits[0]["host_id"])
    raise BizError(f"无法在 Zabbix 中定位主机「{host}」", code="host_not_found", http_status=400)


async def execute_plan(db: AsyncSession, action_id: int, username: str,
                       confirm_text: str = "") -> RemediationAction:
    """执行计划：解析白名单脚本 → 逐台主机调用 Zabbix script.execute → 记录结果。"""
    action = await db.get(RemediationAction, action_id)
    if action is None:
        raise BizError("执行计划不存在", code="not_found", http_status=404)
    if action.status != "pending":
        raise BizError("该计划已执行或已取消，不能重复执行", code="invalid_status", http_status=400)

    meta = risk_meta(action.risk)
    # 高危确认词：执行时必须输入 Runbook 标识，防止误点
    if meta["require_confirm_word"] and confirm_text.strip() != action.runbook_id:
        raise BizError(f"「{action.runbook_name}」为{meta['label']}，"
                       f"请输入确认词「{action.runbook_id}」后再执行",
                       code="confirm_required", http_status=400)

    alert = await db.get(Alert, action.alert_id)
    if alert is not None and alert.status == ALERT_RESOLVED:
        raise BizError("告警已恢复，取消执行", code="alert_resolved", http_status=400)

    # 并发互斥 / 冷却期在执行时二次校验（计划可能已放置多时）
    for host in _action_hosts(action):
        duplicate_id = await _check_duplicate_plan(db, action.runbook_id, host)
        if duplicate_id is not None and duplicate_id != action.id:
            raise BizError(f"主机「{host}」已有同类计划 #{duplicate_id} 执行中，请稍后再试",
                           code="duplicate_plan", http_status=409)
        cooldown_id = await _check_cooldown(db, action.runbook_id, host,
                                           meta["cooldown_minutes"])
        if cooldown_id is not None:
            raise BizError(
                f"主机「{host}」最近一次执行同类 Runbook 距今不足 "
                f"{meta['cooldown_minutes']} 分钟（冷却期），请稍后再试",
                code="cooldown", http_status=429,
            )

    try:
        client = await get_zabbix_client(db)
    except ConfigMissingError as exc:
        raise BizError(f"Zabbix 未配置或未启用：{exc.message}", code="zabbix_unavailable",
                       http_status=400) from exc

    # 1) 按白名单脚本名解析 scriptid（拒绝任意脚本）
    try:
        scripts = await client.list_scripts(name=action.zabbix_script)
    except Exception as exc:  # noqa: BLE001  Zabbix 调用失败统一转为可读错误
        raise BizError(f"查询 Zabbix 脚本失败：{exc}", code="zabbix_error",
                       http_status=502) from exc

    matched = next((s for s in scripts if s.get("name") == action.zabbix_script), None)
    if matched is None:
        # 再查一次全量脚本，便于在报错里提示当前可用脚本
        try:
            all_scripts = await client.list_scripts()
        except Exception:  # noqa: BLE001
            all_scripts = []
        available = "、".join(str(s.get("name")) for s in all_scripts[:8]) or "无"
        raise BizError(
            f"Zabbix 中未找到脚本「{action.zabbix_script}」，请先在 Zabbix → 告警 → 脚本 中创建并授权。"
            f"当前可用脚本：{available}",
            code="script_not_found", http_status=400,
        )
    script_id = str(matched["script_id"])

    # 2) 解析目标主机
    try:
        host_ids = [await _resolve_host_id(client, t) for t in (action.targets or [])]
    except BizError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BizError(f"解析目标主机失败：{exc}", code="zabbix_error", http_status=502) from exc

    # 3) 逐台执行
    action.status = "executing"
    action.executed_by = username
    action.executed_at = utcnow()
    await db.commit()

    results: list[dict[str, Any]] = []
    errors: list[str] = []
    for host_id in host_ids:
        try:
            resp = await client.execute_script(script_id, host_id)
            success = str(resp.get("response", "")).lower() == "success"
            results.append({
                "host_id": host_id,
                "success": success,
                "value": str(resp.get("value", ""))[:2000],
            })
            if not success:
                errors.append(str(resp.get("value") or "执行返回非 success"))
        except Exception as exc:  # noqa: BLE001
            results.append({"host_id": host_id, "success": False, "error": str(exc)})
            errors.append(str(exc))

    action.result = results
    action.status = "success" if results and not errors else "failed"
    action.error = "；".join(errors)[:2000]
    action.finished_at = utcnow()
    await db.commit()
    await db.refresh(action)

    logger.info("自动处置执行完成：plan=%s runbook=%s host=%s status=%s operator=%s",
                action.id, action.runbook_id, host_ids, action.status, username)
    return action


async def list_zabbix_scripts(db: AsyncSession, keyword: str = "") -> list[dict[str, Any]]:
    """列出 Zabbix 中可手动执行的脚本，便于管理员核对 Runbook 映射。"""
    try:
        client = await get_zabbix_client(db)
    except ConfigMissingError as exc:
        raise BizError(f"Zabbix 未配置或未启用：{exc.message}", code="zabbix_unavailable",
                       http_status=400) from exc
    scripts = await client.list_scripts(name=keyword or None)
    # 只展示允许手动执行的脚本（scope 2=主机操作，4=事件操作）
    return [s for s in scripts if str(s.get("scope")) in ("2", "4", "1")]
