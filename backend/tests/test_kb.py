"""统一知识库：来源整合、多维搜索、相似事件匹配、审核与版本管理。"""
from __future__ import annotations

import pytest

from app.models.kb import KB_STATUS_APPROVED, KB_STATUS_DRAFT
from app.services import alert_service, kb_service


def _problem(event_id: str, host: str = "app-01", title: str = "CPU 使用率过高") -> dict:
    return {
        "event_id": event_id,
        "objectid": f"trig-{event_id}",
        "name": title,
        "severity": "4",
        "clock": 1700000000,
        "hosts": [{"host": host, "host_id": "1001"}],
    }


async def _make_alert(db_session, event_id: str = "evt-kb1", host: str = "app-01",
                      title: str = "CPU 使用率过高", review_note: str = ""):
    parsed = alert_service.problem_to_parsed(_problem(event_id, host, title), host_ip="10.0.0.1")
    alert, _ = await alert_service.ingest_alert(db_session, parsed, {})
    if review_note:
        alert.review_note = review_note
        alert.reviewed_by = "zhang"
        await db_session.commit()
    return alert


# ---------- 来源整合 ----------


@pytest.mark.asyncio
async def test_sync_reviews_extracts_knowledge(db_session):
    await _make_alert(db_session, "evt-kb-r1", review_note="根因：代码死循环打满 CPU；处理：回滚版本后恢复")
    result = await kb_service.sync_reviews(db_session)
    assert result["created"] >= 1

    items = (await kb_service.search(db_session, keyword="CPU", status=""))["items"]
    assert items, "复盘知识应可被关键词搜索到"
    top = items[0]
    assert top["source_type"] == "review"
    assert top["host"] == "app-01"
    assert "回滚" in (top["content"] or {}).get("outcome", "")


@pytest.mark.asyncio
async def test_sync_runbooks_and_pattern(db_session):
    # runbook 全量收录
    r = await kb_service.sync_runbooks(db_session)
    assert r["created"] == 4

    # 同一（主机，标题）出现 3 次 → 沉淀模式
    for i in range(3):
        await _make_alert(db_session, f"evt-kb-p{i}", host="db-02", title="磁盘空间不足")
    r2 = await kb_service.sync_patterns(db_session)
    assert r2["created"] == 1

    items = (await kb_service.search(db_session, keyword="磁盘", source_type="pattern"))["items"]
    assert items and "反复出现" in items[0]["title"]
    assert (items[0]["content"] or {}).get("occurrence_count") == 3

    # 重复同步不重复创建
    r3 = await kb_service.sync_patterns(db_session)
    assert r3["created"] == 0 and r3["updated"] == 1


@pytest.mark.asyncio
async def test_sync_ai_reports(db_session):
    from app.services import report_service
    alert = await _make_alert(db_session, "evt-kb-ai1")
    result = {
        "root_causes": [{"cause": "日志清理任务未配置", "confidence": "高", "reason": "磁盘持续增长"}],
        "evidence": [],
        "impact": "根分区将写满",
        "remediation": ["配置 logrotate", "清理旧日志"],
        "prevention": ["加磁盘水位告警"],
    }
    await report_service.upsert_report(db_session, alert.id, result, {}, {}, {"alert": {}}, {})
    r = await kb_service.sync_ai_reports(db_session)
    assert r["created"] == 1
    items = (await kb_service.search(db_session, keyword="logrotate"))["items"]
    assert items, "AI 报告处置步骤应可被搜索"
    assert items[0]["source_type"] == "ai_report"


# ---------- 多维搜索与评分 ----------


@pytest.mark.asyncio
async def test_search_multi_dimension_and_ranking(db_session):
    await kb_service.sync_runbooks(db_session)
    await _make_alert(db_session, "evt-kb-s1", host="app-01", title="CPU 使用率过高",
                      review_note="根因：慢查询堆积；处理：杀掉慢 SQL 并加索引")
    await kb_service.sync_reviews(db_session)
    await kb_service.review_item(db_session, 1, "approve", "admin")

    # 主机维度
    items = (await kb_service.search(db_session, host="app-01"))["items"]
    assert any(it["host"] == "app-01" for it in items)
    # 业务系统/服务维度（service 默认取告警主机名）
    items = (await kb_service.search(db_session, service="app-01"))["items"]
    assert items
    # 错误特征维度（review 条目的错误特征取自告警标题）
    items = (await kb_service.search(db_session, error_signature="CPU 使用率过高"))["items"]
    assert items
    # 无结果场景
    items = (await kb_service.search(db_session, keyword="完全不存在的关键词xyz"))["items"]
    assert items == []


