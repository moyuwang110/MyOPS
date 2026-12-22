"""故障处理脚本生成测试：大模型路径、失败回退与安全约束。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.exceptions import ConfigMissingError, IntegrationError
from app.services import script_service


class _Resp:
    def __init__(self, content: str):
        self.content = content
        self.provider = "deepseek"
        self.model = "deepseek-chat"


class _Chain:
    def __init__(self, content: str = "", error: Exception | None = None):
        self.content = content
        self.error = error

    async def chat(self, *args, **kwargs):
        if self.error is not None:
            raise self.error
        return _Resp(self.content)


def _report_and_alert():
    report = SimpleNamespace(
        id=7,
        result={
            "root_causes": [{"cause": "磁盘空间耗尽", "confidence": "高", "reason": "日志暴涨"}],
            "remediation": ["清理 /var/log 下的旧日志", "检查日志轮转配置"],
        },
        markdown="# 报告\n磁盘使用率 100%",
    )
    alert = SimpleNamespace(host="web01", title="磁盘空间不足", severity="严重",
                            detail_text="/ 使用率 100%")
    return report, alert


@pytest.mark.asyncio
async def test_generate_with_llm(monkeypatch):
    payload = ('{"check_script": "#!/usr/bin/env bash\\ndf -hT", '
               '"fix_script": "#!/usr/bin/env bash\\nset -euo pipefail\\nls /var/log", '
               '"notes": ["执行前确认日志可清理"]}')

    async def fake_chain(db):
        return _Chain(payload)

    monkeypatch.setattr(script_service, "get_llm_chain", fake_chain)
    report, alert = _report_and_alert()
    data = await script_service.generate_scripts(None, report, alert)

    assert data["source"] == "llm"
    assert data["provider"] == "deepseek"
    assert data["check_script"].startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in data["fix_script"]
    assert data["notes"] == ["执行前确认日志可清理"]
    assert data["warning"] == ""


@pytest.mark.asyncio
async def test_fallback_when_llm_missing(monkeypatch):
    async def fake_chain(db):
        raise ConfigMissingError("大模型供应商")

    monkeypatch.setattr(script_service, "get_llm_chain", fake_chain)
    report, alert = _report_and_alert()
    data = await script_service.generate_scripts(None, report, alert)

    assert data["source"] == "template"
    assert data["warning"]
    assert "df -hT" in data["check_script"]
    assert "TODO" in data["fix_script"]


@pytest.mark.asyncio
async def test_fallback_when_llm_fails(monkeypatch):
    async def fake_chain(db):
        return _Chain(error=IntegrationError("llm", "全部供应商失败"))

    monkeypatch.setattr(script_service, "get_llm_chain", fake_chain)
    report, alert = _report_and_alert()
    data = await script_service.generate_scripts(None, report, alert)
    assert data["source"] == "template"


@pytest.mark.asyncio
async def test_invalid_llm_json_fallback(monkeypatch):
    async def fake_chain(db):
        return _Chain("不是 JSON")

    monkeypatch.setattr(script_service, "get_llm_chain", fake_chain)
    report, alert = _report_and_alert()
    data = await script_service.generate_scripts(None, report, alert)
    assert data["source"] == "template"


def test_fallback_scripts_are_safe():
    report, alert = _report_and_alert()
    data = script_service._fallback_scripts(report, alert)
    text = data["check_script"] + data["fix_script"]
    for danger in ("rm -rf /", "mkfs", "dd if=", "chmod -R 777"):
        assert danger not in text
    assert data["check_script"].startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in data["fix_script"]


def test_fallback_windows_uses_powershell():
    report = SimpleNamespace(id=31, result={"remediation": ["重启服务"]},
                             markdown="Windows 内存告警")
    alert = SimpleNamespace(host="PD39", title="Windows: 高内存使用率",
                            severity="警告", detail_text="内存 > 90%")
    data = script_service._fallback_scripts(report, alert)
    assert data["check_script"].startswith("# 检查脚本（PowerShell")
    assert "Get-ComputerInfo" in data["check_script"]
    assert "Get-WinEvent" in data["check_script"]
    assert "Restart-Service" in data["fix_script"]
    assert "PowerShell" in data["warning"]


@pytest.mark.asyncio
async def test_scripts_api_not_found(client, auth_headers):
    resp = await client.post("/api/v1/reports/999999/scripts", headers=auth_headers)
    assert resp.status_code == 404
