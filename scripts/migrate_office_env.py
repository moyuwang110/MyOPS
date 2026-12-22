"""办公环境资产迁移：从 OneOps CMDB 导入办公环境资产，物理删除运行环境资产并完善关系。

用法：
    python scripts/migrate_office_env.py --dry-run     # 只统计，不写库（默认）
    python scripts/migrate_office_env.py --execute     # 实际执行

口径：
- 导入范围：CMDB 的 oa_vserver（办公网虚拟机）、OA_MSSQL、OA_Mysql、OA_ORAClE、
  OA_network（办公网公网映射），以及 env=办公环境的物理机 server。
- 删除范围：MyOPS 中 environment=prod 的资产及其关系（物理删除）。
- 去重：优先按身份键 oneops:<CMDB类型>:<唯一值>；其次按同类型下名称（忽略大小写）；
  再按 IP（服务器/数据库按主 IP，端口映射按 公网IP+公网端口+内网IP+内网端口 四元组）。
- 关系：导入完成后按 IP 推断 端口映射→服务器（connected_to）、数据库→服务器（runs_on），
  主 IP 支持空格分隔的多 IP。
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import delete, or_, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.timeutil import utcnow  # noqa: E402
from app.models.asset import CIInstance, CIRelation, CIType  # noqa: E402
from app.models.config import IntegrationConfig  # noqa: E402
from app.services.config_service import decrypt_settings  # noqa: E402

# CMDB 类型 → (MyOPS 类型, 唯一键字段, 环境)
CMDB_TYPES: dict[str, tuple[str, str]] = {
    "server": ("server", "server_name"),
    "oa_vserver": ("server", "vserver_name"),
    "OA_MSSQL": ("database", "db_name"),
    "OA_Mysql": ("database", "db_name"),
    "OA_ORAClE": ("database", "db_name"),
    "OA_network": ("port_mapping", "self_ID"),
}

_WS = re.compile(r"[\s,;，；]+")


def split_ips(value: Any) -> list[str]:
    """数据库主 IP 可能是 "ip1 ip2"，统一拆成列表。"""
    if not value:
        return []
    if isinstance(value, list):
        parts = [str(v) for v in value]
    else:
        parts = _WS.split(str(value))
    return [p.strip() for p in parts if p.strip()]


def first(value: Any) -> str:
    if isinstance(value, list):
        return str(value[0]).strip() if value else ""
    return str(value or "").strip()


def pick(*values: Any) -> str:
    for v in values:
        s = first(v)
        if s:
            return s
    return ""


def status_of(raw: str) -> str:
    s = (raw or "").strip()
    if s in ("在线", "运行", "正常"):
        return "in_use"
    if s in ("下线", "停用", "已下线"):
        return "idle"
    if s in ("维修", "维护"):
        return "maintenance"
    return "in_use"


def build_record(ci_type: str, item: dict[str, Any]) -> dict[str, Any] | None:
    """把 CMDB 记录转换为 MyOPS 资产字段；无法识别的返回 None。"""
    meta = CMDB_TYPES.get(ci_type)
    if not meta:
        return None
    my_type, unique_key = meta
    if ci_type == "server":
        name = pick(item.get("server_name"))
        if not name:
            return None
        attrs = {
            "hostname": name,
            "primary_ip": first(split_ips(item.get("private_ip"))),
            "os": pick(item.get("os_version")),
            "cpu_cores": item.get("cpu_count"),
            "memory_gb": item.get("ram_size"),
            "manufacturer": pick(item.get("manufacturer")),
            "device_spec": pick(item.get("device_spec")),
            "sn": pick(item.get("sn")),
            "rack": pick(item.get("rack")),
            "idc": pick(item.get("server_room")),
            "ilo_ip": pick(item.get("ilo_ip")),
            "env": pick(item.get("env")),
            "oneops_type": "server",
        }
        owner = pick(item.get("op_duty"), item.get("rd_duty"))
        biz = pick(item.get("bu"))
    elif ci_type == "oa_vserver":
        name = pick(item.get("vserver_name"))
        if not name:
            return None
        attrs = {
            "hostname": pick(item.get("DNS"), name),
            "primary_ip": pick(item.get("vserver_ip")),
            "os": pick(item.get("os_version")),
            "cpu_cores": item.get("cpu_count"),
            "memory_gb": item.get("ram_size"),
            "disk_gb": first(item.get("vdisk")),
            "department": pick(item.get("department")),
            "remark": pick(item.get("remark")),
            "oneops_type": "oa_vserver",
        }
        owner = pick(item.get("leader"))
        biz = pick(item.get("department"))
    elif ci_type in ("OA_MSSQL", "OA_Mysql", "OA_ORAClE"):
        name = pick(item.get("db_name"))
        if not name:
            return None
        db_type = {"OA_MSSQL": "MSSQL", "OA_Mysql": "MySQL", "OA_ORAClE": "Oracle"}[ci_type]
        attrs = {
            "instance_name": pick(item.get("instance_name"), name),
            "db_type": db_type,
            "version": pick(item.get("db_version")),
            "port": item.get("db_port"),
            "primary_ip": pick(item.get("db_ip")),
            "cluster_role": pick(item.get("cluster_role")),
            "charset": pick(item.get("charset")),
            "remark": pick(item.get("remark")),
            "oneops_type": ci_type,
        }
        owner = pick(item.get("op_duty"))
        biz = ""
    else:  # OA_network
        self_id = pick(item.get("self_ID"))
        if not self_id:
            return None
        name = self_id
        attrs = {
            "self_ID": self_id,
            "Dst_IP": pick(item.get("Dst_IP")),
            "internet_port": pick(item.get("internet_port")),
            "vserver_ip": pick(item.get("vserver_ip")),
            "Intranet_port": pick(item.get("Intranet_port")),
            "Memo": pick(item.get("Memo")),
            "domain_name": pick(item.get("domain_name")),
            "oneops_type": "OA_network",
        }
        owner = ""
        biz = ""

    unique_val = pick(item.get(unique_key), name)
    return {
        "cmdb_type": ci_type,
        "type_code": my_type,
        "identity_key": f"oneops:{ci_type}:{unique_val}",
        "name": name,
        "status": status_of(item.get("status")),
        "owner": owner,
        "business_system": biz,
        "attributes": {k: v for k, v in attrs.items() if v not in (None, "", [], {})},
    }


async def cmdb_collect(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """登录 CMDB，按类型分页拉取办公环境 CI（按 _id 去重）。"""
    base = (settings.get("base_url") or "").rstrip("/")
    records: dict[int, dict[str, Any]] = {}
    async with httpx.AsyncClient(base_url=base, timeout=60) as client:
        login = await client.post("/api/v1/acl/login", json={
            "username": settings.get("username"), "password": settings.get("password")})
        login.raise_for_status()
        client.headers["Access-Token"] = login.json()["token"]
        types = {t["name"]: t for t in (await client.get("/api/v0.1/ci_types")).json()["ci_types"]}
        for ci_type, (_my_type, unique_key) in CMDB_TYPES.items():
            t = types.get(ci_type)
            if not t:
                print(f"  ! CMDB 中不存在类型 {ci_type}，跳过")
                continue
            page, seen, total = 1, 0, None
            while page <= 60:
                payload = {"page": page, "page_size": 100, "q": f"{unique_key}:*"}
                data = (await client.post("/api/v0.1/ci/search", json=payload)).json()
                items = data.get("result") or []
                if total is None:
                    total = int(data.get("numfound") or 0)
                if not items:
                    break
                for it in items:
                    if it.get("ci_type") != ci_type:
                        continue
                    if ci_type == "server" and (it.get("env") or "").strip() != "办公环境":
                        continue
                    records[int(it["_id"])] = it
                    seen += 1
                if len(items) < 100 or seen >= total:
                    break
                page += 1
            print(f"  - {ci_type}: 拉取 {sum(1 for r in records.values() if r.get('ci_type') == ci_type)} 条")
    return list(records.values())


async def link_domains(db) -> int:
    """域名按公网 IP 关联到公网端口映射，便于从域名追到内网资产。"""
    type_ids = {t.code: t.id for t in (await db.execute(select(CIType))).scalars().all()}
    dom_tid, pm_tid = type_ids.get("domain"), type_ids.get("port_mapping")
    if not dom_tid or not pm_tid:
        return 0
    doms = (await db.execute(select(CIInstance).where(
        CIInstance.type_id == dom_tid, CIInstance.is_deleted.is_(False)))).scalars().all()
    pms = (await db.execute(select(CIInstance).where(
        CIInstance.type_id == pm_tid, CIInstance.is_deleted.is_(False)))).scalars().all()
    pm_by_ip: dict[str, list[int]] = {}
    for p in pms:
        for ip in split_ips((p.attributes or {}).get("Dst_IP")):
            pm_by_ip.setdefault(ip, []).append(p.id)
    existing = {(r.src_id, r.dst_id, r.relation_type)
                for r in (await db.execute(select(CIRelation))).scalars().all()}
    added = 0
    for d in doms:
        for ip in split_ips((d.attributes or {}).get("Dst_IP")):
            for pm_id in pm_by_ip.get(ip, []):
                key = (d.id, pm_id, "connected_to")
                if key in existing:
                    continue
                db.add(CIRelation(
                    src_id=d.id, dst_id=pm_id, relation_type="connected_to",
                    confidence=0.7, source="inferred",
                    remark="按公网 IP 匹配域名与端口映射",
                ))
                existing.add(key)
                added += 1
    await db.flush()
    return added


async def main(execute: bool, purge_apps: bool = False) -> None:
    async with AsyncSessionLocal() as db:
        cfg = (await db.execute(
            select(IntegrationConfig).where(IntegrationConfig.type == "cmdb")
        )).scalars().first()
        if cfg is None:
            raise SystemExit("未找到 CMDB 集成配置")
        settings = decrypt_settings(cfg)
        print(f"CMDB: {settings.get('base_url')}")

        print("1) 物理删除运行环境资产")
        prod_ids = [r[0] for r in (await db.execute(
            select(CIInstance.id).where(CIInstance.environment == "prod")
        )).all()]
        print(f"   运行环境资产：{len(prod_ids)} 条")
        rel_deleted = 0
        if prod_ids:
            rel_deleted = (await db.execute(
                delete(CIRelation).where(or_(
                    CIRelation.src_id.in_(prod_ids), CIRelation.dst_id.in_(prod_ids)))
            )).rowcount or 0
            await db.execute(delete(CIInstance).where(CIInstance.id.in_(prod_ids)))
        await db.flush()
        print(f"   已删除资产 {len(prod_ids)} 条、关系 {rel_deleted} 条")

        if purge_apps:
            app_ids = [r[0] for r in (await db.execute(
                select(CIInstance.id).join(CIType, CIType.id == CIInstance.type_id)
                .where(CIType.code == "app")
            )).all()]
            app_rel = 0
            if app_ids:
                app_rel = (await db.execute(
                    delete(CIRelation).where(or_(
                        CIRelation.src_id.in_(app_ids), CIRelation.dst_id.in_(app_ids)))
                )).rowcount or 0
                await db.execute(delete(CIInstance).where(CIInstance.id.in_(app_ids)))
            await db.flush()
            print(f"   已删除应用资产 {len(app_ids)} 条、关系 {app_rel} 条")

        print("2) 拉取 CMDB 办公环境数据")
        raw_items = await cmdb_collect(settings)

        types = {t.code: t for t in (await db.execute(select(CIType))).scalars().all()}
        records = []
        for item in raw_items:
            rec = build_record(item.get("ci_type") or "", item)
            if rec:
                records.append(rec)
        print(f"   有效记录：{len(records)} 条")

        # 去重只在非运行环境资产中进行（运行环境已在上一步物理删除）
        existing = (await db.execute(
            select(CIInstance).where(CIInstance.is_deleted.is_(False),
                                     CIInstance.environment != "prod")
        )).scalars().all()
        by_identity = {ci.identity_key: ci for ci in existing if ci.identity_key}
        by_name: dict[tuple[int, str], list[CIInstance]] = {}
        for ci in existing:
            by_name.setdefault((ci.type_id, (ci.name or "").strip().lower()), []).append(ci)

        def ip_keys(ci: CIInstance) -> set[str]:
            attrs = ci.attributes or {}
            out = set(split_ips(attrs.get("primary_ip")))
            if ci.name:
                out.add(ci.name.strip())
            return out

        from collections import Counter
        stat: Counter = Counter()
        samples: list[tuple[str, str, str, str]] = []
        for rec in records:
            t = types.get(rec["type_code"])
            if t is None:
                continue
            ci = by_identity.get(rec["identity_key"])
            match_way = "identity" if ci else ""
            if ci is None:
                same_name = by_name.get((t.id, rec["name"].strip().lower())) or []
                if same_name:
                    ci = sorted(same_name, key=lambda x: x.id)[0]
                    match_way = "name"
            if ci is None:
                rec_ips = set(split_ips(rec["attributes"].get("primary_ip")))
                if rec["type_code"] in ("server", "database") and rec_ips:
                    for cand in existing:
                        if cand.type_id != t.id:
                            continue
                        if rec_ips & ip_keys(cand):
                            ci = cand
                            match_way = "ip"
                            break
            if ci is not None:
                changed = False
                if not ci.name and rec["name"]:
                    ci.name = rec["name"]
                    changed = True
                attrs = dict(ci.attributes or {})
                for k, v in rec["attributes"].items():
                    if attrs.get(k) != v:
                        attrs[k] = v
                        changed = True
                if changed:
                    ci.attributes = attrs
                if ci.environment != "office":
                    ci.environment = "office"
                    changed = True
                if rec["owner"] and not ci.owner:
                    ci.owner = rec["owner"]
                    changed = True
                if rec["business_system"] and not ci.business_system:
                    ci.business_system = rec["business_system"]
                    changed = True
                if changed:
                    ci.last_synced_at = utcnow()
                    ci.sync_source = "cmdb"
                stat[(rec["cmdb_type"], "更新-" + match_way)] += 1
                if match_way in ("name", "ip") and len(samples) < 8:
                    samples.append((rec["cmdb_type"], rec["name"], ci.name,
                                    ci.attributes.get("primary_ip", "")))
                continue
            ci = CIInstance(
                type_id=t.id,
                name=rec["name"],
                identity_key=rec["identity_key"],
                status=rec["status"],
                source="import",
                environment="office",
                owner=rec["owner"],
                business_system=rec["business_system"],
                attributes=rec["attributes"],
                last_synced_at=utcnow(),
                sync_source="cmdb",
            )
            db.add(ci)
            existing.append(ci)
            by_identity[ci.identity_key] = ci
            by_name.setdefault((t.id, rec["name"].strip().lower()), []).append(ci)
            stat[(rec["cmdb_type"], "新增")] += 1

        await db.flush()
        print("   导入结果：")
        for (cmdb_type, action), n in sorted(stat.items()):
            print(f"     {cmdb_type:<12} {action:<12} {n}")
        if samples:
            print("   名称/IP 命中去重样例（CMDB 名称 → 已有资产名称 / 主 IP）：")
            for s in samples:
                print(f"     {s[0]} {s[1]} → {s[2]} / {s[3]}")

        print("3) 完善关系拓扑")
        if not execute:
            await db.rollback()
            print("   [dry-run] 已回滚，未写入数据库；加 --execute 执行导入、删除与关系推断")
            return
        from app.services.asset_sync_service import infer_relations
        added = await infer_relations(db)
        domain_added = await link_domains(db)
        await db.commit()
        print(f"   新增关系 {added} 条（IP 推断）、{domain_added} 条（域名→公网映射），已提交")

        # 结果核对
        total = (await db.execute(select(CIInstance).where(CIInstance.is_deleted.is_(False)))).scalars().all()
        from collections import Counter
        env_cnt = Counter(ci.environment or "(空)" for ci in total)
        type_cnt = Counter(ci.type_id for ci in total)
        rel_cnt = len((await db.execute(select(CIRelation))).scalars().all())
        print("\n4) 结果核对")
        print(f"   资产总数 {len(total)}，环境分布 {dict(env_cnt)}，关系总数 {rel_cnt}")
        for tid, n in sorted(type_cnt.items(), key=lambda x: -x[1]):
            print(f"   - {types_by_id(types, tid)}: {n}")


def types_by_id(types: dict[str, CIType], tid: int) -> str:
    for code, t in types.items():
        if t.id == tid:
            return code
    return str(tid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true", help="实际写入数据库")
    parser.add_argument("--dry-run", action="store_true", help="只统计不写库（默认行为）")
    parser.add_argument("--purge-apps", action="store_true",
                        help="同时物理删除应用类型资产（CMDB 运行网应用模块）")
    args = parser.parse_args()
    asyncio.run(main(args.execute, args.purge_apps))
