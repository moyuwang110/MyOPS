"""运维工具箱：地址扫描。

安全约束：
- 仅允许扫描私有 IP 段（RFC 1918），避免被用作外网探测跳板；
- 单次扫描最多 256 个地址（/24），防止资源耗尽；
- 每个地址探测有超时上限，并发数受控。
"""
from __future__ import annotations

import asyncio
import io
import ipaddress
import logging
import re
import socket
import subprocess
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

# 允许扫描的私网网段（RFC 1918 + 环回 + 链路本地）
_PRIVATE_NETWORKS = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
]

# 单次扫描最大地址数
MAX_SCAN_HOSTS = 256
# 单主机 ping 超时（秒）
PING_TIMEOUT = 1.0
# TCP 连接超时（秒）
TCP_TIMEOUT = 0.8
# 并发探测数
SCAN_CONCURRENCY = 32
# 端口探测并发数（禁 PING 时依赖端口探测，需更高并发保证扫描时长可控）
PORT_CONCURRENCY = 96
# 常用 TCP 端口：用于在 ICMP 被禁时快速判定主机存活
COMMON_TCP_PORTS = [80, 443, 22, 3389, 445, 8080]
# 扩展端口：覆盖只开放非标端口的服务器/网络设备，避免禁 PING 主机漏检
EXTENDED_TCP_PORTS = [
    21, 23, 25, 53, 110, 111, 135, 139, 143, 389, 465, 587, 631,
    636, 873, 993, 995, 1080, 1433, 1521, 1723, 2049, 2181, 2375,
    3000, 3306, 5432, 5672, 5900, 5985, 6379, 7001, 8000, 8443,
    8888, 9000, 9090, 9200, 11211, 27017,
]


def _is_private_cidr(cidr: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    """校验 CIDR 合法性且属于私网，返回 network 对象；否则抛 ValueError。"""
    try:
        net = ipaddress.ip_network(cidr, strict=False)
    except ValueError as exc:
        raise ValueError(f"无效的 CIDR 地址：{cidr}") from exc
    if net.version != 4:
        raise ValueError("仅支持 IPv4 地址扫描")
    for priv in _PRIVATE_NETWORKS:
        if net.subnet_of(priv):
            if net.num_addresses > MAX_SCAN_HOSTS:
                raise ValueError(f"扫描范围过大，最多支持 {MAX_SCAN_HOSTS} 个地址（/24）")
            return net
    raise ValueError("仅允许扫描私有 IP 段（10.x / 172.16-31.x / 192.168.x）")


async def _ping_host(ip: str) -> tuple[bool, float | None]:
    """使用系统 ping 探测主机是否存活，返回 (是否存活, 响应毫秒数)。"""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ping", "-c", "1", "-W", str(int(PING_TIMEOUT)), ip,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await proc.communicate()
        if proc.returncode != 0:
            return False, None
        # 解析 ping 输出中的 time=X ms
        m = re.search(rb"time=([\d.]+)\s*ms", stdout)
        ms = float(m.group(1)) if m else None
        return True, ms
    except (FileNotFoundError, OSError, ValueError):
        return False, None


async def _tcp_probe(ip: str, port: int) -> tuple[bool, float]:
    """尝试 TCP 连接指定端口，返回 (是否连通, 响应毫秒数)。"""
    start = datetime.now()
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(ip, port), timeout=TCP_TIMEOUT
        )
        writer.close()
        await writer.wait_closed()
        elapsed = (datetime.now() - start).total_seconds() * 1000
        return True, round(elapsed, 1)
    except (asyncio.TimeoutError, OSError, ConnectionRefusedError):
        return False, 0.0


