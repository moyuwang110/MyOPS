"""飞书自定义机器人：加签 + interactive 卡片。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

from app.integrations.notify.base import NotifyChannel
from app.integrations.notify.render import severity_color


DEFAULT_TITLE = "【{ip}:{status}】"
DEFAULT_BODY = "告警信息：{alert}\n时间：{time}\n详情：{detail}\n修复建议：{fix}"
FIELDS = {"ip", "status", "alert", "time", "detail", "fix", "severity", "host"}


def templates(conf):
    from app.core.exceptions import BizError
    values = []
    for name, default, limit in (("card_title", DEFAULT_TITLE, 80), ("card_body", DEFAULT_BODY, 500)):
        value = conf.get(name) or default
        if not isinstance(value, str) or len(value) > limit or (name == "card_title" and "\n" in value):
            raise BizError("飞书模板格式或长度不正确")
        remaining = re.sub(r"\{(?:" + "|".join(FIELDS) + r")\}", "", value)
        if "{" in remaining or "}" in remaining:
            raise BizError("飞书模板包含不支持的变量，请检查花括号")
        values.append(value.strip() or default)
    return values


def compact(value, limit):
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit-1] + "…"


def render_card(view, conf):
    title, body = templates(conf)
    restored = view.get("status") == "resolved"
    when = view.get("recovery_time") if restored else view.get("time")
    if when:
        try:
            dt = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
            if dt.tzinfo:
                when = dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    alert = view.get("title") or "监控告警"
    detail = (view.get("message") or "").removeprefix(alert).lstrip(" —")
    detail = compact(view.get("detail", detail), 120)
    if detail in (alert, view.get("severity")):
        detail = ""
    if not detail:
        lines = []
        for line in body.splitlines():
            if "{detail}" in line:
                if not re.search(r"\{\w+\}", line.replace("{detail}", "")):
                    continue
                line = re.sub(r"(?:告警详情|详情)?\s*[:：]?\s*\{detail\}", "", line)
            lines.append(line)
        body = "\n".join(lines).strip() or "{alert}"
    fixes = []
    for line in view.get("remediation") or []:
        step = compact(line, 500)
        if not step or step.startswith("排查方向："):
            continue
        if len(step) > 72:
            step = re.split(r"[。！？；]", step, maxsplit=1)[0]
        if 0 < len(step) <= 72 and step not in fixes:
            fixes.append(step)
        if len(fixes) == 2:
            break
    fix = "；".join(fixes) or "先核对触发指标与同期日志，确认原因后再处置。"
    if restored:
        fix = "确认指标持续正常，关注是否复发。"
    fields = dict(ip=compact(view.get("host_ip") or view.get("host") or "未知主机", 64),
                  host=compact(view.get("host"), 64), status="已恢复" if restored else "出现故障",
                  alert=compact(alert, 100), time=compact(when or "时间未知", 32),
                  detail=detail,
                  severity=compact(view.get("severity"), 16), fix=fix)
    def fill(pattern):
        return re.sub(r"\{(\w+)\}", lambda m: fields[m[1]], pattern)
    return compact(fill(title), 120), fill(body)[:900]


class FeishuChannel(NotifyChannel):
    platform = "feishu"
    max_length = 28000

    def _signed_url(self) -> str:
        if not self.secret:
            return self.webhook_url
        timestamp = str(int(time.time()))
        string_to_sign = f"{timestamp}\n{self.secret}"
        digest = hmac.new(string_to_sign.encode("utf-8"),
                          digestmod=hashlib.sha256).digest()
        sign = quote_plus(base64.b64encode(digest).decode("utf-8"))
        sep = "&" if "?" in self.webhook_url else "?"
        return f"{self.webhook_url}{sep}timestamp={timestamp}&sign={sign}"

    def __init__(self, conf: dict):
        super().__init__(conf)
        self.conf = conf

    def _card(self, view: dict) -> dict:
        header_text, content = render_card(view, self.conf)
        color = severity_color(view.get("severity", ""))
        elements = [{"tag": "div", "text": {"tag": "plain_text", "content": content}}]
        return {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": header_text[:120]},
                    "template": "green" if view.get("status") == "resolved" else color,
                },
                "elements": elements,
            },
        }

    async def send_report(self, view: dict) -> None:
        await self._post(self._card(view))

    async def send_test(self) -> None:
        payload = {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": "MYOPS 通知测试"},
                    "template": "blue",
                },
                "elements": [{
                    "tag": "div",
                    "text": {"tag": "lark_md",
                             "content": "**连接成功**\nMYOPS 飞书机器人配置正确。"},
                }],
            },
        }
        await self._post(payload)
