"""日志主机筛选：资产主机名 ↔ IP 映射。"""
from __future__ import annotations

import pytest

from app.models.asset import CIInstance
from app.services import log_service


async def _add_asset(db, host: str, ip: str) -> None:
    db.add(CIInstance(
        type_id=1, name=ip, identity_key=f"test-{host}",
        attributes={"hostname": host, "primary_ip": ip},
    ))
    await db.commit()


@pytest.mark.asyncio
async def test_resolve_host_tokens_ip_to_hostname(db_session):
    await _add_asset(db_session, "outline", "192.168.107.150")
    tokens = await log_service.resolve_host_tokens(
        db_session, ["192.168.107.150", "web01"])
    assert tokens == ["outline", "web01"]
    assert (await log_service.host_ip_map(db_session))["outline"] == "192.168.107.150"


@pytest.mark.asyncio
async def test_log_filters_returns_host_ips(db_session, monkeypatch):
    await _add_asset(db_session, "outline", "192.168.107.150")

    class _Client:
        stream = "linux"
        host_field = "host_name"
        source_field = "service"

        async def distinct_values(self, field, hours=24):
            if field == "host_name":
                return ["outline", "unknown"]
            return ["sshd"]

    async def _get_config(*args, **kwargs):
        class _Row:
            provider = "openobserve"
            name = "OpenObserve"
        return _Row()

    monkeypatch.setattr(
        "app.services.config_service.get_config_by_provider", _get_config)
    monkeypatch.setattr(log_service, "decrypt_settings", lambda row: {})
    monkeypatch.setattr(
        log_service, "build_platform_client", lambda *a, **k: _Client())

    result = await log_service.log_filters(db_session, "openobserve")
    assert result["hosts"] == ["outline", "unknown"]
    assert result["sources"] == ["sshd"]
    assert result["host_ips"] == {"outline": "192.168.107.150"}


@pytest.mark.asyncio
async def test_query_logs_resolves_ip_host(db_session, monkeypatch):
    await _add_asset(db_session, "outline", "192.168.107.150")
    captured = {}

    class _Client:
        stream = "linux"

        async def query(self, q):
            captured["q"] = q
            return []

    async def _get_config(*args, **kwargs):
        return object()

    monkeypatch.setattr(
        "app.services.config_service.get_config_by_provider", _get_config)
    monkeypatch.setattr(log_service, "decrypt_settings", lambda row: {})
    monkeypatch.setattr(
        log_service, "build_platform_client", lambda *a, **k: _Client())
    monkeypatch.setattr(
        log_service, "_enabled_platform_rows",
        lambda db: _rows(),
    )

    async def _rows():
        class _Row:
            provider = "openobserve"
            name = "OpenObserve"
        return [_Row()]

    await log_service.query_logs(
        db_session, "openobserve", 0, 1, "", "", 10,
        hosts=["192.168.107.150"], stream="linux")
    assert captured["q"].hosts == ["outline"]
