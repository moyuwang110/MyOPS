"""故障处理脚本生成：基于根因分析报告生成检查脚本与修复脚本（仅文本，不执行）。"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConfigMissingError, IntegrationError
from app.integrations.llm import LLMParserError, parse_structured_json
from app.models.alert import Alert
from app.models.report import Report
from app.services.llm_service import get_llm_chain

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是资深 Linux / Windows 运维专家。根据给定的告警与根因分析报告，生成两份可在故障服务器上执行的脚本。

严格只输出 JSON 对象（不要 Markdown 代码块）：
{"check_script": "#!/usr/bin/env bash\\n...", "fix_script": "#!/usr/bin/env bash\\n...", "notes": ["..."]}

要求：
1. check_script 只做只读检查（systemctl status、df、free、ss、ps、journalctl --since、日志 tail、端口探测等），绝不修改系统。
2. fix_script 用于修复：必须以 set -euo pipefail 开头，先输出将要执行的动作，涉及配置文件时先备份（cp xxx xxx.bak.$(date +%s)），涉及重启服务前输出明确提示。
3. 禁止出现危险命令：rm -rf /、mkfs、dd、格式化、chmod -R 777 /、清空日志、关闭防火墙/ SELinux；如报告明确要求重启数据库或关键服务，只允许 systemctl restart <单个服务> 且前后加提示。
4. 不使用交互式命令（vim、top、交互 read），命令需限制输出量（tail -n、--since、timeout 60）。
5. 中文注释说明每一步目的；信息不足处用 "# TODO: 需人工确认" 标注，不要编造主机名或路径。
6. 脚本第一行为 #!/usr/bin/env bash；若报告明显是 Windows 故障，可用 PowerShell 语法，首行 # check script（PowerShell）。
"""


def _report_brief(report: Report, alert: Alert | None) -> str:
    result = report.result or {}
    lines: list[str] = []
    if alert is not None:
        lines += [
            f"告警标题：{alert.title or ''}",
            f"故障主机：{alert.host or ''}",
            f"告警级别：{alert.severity or ''}",
            f"告警内容：{(alert.detail_text or '')[:800]}",
        ]
    lines.append("根因分析结论：")
    for item in (result.get("root_causes") or [])[:5]:
        if isinstance(item, dict):
            lines.append(f"- {item.get('cause', '')}（置信度 {item.get('confidence', '')}）：{item.get('reason', '')}")
        else:
            lines.append(f"- {item}")
    lines.append("建议处置：")
    for item in (result.get("remediation") or [])[:8]:
        if isinstance(item, dict):
            lines.append(f"- {item.get('action') or item.get('step') or item}")
        else:
            lines.append(f"- {item}")
    lines.append("报告摘要：")
    lines.append((report.markdown or "")[:1500])
    return "\n".join(lines)


def _is_windows(report: Report, alert: Alert | None) -> bool:
    text = " ".join([
        alert.title if alert else "",
        alert.detail_text if alert else "",
        alert.host if alert else "",
        report.markdown or "",
    ]).lower()
    return any(k in text for k in ("windows", "powershell", "win32", "window server"))


