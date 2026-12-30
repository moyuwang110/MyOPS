"""飞书仅显示与事件关联的历史采样，不使用主机当前值。"""
import asyncio
import math
import re

from app.services.zabbix_service import get_zabbix_client


def usable(value, alert):
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    if text in ("", "-", "无", "暂无", "N/A", "UNKNOWN", "*UNKNOWN*", alert.title, alert.severity):
        return ""
    if re.search(r"\{(?:ITEM|EVENT|HOST|TRIGGER)\.|\{\$|(?i:password|token|secret|authorization)\s*[:=]", text):
        return ""
    return text


async def sample(client, item, clock, window=300):
    if item["value_type"] not in ("0", "3"):
        return None
    rows = await client.call("history.get", dict(
        history=int(item["value_type"]), itemids=[item["itemid"]],
        time_from=clock-window, time_till=clock, sortfield="clock",
        sortorder="DESC", limit=1, output=["clock", "value"]))
    if not rows:
        return None
    value = float(rows[0]["value"])
    return value if math.isfinite(value) else None


async def measurement(client, alert, event):
    triggers = await client.call("trigger.get", dict(
        triggerids=[event["objectid"]], output=["triggerid"],
        selectItems=["itemid","hostid","key_","value_type","units","name"]))
    if len(triggers) != 1:
        return ""
    items = triggers[0]["items"]
    if not items or any(i["hostid"] != alert.host_id for i in items):
        return ""
    clock = int(event["clock"])
    keys = {i["key_"]: i for i in items}
    name = event.get("name") or alert.title
    result = ""
    if len(items) == 1:
        item = items[0]
        value = await sample(client, item, clock)
        if value is None:
            return ""
        key = item["key_"]
        if key == "zabbix[host,agent,available]":
            state = {0:"不可用", 1:"可用", 2:"状态未知"}.get(value)
            return "告警时 Agent " + state if state else ""
        label = item["name"]
        if key in ("vm.memory.util", "vm.memory.size[pused]", "vm.memory.utilization"):
            label = "内存使用率"
        unit = item["units"]
        if unit in ("uptime","unixtime") or "{" in label:
            return ""
        number = f"{value:.2f}" if unit == "%" else f"{value:.6g}"
        result = f"{label} {number}{unit}"
    elif len(items) == 2 and "system.uptime" in keys:
        for key, item in keys.items():
            if key.startswith("service.info[") and key.endswith(",state]"):
                value = await sample(client, item, clock)
                states = {0:"运行中",1:"正在启动",2:"正在停止",3:"已暂停",4:"正在恢复",5:"正在暂停",6:"已停止",7:"状态未知",255:"不存在"}
                return "告警时服务" + states[value] if value in states else ""
    elif "per CPU load over" in name and {"system.cpu.load[all,avg1]", "system.cpu.num"} <= keys.keys():
        load = await sample(client, keys["system.cpu.load[all,avg1]"], clock)
        count = await sample(client, keys["system.cpu.num"], clock, window=86400)
        if load is not None and count and count > 0:
            result = f"每核 1 分钟平均负载 {load/count:.3g}"
    if not result:
        return ""
    threshold = re.search(r"(?:\(|per CPU load )(>=|<=|>|<|over )\s*(\d+(?:\.\d+)?%?)\s+for\s+(\d+[smhd])\)", name)
    if threshold:
        op, limit, period = threshold.groups()
        period = period[:-1] + {"s":"秒","m":"分钟","h":"小时","d":"天"}[period[-1]]
        result += f"；触发条件：{'>' if op == 'over ' else op}{limit} 持续 {period}"
    return "告警时采样：" + result


async def detail_for(db, alert, report):
    opdata = ""
    if alert.source == "zabbix" and str(alert.event_id).isdigit():
        try:
            client = await get_zabbix_client(db)
            async with asyncio.timeout(3):
                events = await client.call("event.get", dict(
                    eventids=[alert.event_id], output=["eventid","objectid","clock","name","opdata"]))
                if len(events) == 1 and events[0]["eventid"] == alert.event_id:
                    event = events[0]
                    opdata = usable(event.get("opdata"), alert)
                    measured = await measurement(client, alert, event)
                    if measured:
                        return measured
        except Exception:
            # 数据源暂时不可用时仍须投递告警。
            pass
    if opdata:
        return opdata
    for evidence in (report.result or {}).get("evidence") or []:
        if isinstance(evidence, dict):
            summary = usable(evidence.get("summary"), alert)
            if summary:
                return "分析摘要：" + summary
    return usable(alert.detail_text, alert)
