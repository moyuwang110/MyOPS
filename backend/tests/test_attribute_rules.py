import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.models.asset import CIAttribute, CIChangeLog, CIInstance, CIType
from app.services import asset_service as service
from app.core.exceptions import BizError


async def exercise():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (CIType, CIAttribute, CIInstance, CIChangeLog):
            await conn.run_sync(model.__table__.create)
    session = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with session() as db:
        db.add(CIType(code="test", name="设备"))
        await db.commit()
        for name, options in [
            ("zone", dict(data_type="enum", enum_options=[" A ", "B", "A"], unique_group="位置")),
            ("slot", dict(data_type="number", unique_group="位置", sort_order=0)),
            ("enabled_flag", dict(data_type="bool")),
            ("serial", dict(unique_flag=True)),
        ]:
            await service.create_attribute(db, 1, dict(name=name, required=True, group_name="基础", **options))
        defs = await service.list_attributes(db, 1)
        assert defs[0]["name"] == "slot" and defs[1]["enum_options"] == ["A", "B"]
        attrs = dict(zone="A", slot=0, enabled_flag=False, serial="s1")

        async def add(name, values):
            return await service.create_instance(db, dict(type_code="test", name=name, attributes=values))

        await add("one", attrs)
        for values in [dict(attrs, zone="X"), dict(attrs, zone=""), dict(attrs, serial="s2"), dict(attrs, slot=1)]:
            try:
                await add("two", values)
            except BizError:
                await db.rollback()
            else:
                raise AssertionError(values)
        rows = [dict(attrs, name="two", zone="B", serial="s2"),
                dict(attrs, name="three", zone="B", serial="s3"),
                dict(attrs, name="four", zone="X"),
                dict(attrs, name="five", serial=""),
                dict(attrs, name="six", slot=2),
                dict(attrs, name="one", zone="B", serial="s1")]
        result = await service.import_instances(db, "test", rows)
        assert result["created"] == 1 and result["skipped"] == 5, result
        db.expire_all()
        saved = {r.identity_key: r.attributes for r in await db.scalars(select(CIInstance))}
        assert saved == {"one": attrs, "two": dict(attrs, zone="B", serial="s2")}, saved
        await service.ensure_builtin_types(db, include_retired=True)
        field = await db.scalar(select(CIAttribute).where(CIAttribute.name=="db_type"))
        await service.update_attribute(db, field.id, dict(required=False, enum_options=["custom"]))
        await service.ensure_builtin_types(db, include_retired=True)
        await db.refresh(field)
        assert not field.required and field.enum_options == ["custom"]
    await engine.dispose()


def test_attribute_rules():
    asyncio.run(exercise())


if __name__ == "__main__":
    test_attribute_rules()
