from alembic import command
from sqlalchemy import inspect

from app.database.base import Base
from app.database.session import get_engine
from tests.integration.conftest import _run_alembic


async def test_upgrade_creates_all_model_tables_and_downgrade_roundtrips():
    async with get_engine().connect() as conn:
        tables = set(await conn.run_sync(lambda c: inspect(c).get_table_names()))
    assert set(Base.metadata.tables) <= tables

    await _run_alembic(command.downgrade, "base")
    async with get_engine().connect() as conn:
        left = set(await conn.run_sync(lambda c: inspect(c).get_table_names()))
    assert left <= {"alembic_version"}
    await _run_alembic(command.upgrade, "head")


async def test_models_match_migrations():
    """Autogenerate against the migrated DB must find nothing to change."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    async with get_engine().connect() as conn:
        diff = await conn.run_sync(
            lambda c: compare_metadata(
                MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata
            )
        )
    assert diff == []
