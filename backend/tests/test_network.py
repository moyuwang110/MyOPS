import pytest

from app.core.exceptions import BizError
from app.core.network import parse_ipv4_network
from app.services.ipam_service import _parse_cidr


def test_network_limits():
    assert str(parse_ipv4_network(' 10.2.3.4/8 ')) == '10.0.0.0/8'
    assert _parse_cidr('10.0.0.1/16').num_addresses == 65536
    with pytest.raises(BizError):
        _parse_cidr('10.0.0.0/15')


@pytest.mark.parametrize('value', ['', 'invalid', '::1/128'])
def test_invalid_network(value):
    with pytest.raises(BizError):
        parse_ipv4_network(value)
