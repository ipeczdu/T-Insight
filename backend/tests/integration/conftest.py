import os
from collections.abc import AsyncIterator, Callable

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.api.routes import mock_api
from app.config import get_settings
from app.database.base import Base
from app.database.session import dispose_engine, get_engine
from app.main import create_app
from tests.integration.fake_telegram import FakeTelegram

if not os.environ.get("TEST_DATABASE_URL"):
    pytest.skip("TEST_DATABASE_URL not set", allow_module_level=True)

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
AUTH = {"Authorization": "Bearer test-token"}
MOCK_BASE = "http://mock.local/api/v1/mock"


def alembic_config() -> Config:
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "migrations"))
    cfg.attributes["skip_logging"] = True
    return cfg


async def _run_alembic(fn: Callable, *args) -> None:
    async with get_engine().begin() as conn:

        def _do(sync_conn):
            cfg = alembic_config()
            cfg.attributes["connection"] = sync_conn
            fn(cfg, *args)

        await conn.run_sync(_do)


@pytest.fixture(scope="session", autouse=True)
async def migrated_db() -> AsyncIterator[None]:
    async with get_engine().begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await _run_alembic(command.upgrade, "head")
    yield
    await dispose_engine()


@pytest.fixture(autouse=True)
async def clean_db(migrated_db) -> AsyncIterator[None]:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with get_engine().begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    mock_api.STORE.reset(120)
    yield


@pytest.fixture
def fake_telegram() -> FakeTelegram:
    return FakeTelegram(token="123:TEST-TOKEN")


@pytest.fixture
async def app(fake_telegram):
    holder: dict = {}

    async def route(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.telegram.org":
            return fake_telegram.handle(request)
        if request.url.host == "mock.local":
            transport = httpx.ASGITransport(app=holder["app"])
            return await transport.handle_async_request(request)
        return httpx.Response(599, json={"error": f"unexpected host {request.url.host}"})

    application = create_app(get_settings(), http_transport=httpx.MockTransport(route))
    holder["app"] = application
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH
    ) as c:
        yield c


async def create_source(client, name, source_type, connector_type, config, **extra) -> dict:
    body = {
        "name": name,
        "source_type": source_type,
        "connector_type": connector_type,
        "authorization_status": extra.pop("authorization_status", "authorized"),
        "config": config,
        **extra,
    }
    r = await client.post("/api/v1/sources", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def create_task(client, source_id, **extra) -> dict:
    body = {
        "source_id": source_id,
        "name": extra.pop("name", "task"),
        "trigger_type": extra.pop("trigger_type", "manual"),
        "interval_seconds": None,
        **extra,
    }
    r = await client.post("/api/v1/sync-tasks", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def run_task(client, task_id, expect: int = 202) -> dict:
    r = await client.post(f"/api/v1/sync-tasks/{task_id}/run?wait=true")
    assert r.status_code == expect, r.text
    return r.json()
