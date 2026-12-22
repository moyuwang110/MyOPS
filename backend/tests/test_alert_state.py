"""告警处理状态机：状态推进、守卫校验与变更留痕。"""
from __future__ import annotations

import pytest

from app.core.exceptions import BizError
from app.models.constants import ALERT_RESOLVED
from app.services import alert_service, alert_state_service
from app.services.alert_state_service import (
    apply_system_event,
    apply_user_action,
    history,
)


def _problem(event_id: str = "evt-sm1", host: str = "app-01") -> dict:
    return {
        "event_id": event_id,
        "objectid": "trig-sm1",
        "name": "CPU 使用率过高",
        "severity": "4",
        "clock": 1700000000,
        "hosts": [{"host": host, "host_id": "1001"}],
    }


async def _make_alert(db_session, event_id: str = "evt-sm1") -> object:
    parsed = alert_service.problem_to_parsed(_problem(event_id), host_ip="")
    alert, _ = await alert_service.ingest_alert(db_session, parsed, {})
    return alert


def _states(logs: list[dict]) -> list[str]:
    return [log["to_state"] for log in reversed(logs)]


# ---------- 基础流转 ----------

@pytest.mark.asyncio
async def test_claim_release_and_history(db_session):
    alert = await _make_alert(db_session)
    assert alert.handling_state == "new"

    # 认领
    await apply_user_action(db_session, alert, "claim", "zhang")
    assert alert.handling_state == "claimed"
    assert alert.claimed_by == "zhang"

    # 分析完成自动推进
    await apply_system_event(db_session, alert, "analysis_success",
                             reason="报告 #1")
    assert alert.handling_state == "analyzed"

    # 放弃认领 → 回到已接入，认领人清空
    await apply_user_action(db_session, alert, "release", "zhang", "交接给他人")
    assert alert.handling_state == "new"
    assert alert.claimed_by == ""

    logs = await history(db_session, alert.id)
    assert _states(logs) == ["claimed", "analyzed", "new"]
    # from/to 记录变更前的真实状态（回归：曾误记为变更后状态）
    assert logs[2]["from_label"] == "已接入" and logs[2]["to_label"] == "已认领"
    assert logs[1]["from_label"] == "已认领" and logs[1]["to_label"] == "已分析"
    assert logs[0]["from_label"] == "已分析" and logs[0]["to_label"] == "已接入"
    # 每条留痕都有操作者与来源（历史倒序：最新在前）
    assert all(log["operator"] for log in logs)
    assert logs[0]["reason"] == "交接给他人"
    assert logs[0]["source"] == "user"


@pytest.mark.asyncio
async def test_full_lifecycle_to_reviewed(db_session):
    alert = await _make_alert(db_session)
    await apply_user_action(db_session, alert, "claim", "zhang")
    await apply_system_event(db_session, alert, "remediation",
                             reason="生成处置计划 #9")
    assert alert.handling_state == "handling"
    await apply_system_event(db_session, alert, "recovered", reason="Zabbix 恢复")
    assert alert.handling_state == "resolved"

    # 复盘需要足够长的记录
    with pytest.raises(BizError) as exc:
        await apply_user_action(db_session, alert, "review", "zhang", "太短")
    assert exc.value.code == "review_required"

    await apply_user_action(db_session, alert, "review", "zhang",
                            "根因：磁盘慢查询堆积；改进：加索引并扩容")
    assert alert.handling_state == "reviewed"
    assert alert.reviewed_by == "zhang"
    assert alert.review_note.startswith("根因：")

    logs = await history(db_session, alert.id)
    assert _states(logs) == ["claimed", "handling", "resolved", "reviewed"]


# ---------- 守卫校验 ----------

