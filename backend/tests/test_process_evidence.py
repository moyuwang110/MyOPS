import json
from app.services.process_evidence import summarize, evidence, collect
from types import SimpleNamespace


def sample(t, cpu, host='node'):
    return dict(host=host, message=json.dumps(dict(host=host, ts=t, processes=[
        dict(name='worker', pid=12, cpu_pct=cpu, rss_mb=80, read_bps=-1)])))


def test_window_host_and_duplicates():
    rows = [sample(9, 99), sample(11, 88, 'bad'), sample(12, 5), sample(12, 5),
            sample(13, 8), sample(21, 100), {'message': 'broken'}]
    data = summarize(rows, ['node'], 10, 20, 12)
    assert data['count'] == 2
    assert data['ranks']['read_bps'] == []
    peak, = evidence(data)['cpu_pct']
    assert peak['seconds_from_alert'] == 1 and peak['value'] == 8
    assert 'frames' not in evidence(data)


def test_ambiguous_hosts():
    assert 'reason' in summarize([sample(12, 5), sample(13, 9, 'two')], ['node','two'], 10, 20, 12)


async def test_no_time():
    assert 'reason' in await collect(None, SimpleNamespace(occurred_at=None))


async def test_failure_is_nonfatal(monkeypatch):
    async def failed(*a, **kw):
        raise TimeoutError
    monkeypatch.setattr('app.services.process_evidence.log_service.query_logs', failed)
    assert 'reason' in await collect(None, SimpleNamespace(host='node'), True)


async def test_alert_history_and_prompt(client, auth_headers, monkeypatch):
    from app.services import alert_service, log_service
    from app.services.prompt_builder import build_analysis_messages
    from datetime import datetime, timezone
    import time

    now = int(time.time())
    old = now - 86400

    async def fake_alert(*args):
        return SimpleNamespace(host='node', host_ip='', occurred_at=datetime.fromtimestamp(old, timezone.utc))

    async def fake_logs(*args, **kwargs):
        assert kwargs['stream'] == 'process_metrics'
        return {'logs': [sample(old, 32), sample(now-30, 94)]}

    monkeypatch.setattr(alert_service, 'find_alert', fake_alert)
    monkeypatch.setattr(log_service, 'query_logs', fake_logs)
    path = '/api/v1/alerts/example/processes'
    history = await client.get(path, headers=auth_headers)
    assert history.status_code == 200
    assert history.json()['ranks']['cpu_pct'][0]['cpu_pct'] == 32
    recent = await client.get(path + '?recent=true', headers=auth_headers)
    assert recent.json()['ranks']['cpu_pct'][0]['cpu_pct'] == 94
    messages = build_analysis_messages({}, {'process_evidence': evidence(history.json())}, {})
    assert 'worker' in messages[-1]['content']
    assert '"value": 94' not in messages[-1]['content']
    client.cookies.clear()
    assert (await client.get(path)).status_code in (401, 403)
