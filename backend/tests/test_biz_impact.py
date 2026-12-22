"""业务影响分析：主机 → 承载应用 → 上游依赖 的链路计算与缺失项提示。"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.asset import CIInstance, CIRelation, CIType
from app.services import alert_service, asset_service, biz_impact_service


async def _ensure_types(db_session) -> dict[str, int]:
    from app.services.asset_service import ensure_builtin_types
    await ensure_builtin_types(db_session)
    rows = (await db_session.execute(select(CIType))).scalars().all()
    return {t.code: t.id for t in rows}


async def _make_ci(db_session, type_id: int, name: str, **kwargs) -> CIInstance:
    ci = CIInstance(
        type_id=type_id, name=name, identity_key=kwargs.pop("identity_key", name),
        attributes=kwargs.pop("attributes", {}),
        business_system=kwargs.pop("business_system", ""),
        owner=kwargs.pop("owner", ""),
        environment=kwargs.pop("environment", ""),
        status=kwargs.pop("status", "in_use"),
        source="manual",
    )
    db_session.add(ci)
    await db_session.commit()
    await db_session.refresh(ci)
    return ci


@pytest.mark.asyncio
async def test_impact_chain_full(db_session):
    """主机故障 → 承载的应用/数据库 → 依赖它们的上游应用，全链路可算。"""
    tids = await _ensure_types(db_session)
    host = await _make_ci(db_session, tids["server"], "web-01",
                          identity_key="web-01",
                          attributes={"primary_ip": "10.0.0.5"},
                          business_system="电商平台", owner="李雷")
    app = await _make_ci(db_session, tids["app"], "order-service",
                         identity_key="order-service",
                         business_system="订单中心", owner="韩梅梅")
    db_ci = await _make_ci(db_session, tids["database"], "mysql-order",
                           identity_key="mysql-order",
                           business_system="订单中心", owner="韩梅梅")
    upstream = await _make_ci(db_session, tids["app"], "payment-api",
                              identity_key="payment-api",
                              business_system="支付中心", owner="王五")

    db_session.add_all([
        CIRelation(src_id=app.id, dst_id=host.id, relation_type="runs_on",
                   confidence=0.6, source="inferred"),
        CIRelation(src_id=db_ci.id, dst_id=host.id, relation_type="runs_on",
                   confidence=0.8, source="inferred"),
        CIRelation(src_id=upstream.id, dst_id=app.id, relation_type="depends_on",
                   confidence=1.0, source="manual"),
    ])
    await db_session.commit()

    result = await biz_impact_service.compute_impact(
        db_session, host="web-01", host_ip="10.0.0.5")
    assert result["matched"] is True
    assert result["host_ci"]["name"] == "web-01"
    assert result["computed_ms"] < 10000, "影响计算应在 10 秒内完成"

    # 链路 3 层：主机 → order-service/mysql-order → payment-api
    depths = [layer["depth"] for layer in result["chain"]]
    assert depths == [0, 1, 2]
    layer1_names = {n["name"] for n in result["chain"][1]["nodes"]}
    assert layer1_names == {"order-service", "mysql-order"}
    layer2_names = {n["name"] for n in result["chain"][2]["nodes"]}
    assert layer2_names == {"payment-api"}

    # 业务与责任人聚合
    assert set(result["affected_business_systems"]) == {"电商平台", "订单中心", "支付中心"}
    assert set(result["owners"]) == {"李雷", "韩梅梅", "王五"}
    # 资产齐全时无缺失提示（主机本身不要求业务系统）
    assert result["missing_links"] == []


@pytest.mark.asyncio
async def test_impact_missing_links_and_maintenance(db_session):
    tids = await _ensure_types(db_session)
    host = await _make_ci(db_session, tids["server"], "bare-01",
                          identity_key="bare-01", owner="赵六",
                          status="in_use")
    maint = await _make_ci(db_session, tids["app"], "batch-job",
                           identity_key="batch-job",
                           status="maintenance",
                           attributes={"maintenance_window": "每周日 02:00-04:00"})
    db_session.add(CIRelation(src_id=maint.id, dst_id=host.id,
                              relation_type="runs_on", source="manual"))
    await db_session.commit()

    result = await biz_impact_service.compute_impact(
        db_session, host="bare-01", suppress_reason="维护窗口内抑制")
    assert result["matched"] is True
    # 缺责任人/业务系统的提示
    assert any("batch-job" in m and "责任人" in m for m in result["missing_links"])
    assert any("业务系统" in m for m in result["missing_links"])
    # 维护窗口信息
    windows = {m["name"]: m for m in result["maintenance"]}
    assert "batch-job" in windows
    assert windows["batch-job"]["window"] == "每周日 02:00-04:00"


@pytest.mark.asyncio
async def test_impact_unmatched_host(db_session):
    await _ensure_types(db_session)
    result = await biz_impact_service.compute_impact(db_session, host="ghost-host")
    assert result["matched"] is False
    assert result["chain"] == []
    assert result["missing_links"]


@pytest.mark.asyncio
async def test_impact_api(auth_headers, client, db_session):
    tids = await _ensure_types(db_session)
    host = await _make_ci(db_session, tids["server"], "api-host-01",
                          identity_key="api-host-01",
                          business_system="网关服务", owner="孙七")
    app = await _make_ci(db_session, tids["app"], "gateway",
                         identity_key="gateway",
                         business_system="网关服务", owner="孙七")
    db_session.add(CIRelation(src_id=app.id, dst_id=host.id,
                              relation_type="runs_on", source="manual"))
    await db_session.commit()

    parsed = alert_service.problem_to_parsed({
        "event_id": "evt-imp1", "objectid": "t1", "name": "CPU 使用率过高",
        "severity": "4", "clock": 1700000000,
        "hosts": [{"host": "api-host-01", "host_id": "1001"}],
    }, host_ip="")
    alert, _ = await alert_service.ingest_alert(db_session, parsed, {})
    await db_session.commit()

    resp = await client.get("/api/v1/alerts/evt-imp1/impact", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["matched"] is True
    assert data["host_ci"]["name"] == "api-host-01"
    assert len(data["chain"]) == 2
    assert "网关服务" in data["affected_business_systems"]
    assert "孙七" in data["owners"]
