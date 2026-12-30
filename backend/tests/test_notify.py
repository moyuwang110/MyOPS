"""AC-8 / TR-11.1：飞书/企微签名、消息结构、错误透传、超长截断。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from urllib.parse import parse_qs, urlparse

import pytest

from app.core.exceptions import IntegrationError
from app.integrations.notify.feishu import FeishuChannel
from app.integrations.notify.wecom import WeComChannel
from app.integrations.notify.render import build_notify_view, render_markdown

VIEW = {
    "title": "CPU utilization > 90%",
    "severity": "严重",
    "host": "web01",
    "host_ip": "10.0.0.12",
    "host_display": "10.0.0.12",
    "status": "problem",
    "time": "2026-09-22 10:00:00",
    "message": "CPU utilization > 90% — web01 CPU 使用率达到 95%",
    "remediation": ["扩容或迁移热点进程", "检查异常进程"],
    "link": "http://itops/alerts/1",
}


def test_feishu_signature(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1700000000)
    ch = FeishuChannel({
        "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/xxx",
        "secret": "AAA",
    })
    url = ch._signed_url()
    q = parse_qs(urlparse(url).query)
    assert q["timestamp"][0] == "1700000000"
    sign = q["sign"][0]
    string_to_sign = "1700000000\nAAA".encode()
    expect = base64.b64encode(
        hmac.new(string_to_sign, b"", digestmod=hashlib.sha256).digest()
    ).decode()
    assert sign == expect


def test_wecom_signature(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1700000000)
    ch = WeComChannel({
        "webhook_url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k",
        "secret": "SEC123",
    })
    url = ch._signed_url()
    q = parse_qs(urlparse(url).query)
    sign = q["sign"][0]
    expect_raw = hmac.new(
        "SEC123".encode(), "1700000000\nSEC123".encode(), hashlib.sha256
    ).digest()
    # parse_qs 已把 %3D 解码回 '='，直接比对 base64 摘要
    assert sign == base64.b64encode(expect_raw).decode()


async def test_feishu_card_structure(monkeypatch):
    captured = {}

    class _Resp:
        status_code = 200
        text = "{}"

        def json(self):
            return {"errcode": 0}

    class _HTTP:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *x):
            return None

        async def post(self, url, json=None):
            captured["url"] = url
            captured["json"] = json
            return _Resp()

    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", _HTTP)
    monkeypatch.setattr(time, "time", lambda: 1700000000)
    ch = FeishuChannel({"webhook_url": "http://feishu/hook", "secret": "s"})
    await ch.send_report(VIEW)
    payload = captured["json"]
    assert payload["msg_type"] == "interactive"
    card = payload["card"]
    assert card["header"]["template"] == "red"
    assert card["header"]["title"]["content"] == "【10.0.0.12:出现故障】"
    assert len(card["elements"]) == 1
    text = card["elements"][0]["text"]["content"]
    assert "告警信息：CPU utilization" in text and "详情：web01" in text
    assert "时间：" in text and "扩容" in text and "http" not in text


def test_feishu_templates():
    from app.integrations.notify.feishu import render_card, templates
    from app.core.exceptions import BizError
    view = dict(VIEW, time="2026-12-30T01:15:00+00:00", remediation=["甲","甲","乙","丙"])
    title, body = render_card(view, {"card_title":"{host} {status}", "card_body":"{time} {fix}"})
    assert title == "web01 出现故障"
    assert body == "2026-12-30 09:15:00 甲；乙"
    title, body = render_card(dict(view, status="resolved", recovery_time=view["time"]), {})
    assert "已恢复" in title and "甲" not in body
    with pytest.raises(BizError):
        templates({"card_body":"{secret}"})


async def test_wecom_payload_and_error(monkeypatch):
    captured = {}

    class _Resp:
        def __init__(self, code):
            self.status_code = 200
            self.text = "{}"
            self._code = code

        def json(self):
            return {"errcode": self._code, "errmsg": "invalid webhook"}

    class _HTTP:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *x):
            return None

        async def post(self, url, json=None):
            captured["json"] = json
            return _Resp(99993)

    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", _HTTP)
    ch = WeComChannel({"webhook_url": "http://wecom/hook"})
    with pytest.raises(IntegrationError):
        await ch.send_report(VIEW)
    assert captured["json"]["msgtype"] == "markdown"
    assert "修复建议" in captured["json"]["markdown"]["content"]


def test_truncation():
    view = {**VIEW, "remediation": ["x" * 5000]}
    md = render_markdown(view, max_len=1000)
    assert len(md) <= 1050
    assert "截断" in md


def test_notify_link_uses_hash_route():
    """M5：前端为 hash 路由，卡片链接必须包含 /#/ 前缀。"""
    from app.services.notify_service import build_link
    link = build_link(42)
    assert link.endswith("/#/alerts/42")
    assert "/alerts/42" not in link.replace("/#/alerts/42", "")


