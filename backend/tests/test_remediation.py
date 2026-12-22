"""自动处置：风险分级与执行保护（原因、确认词、并发互斥、冷却期）。"""
from __future__ import annotations

import pytest

from app.core.exceptions import BizError
from app.models.constants import ALERT_RESOLVED
from app.services import alert_service, remediation_service
from app.services.remediation_service import (
    RISK_META,
    create_plan,
    execute_plan,
    get_runbook,
)


def _problem(event_id: str = "evt-r1", host: str = "db-01") -> dict:
    return {
        "event_id": event_id,
        "objectid": "trig-r1",
        "name": "Service down",
        "severity": "4",
        "clock": 1700000000,
        "hosts": [{"host": host, "host_id": "1001"}],
    }


async def _make_alert(db_session, host: str = "db-01") -> object:
    parsed = alert_service.problem_to_parsed(_problem(host=host), host_ip="")
    alert, _ = await alert_service.ingest_alert(db_session, parsed, {})
    return alert


# ---------- 风险分级元数据 ----------

def test_risk_meta_covers_three_levels():
    assert set(RISK_META) == {"low", "medium", "high"}
    assert RISK_META["low"]["cooldown_minutes"] == 0
    assert RISK_META["medium"]["cooldown_minutes"] == 5
    assert RISK_META["high"]["cooldown_minutes"] == 10
    assert RISK_META["medium"]["require_reason"] is True
    assert RISK_META["high"]["require_reason"] is True
    assert RISK_META["high"]["require_confirm_word"] is True
    assert RISK_META["low"]["require_confirm_word"] is False


def test_restart_service_is_high_risk():
    rb = get_runbook("restart_service")
    assert rb["risk"] == "high"
    assert get_runbook("ping_host")["risk"] == "low"
    assert get_runbook("clear_temp")["risk"] == "medium"
    # 白名单序列化带风险元数据
    items = remediation_service.list_runbooks()
    high = next(i for i in items if i["id"] == "restart_service")
    meta = remediation_service.risk_meta(high["risk"])
    assert meta["label"] == "高风险"
    assert meta["require_confirm_word"] is True


# ---------- 计划生成保护 ----------

@pytest.mark.asyncio
async def test_high_risk_plan_requires_reason(db_session):
    alert = await _make_alert(db_session)
    with pytest.raises(BizError) as exc:
        await create_plan(db_session, alert_id=alert.id, report_id=None,
                          runbook_id="restart_service")
    assert exc.value.code == "reason_required"

    action = await create_plan(db_session, alert_id=alert.id, report_id=None,
                               runbook_id="restart_service", reason="业务确认后重启恢复")
    assert action.risk == "high"
    assert action.params["reason"] == "业务确认后重启恢复"
    names = [c["name"] for c in action.precheck]
    assert "执行原因" in names and "冷却期" in names and "高危确认词" in names
    confirm = next(c for c in action.precheck if c["name"] == "高危确认词")
    assert "restart_service" in confirm["message"]


@pytest.mark.asyncio
async def test_duplicate_pending_plan_blocked(db_session):
    alert = await _make_alert(db_session)
    await create_plan(db_session, alert_id=alert.id, report_id=None,
                      runbook_id="ping_host")
    with pytest.raises(BizError) as exc:
        await create_plan(db_session, alert_id=alert.id, report_id=None,
                          runbook_id="ping_host")
    assert exc.value.code == "duplicate_plan"
    assert exc.value.http_status == 409


# ---------- 执行保护 ----------

class FakeZabbixClient:
    async def list_scripts(self, name=None):
        return [{"name": "Restart service", "script_id": "9", "scope": "2"},
                {"name": "Ping", "script_id": "1", "scope": "2"},
                {"name": "Clear temp files", "script_id": "7", "scope": "2"}]

    async def execute_script(self, script_id, host_id):
        return {"response": "success", "value": "done"}


@pytest.mark.asyncio
async def test_high_risk_execute_requires_confirm_word(db_session, monkeypatch):
    alert = await _make_alert(db_session)
    action = await create_plan(db_session, alert_id=alert.id, report_id=None,
                               runbook_id="restart_service", reason="确认业务影响")

    monkeypatch.setattr(remediation_service, "get_zabbix_client",
                        _fake_client_factory())

    # 未输入确认词 → 拒绝
    with pytest.raises(BizError) as exc:
        await execute_plan(db_session, action.id, "admin")
    assert exc.value.code == "confirm_required"
    # 确认词错误 → 拒绝
    with pytest.raises(BizError) as exc:
        await execute_plan(db_session, action.id, "admin", confirm_text="restart")
    assert exc.value.code == "confirm_required"

    done = await execute_plan(db_session, action.id, "admin",
                              confirm_text="restart_service")
    assert done.status == "success"
    assert done.result and done.result[0]["success"] is True


def _fake_client_factory():
    async def _factory(db):
        return FakeZabbixClient()
    return _factory


@pytest.mark.asyncio
async def test_medium_risk_cooldown_blocks_replan(db_session, monkeypatch):
    alert = await _make_alert(db_session)
    monkeypatch.setattr(remediation_service, "get_zabbix_client",
                        _fake_client_factory())
    first = await create_plan(db_session, alert_id=alert.id, report_id=None,
                              runbook_id="clear_temp", reason="磁盘空间清理")
    await execute_plan(db_session, first.id, "admin")
    assert first.status == "success"

    # 冷却期内（5 分钟）再次生成计划 → 拒绝
    with pytest.raises(BizError) as exc:
        await create_plan(db_session, alert_id=alert.id, report_id=None,
                          runbook_id="clear_temp", reason="再次清理")
    assert exc.value.code == "cooldown"
    assert exc.value.http_status == 429

    # 低风险无冷却：成功执行后可立即重新生成
    ping = await create_plan(db_session, alert_id=alert.id, report_id=None,
                             runbook_id="ping_host")
    await execute_plan(db_session, ping.id, "admin")
    again = await create_plan(db_session, alert_id=alert.id, report_id=None,
                              runbook_id="ping_host")
    assert again.id != ping.id


@pytest.mark.asyncio
async def test_execute_blocked_when_alert_recovered(db_session, monkeypatch):
    alert = await _make_alert(db_session)
    monkeypatch.setattr(remediation_service, "get_zabbix_client",
                        _fake_client_factory())
    action = await create_plan(db_session, alert_id=alert.id, report_id=None,
                               runbook_id="ping_host")
    alert.status = ALERT_RESOLVED
    await db_session.commit()
    with pytest.raises(BizError) as exc:
        await execute_plan(db_session, action.id, "admin")
    assert exc.value.code == "alert_resolved"
