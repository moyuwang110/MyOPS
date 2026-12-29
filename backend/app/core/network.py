import ipaddress

from app.core.exceptions import BizError


def parse_ipv4_network(cidr: str) -> ipaddress.IPv4Network:
    try:
        net = ipaddress.ip_network((cidr or "").strip(), strict=False)
    except ValueError as exc:
        raise BizError(f"无效的 CIDR：{cidr}", code="bad_request") from exc
    if net.version != 4:
        raise BizError("仅支持 IPv4 网段", code="bad_request")
    return net
