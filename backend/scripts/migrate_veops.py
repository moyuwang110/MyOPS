"""VEOPS configuration migration. Preview by default. Never imports instances."""
import argparse
import asyncio
from collections import defaultdict, Counter
import json
from pathlib import Path

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import AsyncSessionLocal
from app.models.asset import (CIType, CIAttribute, CIChangeLog, CIModelGroup,
                              CIModelMembership, CIRelationType)
from app.services.asset_audit import audit_flush

TABLES = (CIType, CIModelGroup, CIAttribute, CIModelMembership, CIRelationType, CIChangeLog)


def plan(data):
    warnings = []
    def index(key):
        return {row["id"]: row for row in data[key]}
    groups, attrs, verbs = map(index, ("groups", "attrs", "verbs"))
    valid = {i: t for i,t in index("types").items()
             if t["name"].lower().split("_")[0] != "ipam"}
    members = {r["type_id"]:r for r in data["members"]}
    sections = index("sections")
    layout = {}
    for item in data["items"]:
        section = sections.get(item["group_id"])
        if section:
            layout[section["type_id"],item["attr_id"]] = (section["name"],item["order"])
    choices = defaultdict(list)
    for key in ("texts","integers","floats"):
        for row in data[key]:
            val = str(row["value"]).strip()
            if val and val not in choices[row["attr_id"]]:
                choices[row["attr_id"]].append(val)
    direct, parents = defaultdict(dict), defaultdict(list)
    for row in data["links"]:
        direct[row["type_id"]][row["attr_id"]] = row
    for row in data["inheritance"]:
        if row["parent_id"] in valid:
            parents[row["child_id"]].append(row["parent_id"])

    def fields(tid, seen):
        if tid in seen:
            raise ValueError("模型继承存在环路")
        result = {}
        for parent in parents[tid]:
            result.update(fields(parent,seen | {tid}))
        result.update(direct[tid])
        return result

    constraints = {}
    for n,row in enumerate(data["constraints"]):
        ids = row["attr_ids"]
        for aid in ids:
            key = (row["type_id"],aid)
            if key in constraints:
                raise ValueError("同一字段存在多条唯一约束，需人工确认")
            constraints[key] = "single" if len(ids)==1 else f"ve_unique_{n}"
    models = {}
    for tid,t in valid.items():
        code = "ve_" + t["name"].lower()
        if len(code)>32 or any(m["type"]["code"]==code for m in models.values()):
            raise ValueError("模型编码重复或过长 "+code)
        group = groups.get(members.get(tid,{}).get("group_id"))
        identity = attrs[t["unique_id"]]["name"]
        model = dict(code=code,name=t["alias"] or t["name"],identity_attr=identity,
                     enabled=bool(t["enabled"]), sort_order=members.get(tid,t).get("order") or 0,
                     remark=f"VEOPS CIType #{tid}")
        if len(identity)>32 or len(model["name"])>64:
            raise ValueError("模型名称或身份字段超长 "+code)
        definitions = {}
        for aid,link in fields(tid,set()).items():
            if aid not in attrs:
                warnings.append(f"{code} 排除敏感或缺失字段 #{aid}")
                continue
            a = attrs[aid]
            name = a["name"]
            if name in definitions or len(name)>64:
                raise ValueError(f"{code} 属性重名或过长 {name}")
            kind = {"0":"number","1":"number","3":"date","4":"date","6":"json","7":"bool"}.get(str(a["value_type"]),"string")
            options = choices[aid] if a["is_choice"] else []
            if a["is_bool"]:
                kind = "bool"
            if options:
                kind = "enum"
            elif a["is_choice"]:
                warnings.append(f"{code}.{name} 无静态枚举，保留基础类型")
            if a["is_list"] or a["is_reference"] or a["is_computed"]:
                kind = "json" if a["is_list"] else "string"
                options = []
                warnings.append(f"{code}.{name} 列表或引用转为 {kind}，需复核")
            section,pos = layout.get((tid,aid),layout.get((link["type_id"],aid),("",link["order"])))
            constraint = constraints.get((tid,aid),"")
            definitions[name] = dict(name=name,alias=a["alias"] or name, data_type=kind,
                required=bool(link["is_required"] or aid==t["unique_id"]),
                unique_flag=bool(a["is_unique"] or constraint=="single" or aid==t["unique_id"]),
                unique_group="" if constraint=="single" else constraint,group_name=section,
                sort_order=pos or 0, enum_options=options, searchable=bool(a["is_index"]),
                show_in_list=bool(link["default_show"]),owner="manual",configured=True)
        if identity not in definitions:
            raise ValueError("缺少身份字段 "+code)
        models[tid] = {"type":model,"attributes":definitions,"group":group}
    relations = []
    for r in data["relations"]:
        src,dst = r["parent_id"],r["child_id"]
        if src not in models or dst not in models:
            warnings.append(f"跳过范围外关系 #{r['id']}")
            continue
        if r["parent_attr_ids"] or r["child_attr_ids"]:
            warnings.append(f"关系 #{r['id']} 只迁移定义，不启用属性自动关联")
        relations.append((src,dst,dict(code=f"ve_rel_{r['id']}",name=verbs[r["relation_type_id"]]["name"],
            cardinality={"0":"1:N","1":"1:1","2":"N:N"}[str(r["constraint"])])))
    return models, relations, warnings