@pytest.mark.asyncio
async def test_transition_guards(db_session):
    alert = await _make_alert(db_session)
    # 已认领后不允许重复认领
    await apply_user_action(db_session, alert, "claim", "zhang")
    with pytest.raises(BizError) as exc:
        await apply_user_action(db_session, alert, "claim", "li")
    assert exc.value.code == "invalid_transition"
    assert exc.value.http_status == 409

    # 已接入状态不允许复盘
    other = await _make_alert(db_session, "evt-sm2")
    with pytest.raises(BizError):
        await apply_user_action(db_session, other, "review", "zhang", "复盘记录")

    # 已忽略（终态）后不允许认领
    await apply_user_action(db_session, other, "ignore", "li", "误报")
    assert other.handling_state == "ignored"
    with pytest.raises(BizError):
        await apply_user_action(db_session, other, "claim", "li")


# ---------- 系统事件幂等与重开 ----------

@pytest.mark.asyncio
async def test_system_events_idempotent_and_reopen(db_session):
    alert = await _make_alert(db_session)
    # analysis_success 重复触发不报错、不重复推进
    await apply_system_event(db_session, alert, "analysis_success")
    assert alert.handling_state == "analyzed"
    await apply_system_event(db_session, alert, "analysis_success")
    assert alert.handling_state == "analyzed"

    # 已恢复的告警重新触发 → 重置为已接入，认领与复盘字段清空
    await apply_system_event(db_session, alert, "recovered", reason="先恢复")
    assert alert.handling_state == "resolved"
    await apply_user_action(db_session, alert, "review", "zhang", "复盘：偶发抖动")
    assert alert.handling_state == "reviewed"
    await apply_system_event(db_session, alert, "reopened",
                             reason="Zabbix 重新触发")
    assert alert.handling_state == "new"
    assert alert.claimed_by == "" and alert.review_note == ""
    logs = await history(db_session, alert.id)
    assert logs[0]["to_state"] == "new" and logs[0]["source"] == "system"


# ---------- 与既有操作打通 ----------

@pytest.mark.asyncio
async def test_acknowledge_and_resolve_log_transitions(db_session):
    alert = await _make_alert(db_session)
    acked = await alert_service.acknowledge_alert(db_session, alert.event_id,
                                                  operator="zhang")
    assert acked.handling_state == "ignored"
    assert acked.acknowledged is True

    other = await _make_alert(db_session, "evt-sm3")
    resolved = await alert_service.resolve_alert(db_session, other.event_id,
                                                 operator="li")
    assert resolved.handling_state == "resolved"
    assert resolved.status == ALERT_RESOLVED
    logs = await history(db_session, other.id)
    assert logs[0]["action"] == "manual_resolve" and logs[0]["operator"] == "li"


# ---------- API 端点 ----------

@pytest.mark.asyncio
async def test_state_api_endpoints(auth_headers, client):
    from app.core.database import AsyncSessionLocal
    from app.services import alert_service as svc
    async with AsyncSessionLocal() as db:
        parsed = svc.problem_to_parsed(_problem("evt-api1"), host_ip="")
        alert, _ = await svc.ingest_alert(db, parsed, {})

    resp = await client.get(f"/api/v1/alerts/{alert.event_id}/state",
                            headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["state"] == "new"
    assert {"action": "claim", "label": "认领"} in data["allowed_actions"]

    # 认领
    resp = await client.post(f"/api/v1/alerts/{alert.event_id}/state",
                             headers=auth_headers,
                             json={"action": "claim", "reason": "值班接手"})
    assert resp.status_code == 200
    assert resp.json()["state"] == "claimed"
    assert resp.json()["claimed_by"] == "admin"

    # 非法跳转被拒绝
    resp = await client.post(f"/api/v1/alerts/{alert.event_id}/state",
                             headers=auth_headers,
                             json={"action": "review", "reason": "直接复盘"})
    assert resp.status_code == 409

    # 历史可见
    resp = await client.get(f"/api/v1/alerts/{alert.event_id}/state",
                            headers=auth_headers)
    hist = resp.json()["history"]
    assert len(hist) == 1
    assert hist[0]["reason"] == "值班接手"
    assert hist[0]["to_label"] == "已认领"