def test_view_build_from_result():
    result = {
        "root_causes": [{"cause": "磁盘满", "confidence": "高", "reason": "r"}],
        "evidence": [{"type": "log", "ref": "10:00 openobserve", "summary": "No space"}],
        "remediation": [{"step": "清理日志"}],
        "impact": "写入失败",
    }
    view = build_notify_view(
        {"title": "disk full", "host": "db01", "host_ip": "10.1.1.1",
         "severity": "灾难", "status": "problem", "occurred_at": "t",
         "message": "disk full — 磁盘使用率 100%"},
        result, "http://x/1",
    )
    assert view["host_ip"] == "10.1.1.1"
    assert view["host_display"] == "10.1.1.1"
    assert view["remediation"] == ["清理日志"]
    assert "磁盘" not in view.get("root_causes", [])  # 旧字段已移除


def test_view_fallback_to_root_cause_when_no_remediation():
    """没有 remediation 时，用 root_causes 兜底作为修复建议起点。"""
    result = {
        "root_causes": [{"cause": "磁盘满", "confidence": "高"}],
        "remediation": [],
    }
    view = build_notify_view(
        {"title": "disk", "host": "db01", "severity": "灾难",
         "status": "problem", "occurred_at": "t"},
        result, "http://x/1",
    )
    assert any("排查方向" in s for s in view["remediation"])


def test_no_severity_fallback():
    from app.integrations.notify.feishu import render_card
    view = dict(VIEW, detail="", severity="一般严重")
    _, body = render_card(view, {})
    assert "详情" not in body and "一般严重" not in body and "修复建议" in body
    _, body = render_card(view, {"card_body":"等级：{severity}\n故障说明：{detail}\n{alert}"})
    assert body == "等级：一般严重\n" + VIEW["title"]


async def test_event_detail_priority(monkeypatch):
    from types import SimpleNamespace
    from app.services import feishu_detail as fd
    alert = SimpleNamespace(source="zabbix", event_id="1", host_id="5", title="高内存", severity="一般严重", detail_text="原始描述")
    report = SimpleNamespace(result={"evidence":[{"summary":"指标持续升高"}]})

    class Client:
        value = "90.5663"
        opdata = "运行数据"

        async def call(self, method, params):
            if method == "event.get":
                return [dict(eventid="1", objectid="2", clock="2000", name="高内存 (>90% for 5m)", opdata=self.opdata)]
            if method == "trigger.get":
                return [dict(items=[dict(hostid="5", itemid="6", key_="vm.memory.util", value_type="0", units="%", name="RAM")])]
            assert params["time_till"] == 2000
            return [{"value":self.value}] if self.value else []

    client = Client()

    async def get_client(db):
        return client

    monkeypatch.setattr(fd, "get_zabbix_client", get_client)
    text = await fd.detail_for(None, alert, report)
    assert "90.57%" in text and ">90%" in text and "5分钟" in text
    client.value = ""
    assert await fd.detail_for(None, alert, report) == "运行数据"
    client.opdata = ""
    assert await fd.detail_for(None, alert, report) == "分析摘要：指标持续升高"
    report.result = {}
    assert await fd.detail_for(None, alert, report) == "原始描述"
    alert.detail_text = "一般严重"
    assert not await fd.detail_for(None, alert, report)
