"""日志分析模板测试：Nginx / Linux / Windows 三类模板与扩展接入。"""
from __future__ import annotations

import pytest

from app.services import log_analysis_service as svc
from app.services import log_analyzers
from app.services.log_analyzers import nginx as nginx_analyzer

NGINX_LINE = (
    '221.224.206.242 - - [22/Dec/2026:08:51:33 +0800] '
    '"GET /mt/index.html?x=1 HTTP/1.1" 200 53431 '
    '"http://oa.ecidh.com:8010/x.css" '
    '"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"'
)


def test_nginx_parse_line():
    parsed = nginx_analyzer.parse_line(NGINX_LINE)
    assert parsed["ip"] == "221.224.206.242"
    assert parsed["url"] == "/mt/index.html"
    assert parsed["status"] == "200"
    assert parsed["bytes"] == "53431"


def _nginx_rows() -> list[dict]:
    return [
        {"ts": 1000, "level": "信息", "host": "web01",
         "message": '1.1.1.1 - - [22/Dec/2026:00:00:01 +0800] "GET /a HTTP/1.1" 200 100 "-" "Mozilla/5.0 (Windows NT 10.0) Chrome/120.0"'},
        {"ts": 1060, "level": "信息", "host": "web01",
         "message": '2.2.2.2 - - [22/Dec/2026:00:00:02 +0800] "POST /b HTTP/1.1" 500 10 "http://ref.example/a" "curl/8.0"'},
        {"ts": 1120, "level": "信息", "host": "web02",
         "message": '1.1.1.1 - - [22/Dec/2026:00:00:03 +0800] "GET /a HTTP/1.1" 404 0 "-" "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1"'},
    ]


@pytest.mark.asyncio
async def test_nginx_template(monkeypatch):
    async def fake_fetch(*args, **kwargs):
        return _nginx_rows()

    monkeypatch.setattr(svc, "_fetch", fake_fetch)
    result = await svc.analyze(None, "openobserve", "nginx", [], 900, 1200)

    assert result["template"] == "nginx"
    assert result["summary"]["total"] == 3
    assert result["summary"]["errors"] == 1
    assert result["summary"]["abnormal"] == 2
    labels = [c["label"] for c in result["cards"]]
    assert "总请求数" in labels and "异常请求（4xx/5xx）" in labels
    titles = [s["title"] for s in result["sections"]]
    assert "请求趋势（总量 / 4xx / 5xx）" in titles
    assert "高频访问地址 TOP10（含异常次数）" in titles
    assert "客户端 IP TOP10（含异常次数）" in titles
    url_section = next(s for s in result["sections"] if s["title"].startswith("高频访问地址"))
    assert url_section["data"][0]["name"] == "/a"
    ip_section = next(s for s in result["sections"] if s["title"].startswith("客户端 IP"))
    assert {i["name"] for i in ip_section["data"]} == {"1.1.1.1", "2.2.2.2"}
    table = next(s for s in result["sections"] if s["type"] == "table")
    assert len(table["rows"]) == 2
    assert table["columns"][0]["prop"] == "time"


def _linux_rows() -> list[dict]:
    return [
        {"ts": 1000, "level": "错误", "host": "pd-06", "message": "connection refused 192.168.1.5",
         "raw": {"body__comm": "mysqld", "body__hostname": "pd-06"}},
        {"ts": 1060, "level": "错误", "host": "pd-06", "message": "connection refused 192.168.1.7",
         "raw": {"body__comm": "mysqld"}},
        {"ts": 1120, "level": "警告", "host": "web01", "message": "disk usage high",
         "raw": {"body__comm": "systemd"}},
        {"ts": 1180, "level": "信息", "host": "web01", "message": "started",
         "raw": {"body__comm": "cron"}},
    ]


@pytest.mark.asyncio
async def test_linux_template(monkeypatch):
    async def fake_fetch(*args, **kwargs):
        return _linux_rows()

    monkeypatch.setattr(svc, "_fetch", fake_fetch)
    result = await svc.analyze(None, "openobserve", "linux", [], 900, 1200)

    assert result["template"] == "linux"
    assert result["summary"]["errors"] == 2
    assert result["summary"]["warnings"] == 1
    titles = [s["title"] for s in result["sections"]]
    assert "报错最多的服务 TOP10（错误+警告）" in titles
    assert "错误日志聚类 TOP10" in titles
    unit_section = next(s for s in result["sections"] if s["title"].startswith("报错最多的服务"))
    assert unit_section["data"][0]["name"] == "mysqld"
    assert unit_section["data"][0]["errors"] == 2
    cluster = next(s for s in result["sections"] if s["title"].startswith("错误日志聚类"))
    # 两条错误消息只有 IP 不同，归一化后应聚为一类
    assert cluster["data"][0]["value"] == 2
    table = next(s for s in result["sections"] if s["type"] == "table")
    assert {r["unit"] for r in table["rows"]} == {"mysqld"}


