from types import SimpleNamespace
from app import apm_topology as topology

def test_subnets():
    network=lambda cidr:(SimpleNamespace(cidr=cidr,name='业务',gateway=''),None)
    rows=[network('bad'),network('192.0.0.0/16'),network('192.0.2.0/24')]
    assert topology.subnet_match('192.0.2.8',rows)['cidr']=='192.0.2.0/24'
    assert topology.subnet_match('198.51.100.1',rows)=={}

def test_catalog(monkeypatch):
    monkeypatch.setattr(topology,'objects',lambda:[{'id':'idle','url':'private'},{'id':'live'}])
    monkeypatch.setattr(topology,'ch',lambda sql:b'{"source":"live","n":3}\n{"source":"deleted","n":1}')
    idle,live=topology.catalog(60)
    assert 'url' not in idle and idle['nodes']==[]
    assert live['nodes'][0]['n']==3
