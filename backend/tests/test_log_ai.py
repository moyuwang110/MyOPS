"""日志 AI 分析服务测试。"""
from __future__ import annotations

import json

import pytest

from app.core.exceptions import BizError
from app.services import log_ai_service, log_analysis_service


class _Resp:
    def __init__(self, content: str):
        self.content = content
        self.provider = "minimax"
        self.model = "test-model"
        self.degraded_from = ""


class _Chain:
    def __init__(self, content: str):
        self.content = content
        self.calls = 0

    async def chat(self, messages, json_mode=False, max_tokens=None):
        self.calls += 1
        return _Resp(self.content)


def _rows() -> list[dict]:
    return [
        {"ts": 1700000000, "level": "错误", "host": "web01",
         "message": "upstream timed out", "source": "nginx"},
        {"ts": 1700000060, "level": "信息", "host": "web01",
         "message": "GET /health 200", "source": "nginx"},
    ]


@pytest.mark.asyncio
async def test_analyze_logs_success(monkeypatch):
    async def fake_fetch(*args, **kwargs):
        return _rows()

    chain = _Chain(json.dumps({
        "summary": "存在上游超时错误",
        "severity": "警告",
        "key_findings": [{"title": "upstream timed out", "detail": "出现错误日志",
                          "severity": "高", "evidence": "web01 错误日志 1 条"}],
        "root_causes": [{"cause": "上游服务响应超时", "confidence": "中", "reason": "日志直接报错"}],
        "recommendations": ["检查上游服务状态"],
        "prevention": ["增加超时告警"],
    }, ensure_ascii=False))

    monkeypatch.setattr(log_analysis_service, "_fetch", fake_fetch)
    async def fake_chain(db):
        return chain
    monkeypatch.setattr(log_ai_service, "get_llm_chain", fake_chain)

    result = await log_ai_service.analyze_logs(
        None, "openobserve", "nginx", ["web01"], 1699999000, 1700001000)

    assert result["report"]["severity"] == "警告"
    assert result["report"]["summary"] == "存在上游超时错误"
    assert result["report"]["recommendations"] == ["检查上游服务状态"]
    assert result["meta"]["log_total"] == 2
    assert result["meta"]["provider"] == "minimax"
    assert "# 日志 AI 分析报告" in result["markdown"]
    assert chain.calls == 1


@pytest.mark.asyncio
async def test_analyze_logs_no_data(monkeypatch):
    async def fake_fetch(*args, **kwargs):
        return []

    monkeypatch.setattr(log_analysis_service, "_fetch", fake_fetch)
    with pytest.raises(BizError) as exc:
        await log_ai_service.analyze_logs(
            None, "openobserve", "nginx", [], 1699999000, 1700001000)
    assert exc.value.code == "no_logs"


@pytest.mark.asyncio
async def test_analyze_logs_repairs_invalid_json(monkeypatch):
    async def fake_fetch(*args, **kwargs):
        return _rows()

    bad_content = "not json"
    good_content = json.dumps({
        "summary": "ok", "severity": "正常", "key_findings": [],
        "root_causes": [], "recommendations": [], "prevention": [],
    }, ensure_ascii=False)

    class _RepairChain:
        calls = 0

        async def chat(self, messages, json_mode=False, max_tokens=None):
            self.calls += 1
            return _Resp(bad_content if self.calls == 1 else good_content)

    chain = _RepairChain()

    async def fake_chain(db):
        return chain

    monkeypatch.setattr(log_analysis_service, "_fetch", fake_fetch)
    monkeypatch.setattr(log_ai_service, "get_llm_chain", fake_chain)
    result = await log_ai_service.analyze_logs(
        None, "openobserve", "nginx", [], 1699999000, 1700001000)
    assert result["report"]["summary"] == "ok"
    assert chain.calls == 2