def _fallback_scripts(report: Report, alert: Alert | None) -> dict[str, Any]:
    """大模型不可用时的通用模板（只读检查 + 人工确认后的基础修复）。"""
    host = (alert.host if alert else "") or "目标主机"
    title = (alert.title if alert else "") or "故障"
    remediation = [str(x) if not isinstance(x, dict) else str(x.get("action", ""))
                   for x in ((report.result or {}).get("remediation") or [])][:5]
    todo = "\n".join(f"# TODO: {item}" for item in remediation) or "# TODO: 请结合报告补充修复步骤"

    if _is_windows(report, alert):
        check = f"""# 检查脚本（PowerShell 通用模板，报告 #{report.id}：{title}）
# 主机：{host}
$ErrorActionPreference = 'Continue'
Write-Host "===== 系统信息 ====="
Get-ComputerInfo | Select-Object CsName, WindowsProductName, OsVersion, CsTotalPhysicalMemory
Write-Host "===== 磁盘 ====="
Get-PSDrive -PSProvider FileSystem | Select-Object Name, @{{n='UsedGB';e={{[math]::Round($_.Used/1GB,2)}}}}, @{{n='FreeGB';e={{[math]::Round($_.Free/1GB,2)}}}}
Write-Host "===== 内存占用 TOP15 ====="
Get-Process | Sort-Object -Property WorkingSet64 -Descending | Select-Object -First 15 Name, Id, @{{n='MemMB';e={{[math]::Round($_.WorkingSet64/1MB,1)}}}}
Write-Host "===== 未运行/异常服务 ====="
Get-Service | Where-Object {{ $_.Status -ne 'Running' }} | Select-Object Name, DisplayName, Status
Write-Host "===== 最近 1 小时错误事件 ====="
Get-WinEvent -FilterHashtable @{{LogName='System'; Level=1,2; StartTime=(Get-Date).AddHours(-1)}} -MaxEvents 30 -ErrorAction SilentlyContinue |
  Format-List TimeCreated, Id, ProviderName, Message
"""
        fix = f"""# 修复脚本（PowerShell 通用模板，报告 #{report.id}：{title}）
# 请先执行检查脚本确认故障，再逐条确认本脚本内容后执行
$ErrorActionPreference = 'Stop'
Write-Host "即将执行修复，主机：{host}"
{todo}
Write-Host "请根据上方 TODO 与报告内容补充/确认命令后再执行"
# 示例：重启单个服务（执行前请确认服务名）
# Restart-Service -Name '<service>' -Confirm
"""
        return {
            "check_script": check,
            "fix_script": fix,
            "notes": ["当前为大模型不可用时的通用 PowerShell 模板，建议配置大模型后重新生成更贴合报告的脚本"],
            "source": "template",
            "provider": "",
            "model": "",
            "warning": "未调用大模型（未配置或调用失败），已返回通用 PowerShell 模板脚本",
        }

    check = f"""#!/usr/bin/env bash
# 检查脚本（通用模板，报告 #{report.id}：{title}）
# 主机：{host}
set -uo pipefail
echo "===== 主机与负载 ====="
hostname; date; uptime
echo "===== 磁盘 ====="
df -hT
echo "===== 内存 ====="
free -m
echo "===== 失败的服务 ====="
systemctl --failed --no-pager || true
echo "===== 最近错误日志（1 小时） ====="
journalctl -p err --since "-1h" --no-pager 2>/dev/null | tail -n 80 || true
echo "===== 端口与连接 ====="
ss -s 2>/dev/null || true
echo "===== 重点进程 ====="
ps -eo pid,ppid,pcpu,pmem,etime,cmd --sort=-pcpu | head -n 15
"""

    fix = f"""#!/usr/bin/env bash
# 修复脚本（通用模板，报告 #{report.id}：{title}）
# 请先执行检查脚本确认故障，再按报告逐条确认本脚本内容后执行
set -euo pipefail
echo "即将执行修复，主机：{host}"
{todo}
echo "请根据上方 TODO 与报告内容补充/确认命令后再执行"
# 示例：重启单个服务（执行前请确认服务名）
# systemctl restart <service>
"""
    return {
        "check_script": check,
        "fix_script": fix,
        "notes": ["当前为大模型不可用时的通用模板，建议配置大模型后重新生成更贴合报告的脚本"],
        "source": "template",
        "provider": "",
        "model": "",
        "warning": "未调用大模型（未配置或调用失败），已返回通用模板脚本",
    }


async def generate_scripts(db: AsyncSession, report: Report,
                           alert: Alert | None) -> dict[str, Any]:
    """优先调用大模型生成，失败时回退通用模板。"""
    try:
        chain = await get_llm_chain(db)
        resp = await chain.chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "请基于以下分析报告生成脚本：\n\n" + _report_brief(report, alert)},
            ],
            json_mode=True,
            max_tokens=4096,
        )
        try:
            data = parse_structured_json(resp.content)
        except LLMParserError as exc:
            logger.warning("脚本 JSON 解析失败 report=%s: %s", report.id, exc)
            data = {}
        check = str(data.get("check_script") or "").strip()
        fix = str(data.get("fix_script") or "").strip()
        if not check and not fix:
            raise IntegrationError("llm", "大模型未返回有效脚本")
        notes = data.get("notes") or []
        if not isinstance(notes, list):
            notes = [str(notes)]
        return {
            "check_script": check,
            "fix_script": fix,
            "notes": [str(n) for n in notes][:10],
            "source": "llm",
            "provider": resp.provider,
            "model": resp.model,
            "warning": "",
        }
    except (ConfigMissingError, IntegrationError) as exc:
        logger.warning("脚本生成回退模板 report=%s: %s", report.id, exc)
        return _fallback_scripts(report, alert)