async def _probe_ports(ip: str, ports: list[int],
                       sem: asyncio.Semaphore | None = None) -> tuple[list[int], float | None]:
    """并发探测一组 TCP 端口，返回 (开放端口列表, 首个成功响应毫秒)。"""
    async def _one(port: int):
        if sem is not None:
            async with sem:
                ok, ms = await _tcp_probe(ip, port)
        else:
            ok, ms = await _tcp_probe(ip, port)
        return port, ok, ms

    results = await asyncio.gather(*[_one(p) for p in ports], return_exceptions=True)
    open_ports: list[int] = []
    first_ms: float | None = None
    for item in results:
        if isinstance(item, BaseException):
            continue
        port, ok, ms = item
        if ok:
            open_ports.append(port)
            if first_ms is None:
                first_ms = ms
    return sorted(open_ports), first_ms


async def _probe_host(ip: str, arp_mac: str = "",
                      port_sem: asyncio.Semaphore | None = None) -> dict:
    """多手段存活探测：ICMP → 常用端口 → 扩展端口 → ARP 表。

    禁用 ICMP 的主机通过 TCP 端口或 ARP 记录判定存活，避免漏检。
    """
    ping_ok, ping_ms = await _ping_host(ip)

    open_ports, tcp_ms = await _probe_ports(ip, COMMON_TCP_PORTS, port_sem)
    if not open_ports:
        # 常用端口全关时扩大端口范围，覆盖只开放非标端口的禁 PING 主机
        open_ports, tcp_ms = await _probe_ports(ip, EXTENDED_TCP_PORTS, port_sem)

    if ping_ok:
        source = "icmp"
    elif open_ports:
        source = f"tcp/{open_ports[0]}"
    elif arp_mac:
        # 同二层网段：ARP 表存在 MAC 即说明主机在线（即使禁 PING 且无开放端口）
        source = "arp"
    else:
        return {"alive": False, "source": "", "response_ms": None,
                "open_ports": [], "arp_mac": ""}

    return {
        "alive": True,
        "source": source,
        "response_ms": ping_ms if ping_ms is not None else tcp_ms,
        "open_ports": open_ports,
        "arp_mac": arp_mac,
    }


def _resolve_hostname(ip: str) -> str:
    """反向解析主机名，失败返回空串。"""
    try:
        return socket.gethostbyaddr(ip)[0]
    except (socket.herror, socket.gaierror, OSError):
        return ""


def _read_arp_table() -> dict[str, str]:
    """读取 /proc/net/arp，返回 ip -> mac 映射。"""
    table: dict[str, str] = {}
    try:
        with open("/proc/net/arp", "r", encoding="utf-8") as f:
            next(f, None)  # 跳过表头
            for line in f:
                parts = line.split()
                if len(parts) >= 4:
                    ip, _, _, mac = parts[0], parts[1], parts[2], parts[3]
                    if mac != "00:00:00:00:00:00":
                        table[ip] = mac
    except OSError:
        pass
    return table