def _windows_rows() -> list[dict]:
    return [
        {"ts": 1000, "level": "错误", "host": "BDC", "message": "会话设置失败",
         "raw": {"body_event_id_id": "5723", "body_channel": "System"}},
        {"ts": 1060, "level": "错误", "host": "BDC", "message": "复制失败",
         "raw": {"body_event_id_id": "1864", "body_channel": "Application"}},
        {"ts": 1120, "level": "信息", "host": "APP01", "message": "服务启动",
         "raw": {"body_event_id_id": "7036", "body_channel": "System"}},
    ]


@pytest.mark.asyncio
async def test_windows_template(monkeypatch):
    async def fake_fetch(*args, **kwargs):
        return _windows_rows()

    monkeypatch.setattr(svc, "_fetch", fake_fetch)
    result = await svc.analyze(None, "openobserve", "windows", [], 900, 1200)

    assert result["template"] == "windows"
    assert result["summary"]["errors"] == 2
    titles = [s["title"] for s in result["sections"]]
    assert "异常事件 ID TOP10（错误+警告）" in titles
    assert "事件通道分布" in titles
    id_section = next(s for s in result["sections"] if s["title"].startswith("异常事件 ID"))
    assert {i["name"] for i in id_section["data"]} == {"5723", "1864"}
    channel = next(s for s in result["sections"] if s["title"] == "事件通道分布")
    assert {i["name"] for i in channel["data"]} == {"System", "Application"}
    table = next(s for s in result["sections"] if s["type"] == "table")
    assert table["rows"][0]["event_id"] in {"5723", "1864"}


@pytest.mark.asyncio
async def test_extension_registration(monkeypatch):
    """新增日志类型只需实现分析函数并注册，无需改核心。"""

    @log_analyzers.register("sqlserver-test")
    def _sqlserver(rows, ctx):
        return {"template": "sqlserver-test", "title": "SQLServer 日志分析",
                "cards": [{"label": "总条数", "value": len(rows), "color": "primary"}],
                "sections": [{"type": "table", "title": "明细", "span": 24,
                              "columns": [{"prop": "message", "label": "内容"}],
                              "rows": [{"message": r["message"]} for r in rows]}]}

    async def fake_fetch(*args, **kwargs):
        return [{"ts": 1000, "level": "错误", "host": "db01", "message": "deadlock"}]

    monkeypatch.setattr(svc, "_fetch", fake_fetch)
    result = await svc.analyze(None, "openobserve", "sqlserver-test", [], 900, 1200)
    assert result["template"] == "sqlserver-test"
    assert result["cards"][0]["label"] == "总条数"
    assert log_analyzers.get_analyzer("SQLSERVER-TEST") is not None


def test_csv_export_generic():
    result = {
        "title": "Nginx 访问日志分析", "stream": "nginx",
        "cards": [{"label": "总请求数", "value": "3"}],
        "sections": [
            {"type": "line", "title": "请求趋势", "x": ["10:00"], "series": [
                {"name": "请求数", "data": [3]}]},
            {"type": "pie", "title": "状态码分布", "data": [{"name": "200", "value": 3}]},
            {"type": "table", "title": "异常请求明细",
             "columns": [{"prop": "url", "label": "URL"}], "rows": [{"url": "/a"}]},
        ],
    }
    text = svc.to_csv(result)
    assert text.startswith("\ufeff")
    assert "Nginx 访问日志分析" in text
    assert "请求趋势" in text and "状态码分布" in text
    assert "/a" in text


@pytest.mark.asyncio
async def test_analysis_api(client, auth_headers, monkeypatch):
    async def fake(*args, **kwargs):
        return {"template": "nginx", "title": "Nginx 访问日志分析", "stream": "nginx",
                "total": 1, "truncated": False,
                "cards": [{"label": "总请求数", "value": "1"}], "sections": [],
                "summary": {"total": 1, "errors": 0, "abnormal": 0, "error_rate": 0.0,
                            "unique_ips": 0, "unique_urls": 0}}

    monkeypatch.setattr(svc, "analyze", fake)
    resp = await client.get("/api/v1/logs/analysis?stream=nginx", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["template"] == "nginx"

    resp = await client.get("/api/v1/logs/analysis/export?stream=nginx", headers=auth_headers)
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert "Nginx 访问日志分析" in resp.text