@pytest.mark.asyncio
async def test_match_for_alert_scoring_and_status_filter(db_session):
    await kb_service.sync_runbooks(db_session)
    await _make_alert(db_session, "evt-kb-m1", host="app-01", title="CPU 使用率过高",
                      review_note="根因：死循环；处理：kill 进程")
    await kb_service.sync_reviews(db_session)

    # 未审核（draft）：参与匹配但降权展示
    alert = await _make_alert(db_session, "evt-kb-m2", host="app-01", title="CPU 使用率过高")
    matches = await kb_service.match_for_alert(db_session, alert)
    assert matches, "应匹配到同主机同标题的历史事件"
    assert matches[0]["host"] == "app-01"
    assert matches[0]["similarity"] > 0
    assert any(m["source_type"] == "review" for m in matches)

    # 审核通过后相似度应保持（approved 不降权）
    review_id = next(m["kb_id"] for m in matches if m["source_type"] == "review")
    await kb_service.review_item(db_session, review_id, "approve", "admin")
    matches2 = await kb_service.match_for_alert(db_session, alert)
    approved = next(m for m in matches2 if m["kb_id"] == review_id)
    draft = next((m for m in matches2 if m["status"] == KB_STATUS_DRAFT), None)
    if draft:
        assert approved["similarity"] >= draft["similarity"]

    # 归档后不再参与匹配
    await kb_service.review_item(db_session, review_id, "archive", "admin")
    matches3 = await kb_service.match_for_alert(db_session, alert)
    assert all(m["kb_id"] != review_id for m in matches3)

    # 命中统计累加
    item = await kb_service.get_item(db_session, review_id)
    assert item.match_count >= 1 and item.last_matched_at is not None


# ---------- 审核 / 编辑 / 版本 ----------


@pytest.mark.asyncio
async def test_manual_create_update_review_versions(db_session):
    item = await kb_service.create_item(db_session, {
        "title": "Nginx 502 应急处理",
        "symptom": "502 bad gateway 上游超时",
        "host": "gw-01",
        "service": "接入网关",
        "error_signature": "502",
        "content": {"resolution_steps": ["检查 upstream", "重启 nginx"]},
    }, operator="admin")
    assert item.status == KB_STATUS_DRAFT and item.version == 1

    # 编辑 → 版本 +1 + 快照
    updated = await kb_service.update_item(
        db_session, item.id,
        {"content": {"resolution_steps": ["检查 upstream", "重启 nginx", "回切 DNS"]}},
        operator="wang", change_note="补充回切步骤")
    assert updated.version == 2 and updated.updated_by == "wang"

    versions = await kb_service.version_history(db_session, item.id)
    assert [v["version"] for v in versions] == [2, 1]
    assert versions[1]["operator"] == "admin"

    # 审核流转：approve → archive
    approved = await kb_service.review_item(db_session, item.id, "approve", "admin")
    assert approved.status == KB_STATUS_APPROVED and approved.approved_by == "admin"
    archived = await kb_service.review_item(db_session, item.id, "archive", "admin")
    assert archived.status == "archived"


@pytest.mark.asyncio
async def test_kb_api_flow(auth_headers, client):
    # 手动创建
    resp = await client.post("/api/v1/kb", json={
        "title": "数据库连接池耗尽",
        "symptom": "connection pool exhausted 拒绝连接",
        "host": "db-09", "service": "订单服务",
        "error_signature": "pool exhausted",
        "content": {"resolution_steps": ["扩容连接池", "排查泄漏"]},
    }, headers=auth_headers)
    assert resp.status_code == 200
    kb_id = resp.json()["id"]

    # 搜索
    resp = await client.get("/api/v1/kb", params={"keyword": "连接池"}, headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1 and data["items"][0]["id"] == kb_id

    # 详情含版本
    resp = await client.get(f"/api/v1/kb/{kb_id}", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["versions"]

    # 审核
    resp = await client.post(f"/api/v1/kb/{kb_id}/review", json={"action": "approve"},
                             headers=auth_headers)
    assert resp.status_code == 200 and resp.json()["status"] == KB_STATUS_APPROVED

    # 编辑
    resp = await client.put(f"/api/v1/kb/{kb_id}",
                            json={"symptom": "连接池耗尽 拒绝连接", "change_note": "补充症状"},
                            headers=auth_headers)
    assert resp.status_code == 200 and resp.json()["version"] == 2

    # 同步来源
    resp = await client.post("/api/v1/kb/sync", json={"sources": ["runbook"]},
                             headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["runbook"]["created"] >= 1

    # 统计
    resp = await client.get("/api/v1/kb/stats", headers=auth_headers)
    assert resp.status_code == 200 and resp.json()["total"] >= 5


@pytest.mark.asyncio
async def test_alert_kb_match_api(auth_headers, client, db_session):
    await _make_alert(db_session, "evt-kb-api1", host="app-01", title="CPU 使用率过高",
                      review_note="根因：死循环；处理：kill 进程")
    await kb_service.sync_reviews(db_session)
    resp = await client.get("/api/v1/alerts/evt-kb-api1/kb-match", headers=auth_headers)
    assert resp.status_code == 200
    matches = resp.json()["matches"]
    assert matches and matches[0]["source_type"] == "review"


async def test_batch_delete(client, auth_headers):
    url = "/api/v1/kb"
    ids = []
    for i in range(2):
        r = await client.post(url, json={"title":f"批量删除样例{i}"}, headers=auth_headers)
        ids.append(r.json()["id"])
    r = await client.post(url+"/batch-delete",json={"ids":[ids[0],99999999]},headers=auth_headers)
    assert r.status_code == 409
    r = await client.post(url+"/batch-delete",json={"ids":ids},headers=auth_headers)
    assert r.json()["deleted"] == 2
    assert (await client.get(url+"/"+str(ids[0]),headers=auth_headers)).status_code == 404
    r = await client.get(url,params={"keyword":"批量删除样例"},headers=auth_headers)
    assert r.json()["total"] == 0