async def scan_addresses(cidr: str) -> dict:
    """扫描指定私网 CIDR，返回全部地址的状态网格与统计。

    地址状态：used（已用/存活）、free（空闲）、unknown（未知）、conflict（冲突）
    返回结构：{"cidr", "gateway", "netmask", "total", "used", "free", "unknown",
              "conflict", "utilization", "last_scan", "addresses": [...]}
    """
    net = _is_private_cidr(cidr)
    all_ips = [str(h) for h in net.hosts()]
    if not all_ips:
        return {"cidr": cidr, "gateway": "", "netmask": str(net.netmask),
                "total": 0, "used": 0, "free": 0, "unknown": 0,
                "conflict": 0, "utilization": 0.0, "last_scan": "", "addresses": []}

    # 网关约定为网段第一个主机地址
    gateway = all_ips[0]
    scanned_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    logger.info("开始地址扫描：%s（%d 个地址）", cidr, len(all_ips))

    sem = asyncio.Semaphore(SCAN_CONCURRENCY)
    port_sem = asyncio.Semaphore(PORT_CONCURRENCY)
    # 扫描前的 ARP 表：禁 PING 但与网关同网段的主机可据此判定在线
    arp_before = _read_arp_table()

    async def _probe(ip: str) -> tuple[str, dict]:
        async with sem:
            return ip, await _probe_host(ip, arp_before.get(ip, ""), port_sem)

    raw_results = await asyncio.gather(*[_probe(ip) for ip in all_ips],
                                       return_exceptions=True)
    probe_map: dict[str, dict] = {}
    for item in raw_results:
        if isinstance(item, BaseException):
            logger.warning("地址探测异常：%s", item)
            continue
        probe_map[item[0]] = item[1]

    # 扫描后从 ARP 表补充 MAC
    arp = _read_arp_table()

    addresses: list[dict] = []
    for ip in all_ips:
        probe = probe_map.get(ip)
        mac = arp.get(ip, "")
        if probe is None:
            # 探测过程异常：标记未知，避免误判为空闲造成「检测失败」
            addresses.append({
                "ip": ip, "status": "unknown", "mac": mac, "hostname": "",
                "response_ms": None, "open_ports": [], "source": "",
                "discovered_at": "", "note": "probe-error",
            })
            continue
        mac = mac or probe.get("arp_mac") or ""
        alive = bool(probe["alive"])
        if not alive and mac:
            # 扫描后 ARP 表新增的 MAC 同样说明主机在线
            alive = True
            probe = {**probe, "source": "arp"}
        hostname = _resolve_hostname(ip) if alive else ""
        addresses.append({
            "ip": ip,
            "status": "used" if alive else "free",
            "mac": mac,
            "hostname": hostname,
            "response_ms": probe["response_ms"],
            "open_ports": probe["open_ports"],
            "source": probe["source"],
            "discovered_at": scanned_at if alive else "",
            "note": "" if alive else "no-response",
        })

    # 冲突检测：IP 对应多 MAC 或 MAC 对应多 IP 均标记为 conflict
    addresses = _detect_conflicts(addresses)

    total = len(addresses)
    used = sum(1 for a in addresses if a["status"] == "used")
    free = sum(1 for a in addresses if a["status"] == "free")
    unknown = sum(1 for a in addresses if a["status"] == "unknown")
    conflict = sum(1 for a in addresses if a["status"] == "conflict")
    utilization = round(used / total * 100, 1) if total else 0.0

    logger.info("地址扫描完成：%s，已用 %d/%d，利用率 %.1f%%", cidr, used, total, utilization)
    return {
        "cidr": cidr,
        "gateway": gateway,
        "netmask": str(net.netmask),
        "total": total,
        "used": used,
        "free": free,
        "unknown": unknown,
        "conflict": conflict,
        "utilization": utilization,
        "last_scan": scanned_at,
        "addresses": addresses,
    }


def _detect_conflicts(addresses: list[dict]) -> list[dict]:
    """双向冲突检测：
    - 同一 IP 对应多个 MAC（ARP 漂移）→ conflict
    - 同一 MAC 对应多个 IP → conflict
    """
    ip_to_macs: dict[str, set[str]] = {}
    mac_to_ips: dict[str, set[str]] = {}

    for a in addresses:
        if a["status"] != "used" or not a["mac"]:
            continue
        mac = a["mac"].lower()
        ip_to_macs.setdefault(a["ip"], set()).add(mac)
        mac_to_ips.setdefault(mac, set()).add(a["ip"])

    for a in addresses:
        if a["status"] != "used":
            continue
        macs = ip_to_macs.get(a["ip"])
        if macs and len(macs) > 1:
            a["status"] = "conflict"
            a["note"] = f"IP {a['ip']} 对应多个 MAC: {', '.join(sorted(macs))}"
            continue
        if a["mac"]:
            ips = mac_to_ips.get(a["mac"].lower())
            if ips and len(ips) > 1:
                a["status"] = "conflict"
                a["note"] = f"MAC {a['mac']} 出现在多个 IP: {', '.join(sorted(ips))}"
    return addresses
