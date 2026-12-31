import asyncio

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.api.v1 import assets as api


async def check_groups():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for model in (api.CIType, api.CIModelGroup, api.CIModelMembership):
            await conn.run_sync(model.__table__.create)
    session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        db.add(api.CIType(code="db"))
        await db.commit()
        await api.add_group(api.GroupInput(name=" A ", position=5), db)
        await api.add_group(api.GroupInput(name="B"), db)
        await api.edit_group(2, api.GroupInput(name="C", position=2), db)
        await api.move_model(1, api.MembershipInput(group_id=1), db)
    async with session() as db:
        result = await api.model_groups(db)
        assert [g.name for g in result["groups"]] == ["C", "A"]
        assert result["membership"] == {1: 1}
        for action, status in [(api.delete_group(1, db), 409),
                               (api.add_group(api.GroupInput(name="A"), db), 409),
                               (api.move_model(1, api.MembershipInput(group_id=88), db), 404)]:
            try:
                await action
            except HTTPException as exc:
                assert exc.status_code == status
                await db.rollback()
            else:
                raise AssertionError("expected rejection")
        await api.move_model(1, api.MembershipInput(group_id=2), db)
        await api.delete_group(1, db)
        assert (await api.model_groups(db))["membership"] == {1: 2}
        await api.move_model(1, api.MembershipInput(group_id=None), db)
        assert not (await api.model_groups(db))["membership"]
    await engine.dispose()


def test_model_groups():
    asyncio.run(check_groups())


if __name__ == "__main__":
    test_model_groups()