async def migrate(db, data, apply=False):
    models, relations, warnings = plan(data)
    counts, conflicts = Counter(), []
    session = db.sync_session
    session.info["cmdb_actor"] = "system:veops-import"
    event.listen(session,"after_flush",audit_flush)

    async def ensure(cls, key, values):
        obj = await db.scalar(select(cls).filter_by(**key))
        if obj is None:
            obj = cls(**values)
            db.add(obj)
            await db.flush()
            counts[cls.__tablename__] += 1
        else:
            diff = [k for k,v in values.items() if getattr(obj,k)!=v]
            if diff:
                conflicts.append(dict(table=cls.__tablename__,key=key,fields=diff))
        return obj

    try:
        mapped = {}
        existing = list(await db.scalars(select(CIType)))
        aliases = Counter(m["type"]["name"] for m in models.values())
        for tid,item in models.items():
            t = item["type"]
            if aliases[t["name"]] > 1 or any(x.name == t["name"] and x.code != t["code"] for x in existing):
                suffix = " (" + t["code"] + ")"
                t["name"] = t["name"][:64-len(suffix)] + suffix
                warnings.append("同名模型改用 " + t["name"])
            if any(x.name == t["name"] and x.code != t["code"] for x in existing):
                conflicts.append(dict(table="ci_types",key=t["code"],fields=["name"]))
            model = await ensure(CIType,{"code":t["code"]},t)
            mapped[tid] = model.id
            g = item["group"]
            if g:
                group = await ensure(CIModelGroup,{"name":g["name"]},dict(name=g["name"],position=g["order"] or 0))
                await ensure(CIModelMembership,{"type_id":model.id},dict(type_id=model.id,group_id=group.id))
            for name,attr in item["attributes"].items():
                key = dict(type_id=model.id,name=name)
                await ensure(CIAttribute,key,dict(attr,type_id=model.id))
        for src,dst,r in relations:
            await ensure(CIRelationType,{"code":r["code"]},dict(r,src_type=mapped[src],dst_type=mapped[dst]))
        if apply and not conflicts:
            await db.commit()
        else:
            await db.rollback()
        return dict(created=dict(counts),conflicts=conflicts,warnings=warnings,
                    committed=apply and not conflicts)
    finally:
        event.remove(session,"after_flush",audit_flush)
        session.info.pop("cmdb_actor",None)


async def main(args):
    data = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
    models, relations, warnings = plan(data)
    if args.catalog:
        print(json.dumps(dict(models=models,relations=relations,warnings=warnings),ensure_ascii=False,indent=2))
        return
    if args.rehearse:
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            for model in TABLES:
                await conn.run_sync(model.__table__.create)
        factory = async_sessionmaker(engine,expire_on_commit=False)
        async with factory() as db:
            if args.seed_target:
                async with AsyncSessionLocal() as source:
                    rows = (await source.execute(select(CIType.code,CIType.name))).all()
                db.add_all([CIType(code=code,name=name) for code,name in rows])
                await db.commit()
            preview = await migrate(db,data)
            first = await migrate(db,data,True)
            second = await migrate(db,data,True)
            assert preview["created"] == first["created"] and first["committed"]
            assert not second["created"] and second["committed"]
            if not first["created"]:
                raise ValueError("未生成任何配置")
            target = await db.scalar(select(CIType).filter_by(code=next(iter(models.values()))["type"]["code"]))
            target.name = "本地修改"
            await db.commit()
            changed = dict(data, groups=list(data["groups"]), members=list(data["members"]))
            changed["groups"].append({"id":-1,"name":"rollback-probe","order":1})
            changed["members"].append({"type_id":next(iter(models)),"group_id":-1,"order":0})
            rejected = await migrate(db,changed,True)
            assert rejected["conflicts"] and not rejected["committed"]
            assert not await db.scalar(select(CIModelGroup).filter_by(name="rollback-probe"))
            assert await db.scalar(select(CIType).filter_by(name="本地修改"))
            print("conflict rollback: OK")
            print(json.dumps(first,ensure_ascii=False))
            print("repeat: 0")
        await engine.dispose()
        return
    async with AsyncSessionLocal() as db:
        report = await migrate(db,data,args.apply)
        print(json.dumps(report,ensure_ascii=False,indent=2))
        if report["conflicts"]:
            raise SystemExit(2)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file")
    parser.add_argument("--seed-target",action="store_true",help="Seed rehearsal with target model names only")
    mode = parser.add_mutually_exclusive_group()
    for flag in ("catalog","rehearse","apply"):
        mode.add_argument("--"+flag,action="store_true")
    asyncio.run(main(parser.parse_args()))
