import uuid

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import ManagerDep, PrincipalDep, SessionDep
from app.connectors import (
    ConnectorConfigError,
    ConnectorContext,
    ConnectorError,
    build_connector,
    get_connector_class,
)
from app.database.base import utcnow
from app.models import ConnectorConfig, NormalizedDocument, SourceRegistry, SyncTask
from app.schemas.source import (
    ConnectorConfigIn,
    ConnectorConfigOut,
    HealthOut,
    SourceCreate,
    SourceListItem,
    SourceOut,
    SourceUpdate,
)
from app.services.audit import record_audit

router = APIRouter(prefix="/sources", tags=["sources"])


def _validate_config(connector_type: str, source_type, config: dict) -> dict:
    try:
        cls = get_connector_class(connector_type)
    except ConnectorConfigError as exc:
        raise HTTPException(422, str(exc)) from exc
    if cls.source_type != source_type:
        raise HTTPException(
            422,
            f"connector {connector_type} requires source_type {cls.source_type.value}",
        )
    try:
        return cls.config_model.model_validate(config).model_dump(mode="json")
    except Exception as exc:  # pydantic ValidationError
        raise HTTPException(422, f"invalid config: {exc}") from exc


async def _get_source(session, source_id: uuid.UUID) -> SourceRegistry:
    source = await session.get(SourceRegistry, source_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "source not found")
    return source


@router.get("", response_model=list[SourceListItem])
async def list_sources(session: SessionDep, _: PrincipalDep) -> list[SourceListItem]:
    sources = (
        await session.execute(select(SourceRegistry).order_by(SourceRegistry.name))
    ).scalars()
    counts = dict(
        (
            await session.execute(
                select(NormalizedDocument.source_id, func.count()).group_by(
                    NormalizedDocument.source_id
                )
            )
        ).all()
    )
    tasks: dict[uuid.UUID, SyncTask] = {}
    for t in (await session.execute(select(SyncTask).order_by(SyncTask.created_at))).scalars():
        tasks.setdefault(t.source_id, t)
    out = []
    for s in sources:
        t = tasks.get(s.id)
        item = SourceListItem.model_validate(s)
        item.document_count = counts.get(s.id, 0)
        if t:
            item.sync_frequency_seconds = t.interval_seconds
            item.last_sync_time = t.last_run_at
            item.sync_status = t.last_sync_status
        out.append(item)
    return out


@router.post("", response_model=SourceOut, status_code=status.HTTP_201_CREATED)
async def create_source(body: SourceCreate, session: SessionDep, principal: PrincipalDep):
    config = _validate_config(body.connector_type, body.source_type, body.config)
    source = SourceRegistry(**body.model_dump(exclude={"config"}))
    source.config = ConnectorConfig(config=config)
    session.add(source)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "source name already exists") from exc
    record_audit(
        session,
        principal,
        "source.create",
        "source",
        source.id,
        {"name": source.name, "connector_type": source.connector_type},
    )
    await session.commit()
    return source


@router.get("/{source_id}", response_model=SourceOut)
async def get_source(source_id: uuid.UUID, session: SessionDep, _: PrincipalDep):
    return await _get_source(session, source_id)


@router.patch("/{source_id}", response_model=SourceOut)
async def update_source(
    source_id: uuid.UUID, body: SourceUpdate, session: SessionDep, principal: PrincipalDep
):
    source = await _get_source(session, source_id)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(source, key, value)
    record_audit(
        session,
        principal,
        "source.update",
        "source",
        source.id,
        {k: str(v) for k, v in changes.items()},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "source name already exists") from exc
    await session.refresh(source)
    return source


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(
    source_id: uuid.UUID, request: Request, session: SessionDep, principal: PrincipalDep
):
    """Deletes the source and, by cascade, its tasks, runs and documents. Prefer disabling."""
    source = await _get_source(session, source_id)
    task_ids = (
        (await session.execute(select(SyncTask.id).where(SyncTask.source_id == source_id)))
        .scalars()
        .all()
    )
    record_audit(session, principal, "source.delete", "source", source.id, {"name": source.name})
    await session.delete(source)
    await session.commit()
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler:
        for tid in task_ids:
            scheduler.remove_task_job(tid)


@router.get("/{source_id}/config", response_model=ConnectorConfigOut)
async def get_config(source_id: uuid.UUID, session: SessionDep, _: PrincipalDep):
    source = await _get_source(session, source_id)
    if source.config is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no connector config")
    return source.config


@router.put("/{source_id}/config", response_model=ConnectorConfigOut)
async def put_config(
    source_id: uuid.UUID, body: ConnectorConfigIn, session: SessionDep, principal: PrincipalDep
):
    source = await _get_source(session, source_id)
    config = _validate_config(source.connector_type, source.source_type, body.config)
    if source.config is None:
        source.config = ConnectorConfig(config=config)
    else:
        source.config.config = config
        source.config.version += 1
    record_audit(
        session,
        principal,
        "source.config_update",
        "source",
        source.id,
        {"version": source.config.version},
    )
    await session.commit()
    await session.refresh(source.config)
    return source.config


@router.post("/{source_id}/health", response_model=HealthOut)
async def health_check(
    source_id: uuid.UUID, session: SessionDep, manager: ManagerDep, _: PrincipalDep
):
    source = await _get_source(session, source_id)
    task = (
        await session.execute(select(SyncTask).where(SyncTask.source_id == source_id).limit(1))
    ).scalar_one_or_none()
    ex = manager.executor
    ctx = ConnectorContext(
        source_id=source.id,
        source_type=source.source_type,
        config=source.config.config if source.config else {},
        checkpoint=task.last_checkpoint if task else None,
        http_client=ex.http_client,
        storage=ex.storage,
        runtime={"watch_root": ex.settings.import_watch_root},
    )
    try:
        connector = build_connector(source.connector_type, ctx)
        result = await connector.health_check()
    except ConnectorError as exc:
        return HealthOut(ok=False, detail=str(exc), checked_at=utcnow())
    return HealthOut(
        ok=result.ok, detail=result.detail, checked_at=result.checked_at, extra=result.extra
    )
