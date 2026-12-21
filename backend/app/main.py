import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.connectors  # noqa: F401 - registers built-in connectors
from app.api.routes import (
    audit,
    connectors,
    dashboard,
    documents,
    evidence,
    imports,
    mock_api,
    sources,
    sync,
    system,
    webhooks,
)
from app.config import Settings, get_settings
from app.database.session import dispose_engine, get_sessionmaker
from app.ingestion.pipeline import PipelineExecutor
from app.scheduler.service import SchedulerService
from app.services.integrity import IntegrityChecker
from app.services.storage import create_storage
from app.services.sync_manager import SyncManager

logger = logging.getLogger("app")


def create_app(
    settings: Settings | None = None,
    *,
    http_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    if not settings.api_token.get_secret_value():
        raise RuntimeError("TINSIGHT_API_TOKEN must be set (see .env.example)")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logging.basicConfig(level=logging.INFO)
        sessionmaker = get_sessionmaker()
        storage = await create_storage(settings)
        http_client = httpx.AsyncClient(
            transport=http_transport,
            timeout=30,
            follow_redirects=False,
            headers={"User-Agent": "T-Insight/0.1"},
        )
        executor = PipelineExecutor(sessionmaker, storage, http_client, settings)
        manager = SyncManager(executor)
        integrity = IntegrityChecker(sessionmaker, storage)
        app.state.storage = storage
        app.state.sync_manager = manager
        app.state.integrity = integrity
        app.state.scheduler = None
        if settings.scheduler_enabled:
            scheduler = SchedulerService(manager, integrity, settings.integrity_check_hour)
            await scheduler.start()
            app.state.scheduler = scheduler
        try:
            yield
        finally:
            if app.state.scheduler:
                app.state.scheduler.shutdown()
            await manager.shutdown()
            await http_client.aclose()
            await dispose_engine()

    app = FastAPI(
        title="T-Insight API",
        version="0.1.0",
        description="Multi-source information aggregation and analysis platform.",
        lifespan=lifespan,
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url=f"{settings.api_prefix}/docs",
        redoc_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    api = APIRouter(prefix=settings.api_prefix)
    for module in (
        system,
        connectors,
        sources,
        sync,
        webhooks,
        imports,
        documents,
        evidence,
        dashboard,
        audit,
    ):
        api.include_router(module.router)
    if settings.enable_mock_api:
        api.include_router(mock_api.router)
    app.include_router(api)
    return app


def get_app() -> FastAPI:
    """Uvicorn factory: `uvicorn app.main:get_app --factory`."""
    return create_app()
