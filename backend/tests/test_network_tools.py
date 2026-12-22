"""运维工具箱：地址扫描 CIDR 校验测试。"""
from __future__ import annotations

import pytest

from app.services.network_tool_service import _is_private_cidr


# ---------- CIDR 校验 ----------

def test_private_cidr_192_168():
    net = _is_private_cidr("192.168.1.0/24")
    assert net.num_addresses == 256


def test_private_cidr_10():
    net = _is_private_cidr("10.0.0.0/24")
    assert net.num_addresses == 256


def test_private_cidr_172_16():
    net = _is_private_cidr("172.16.5.0/24")
    assert net.num_addresses == 256


def test_public_cidr_rejected():
    with pytest.raises(ValueError, match="私有"):
        _is_private_cidr("8.8.8.0/24")


# ---------- 禁 PING 主机的多手段存活探测 ----------

async def test_probe_host_tcp_fallback_when_ping_disabled(monkeypatch):
    """禁 PING 的主机只要有开放端口就判定在线（含非标端口）。"""
    from app.services import network_tool_service as svc

    async def _no_ping(ip):
        return False, None

    async def _fake_tcp(ip, port):
        return (port == 8443), (6.0 if port == 8443 else 0.0)

    monkeypatch.setattr(svc, "_ping_host", _no_ping)
    monkeypatch.setattr(svc, "_tcp_probe", _fake_tcp)

    probe = await svc._probe_host("192.168.1.10")
    assert probe["alive"] is True
    assert probe["source"] == "tcp/8443"
    assert 8443 in probe["open_ports"]


async def test_probe_host_arp_fallback(monkeypatch):
    """禁 PING 且端口全关时，ARP 表存在 MAC 仍判定在线。"""
    from app.services import network_tool_service as svc

    async def _no_ping(ip):
        return False, None

    async def _no_tcp(ip, port):
        return False, 0.0

    monkeypatch.setattr(svc, "_ping_host", _no_ping)
    monkeypatch.setattr(svc, "_tcp_probe", _no_tcp)

    probe = await svc._probe_host("192.168.1.11", arp_mac="aa:bb:cc:dd:ee:ff")
    assert probe["alive"] is True
    assert probe["source"] == "arp"

    dead = await svc._probe_host("192.168.1.12")
    assert dead["alive"] is False


async def test_scan_addresses_marks_probe_error_unknown(monkeypatch):
    """探测过程抛异常时标记 unknown，而不是误判为空闲。"""
    from app.services import network_tool_service as svc

    async def _boom(*args, **kwargs):
        raise RuntimeError("probe crashed")

    monkeypatch.setattr(svc, "_probe_host", _boom)
    monkeypatch.setattr(svc, "_read_arp_table", lambda: {})
    monkeypatch.setattr(svc, "_resolve_hostname", lambda ip: "")

    result = await svc.scan_addresses("192.168.9.0/30")
    assert result["unknown"] == result["total"]
    assert all(a["status"] == "unknown" for a in result["addresses"])


def test_ipv6_rejected():
    with pytest.raises(ValueError, match="IPv4"):
        _is_private_cidr("fd00::/64")


def test_too_large_cidr_rejected():
    with pytest.raises(ValueError, match="最多支持 256"):
        _is_private_cidr("10.0.0.0/16")


def test_invalid_cidr_rejected():
    with pytest.raises(ValueError, match="无效的 CIDR"):
        _is_private_cidr("not-a-cidr")


def test_dhcp_routes_removed():
    """DHCP 信息模块已下线：路由中不应再出现 dhcp。"""
    from app.api.v1 import network_tools

    paths = [getattr(route, "path", "") for route in network_tools.router.routes]
    assert paths and all("dhcp" not in path for path in paths)
