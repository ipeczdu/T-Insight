"""Unified data pipeline (doc section 5.1):

    Connector.fetch -> validate -> normalize -> governance -> deduplicate/store -> review queue

Every run is recorded in sync_runs. Each page is committed together with the task cursor,
so an interrupted run resumes from the last stored page (doc section 5.5).
"""

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.connectors import BaseConnector, ConnectorContext, ConnectorError, build_connector
from app.database.base import utcnow
from app.ingestion.governance import apply_governance
from app.ingestion.store import StoreOutcome, store_document
from app.models import SourceRegistry, SyncRun, SyncTask
from app.schemas.document import RawRecord
from app.schemas.enums import AuthorizationStatus, SyncStatus, SyncTrigger
from app.services.storage import ObjectStorage

logger = logging.getLogger(__name__)

MAX_LOG_ENTRIES = 200
COLLECTABLE = {AuthorizationStatus.AUTHORIZED, AuthorizationStatus.NOT_REQUIRED}


class SyncNotAllowed(Exception):
    """Source disabled or not authorized."""


class SyncAlreadyRunning(Exception):
    pass


@dataclass
class PageStats:
    fetched: int = 0
    inserted: int = 0
    updated: int = 0
    duplicate: int = 0
    failed: int = 0
    last_external_id: str | None = None
    log: list[dict[str, Any]] = field(default_factory=list)


def _log(run: SyncRun, level: str, message: str, **extra: Any) -> None:
    entries = list(run.log or [])
    if len(entries) >= MAX_LOG_ENTRIES:
        if entries[-1].get("message") != "log truncated":
            entries.append(
                {"at": utcnow().isoformat(), "level": "warning", "message": "log truncated"}
            )
    else:
        entries.append({"at": utcnow().isoformat(), "level": level, "message": message, **extra})
    run.log = entries


def _merge_cursor(
    current: dict[str, Any] | None, new: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Keep the highest numeric value per key (e.g. Telegram last_update_id)."""
    if new is None:
        return current
    merged = dict(current or {})
    for key, value in new.items():
        old = merged.get(key)
        if isinstance(old, int | float) and isinstance(value, int | float):
            merged[key] = max(old, value)
        else:
            merged[key] = value
    return merged


class PipelineExecutor:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        storage: ObjectStorage,
        http_client: httpx.AsyncClient,
        settings: Settings,
    ):
        self.sessionmaker = sessionmaker
        self.storage = storage
        self.http_client = http_client
        self.settings = settings

    # -- run lifecycle ---------------------------------------------------------------------
    async def create_run(
        self,
        task_id: uuid.UUID,
        trigger: SyncTrigger,
        *,
        retry_of: SyncRun | None = None,
        params: dict[str, Any] | None = None,
        exclusive: bool = True,
    ) -> SyncRun:
        """Create a 'running' run row. Raises SyncAlreadyRunning / SyncNotAllowed / LookupError.

        exclusive=False (webhooks) skips the one-running-run-per-task rule: pushed updates
        are independent, and storage is idempotent.
        """
        async with self.sessionmaker() as session:
            task = (
                await session.execute(
                    select(SyncTask).where(SyncTask.id == task_id).with_for_update(of=SyncTask)
                )
            ).scalar_one_or_none()
            if task is None:
                raise LookupError("sync task not found")
            source = await session.get(SourceRegistry, task.source_id)
            assert source is not None
            if not source.enabled:
                raise SyncNotAllowed("source is disabled")
            if source.authorization_status not in COLLECTABLE:
                raise SyncNotAllowed(
                    f"source authorization_status is {source.authorization_status.value}"
                )
            running = (
                await session.execute(
                    select(SyncRun.id).where(
                        SyncRun.task_id == task_id, SyncRun.status == SyncStatus.RUNNING
                    )
                )
            ).first()
            if running is not None and exclusive:
                raise SyncAlreadyRunning(f"task already has a running run {running[0]}")
            run = SyncRun(
                id=uuid.uuid4(),
                task_id=task.id,
                source_id=task.source_id,
                status=SyncStatus.RUNNING,
                trigger=trigger,
                attempt=(retry_of.attempt + 1) if retry_of else 1,
                retry_of=retry_of.id if retry_of else None,
                started_at=utcnow(),
                checkpoint_before=task.last_checkpoint,
                params=params if params is not None else (retry_of.params if retry_of else None),
                log=[],
            )
            session.add(run)
            task.last_run_at = run.started_at
            task.last_sync_status = SyncStatus.RUNNING
            await session.commit()
            return run

    def _context(self, source: SourceRegistry, task: SyncTask, run: SyncRun) -> ConnectorContext:
        runtime = dict(run.params or {})
        runtime.setdefault("watch_root", self.settings.import_watch_root)
        return ConnectorContext(
            source_id=source.id,
            source_type=source.source_type,
            config=(source.config.config if source.config else {}),
            checkpoint=task.last_checkpoint,
            http_client=self.http_client,
            storage=self.storage,
            runtime=runtime,
        )

    async def _load(self, session: AsyncSession, run_id: uuid.UUID):
        run = await session.get(SyncRun, run_id, populate_existing=True)
        assert run is not None
        task = await session.get(SyncTask, run.task_id, populate_existing=True)
        source = await session.get(SourceRegistry, run.source_id)
        assert task is not None and source is not None
        return run, task, source

    async def execute_run(self, run_id: uuid.UUID) -> SyncRun:
        """Fetch pages until exhausted or max_pages_per_run; commit cursor per page."""
        async with self.sessionmaker() as session:
            run, task, source = await self._load(session, run_id)
            connector: BaseConnector | None = None
            has_more = False
            try:
                connector = build_connector(source.connector_type, self._context(source, task, run))
                await connector.connect()
                while run.pages_processed < task.max_pages_per_run:
                    batch = await connector.fetch()
                    for note in batch.notes:
                        _log(run, "info", note)
                    stats = await self._process_records(session, connector, run, batch.records)
                    cursor = await connector.checkpoint()
                    self._apply_page(run, task, stats, cursor)
                    await session.commit()
                    has_more = batch.has_more
                    if not has_more:
                        break
                for f in getattr(connector, "skipped_files", []):
                    _log(run, "info", f"skipped already imported file {f}")
                if has_more:
                    _log(
                        run, "info", "max_pages_per_run reached; remaining data continues next run"
                    )
                status = SyncStatus.SUCCESS if run.failed_count == 0 else SyncStatus.PARTIAL_SUCCESS
                await self._finish(session, run, task, status)
            except Exception as exc:  # noqa: BLE001 - every failure must be recorded on the run
                await session.rollback()
                run, task, source = await self._load(session, run_id)
                transient = isinstance(exc, ConnectorError) and exc.transient
                message = (
                    str(exc) if isinstance(exc, ConnectorError) else f"{type(exc).__name__}: {exc}"
                )
                if not isinstance(exc, ConnectorError):
                    logger.exception("sync run %s crashed", run_id)
                run.error_message = message[:2000]
                _log(run, "error", message[:2000], transient=transient)
                status = SyncStatus.PARTIAL_SUCCESS if run.pages_processed else SyncStatus.FAILED
                await self._finish(session, run, task, status)
            finally:
                if connector is not None:
                    await connector.close()
            return run

    async def execute_records(
        self,
        task_id: uuid.UUID,
        trigger: SyncTrigger,
        records: list[RawRecord],
        cursor: dict[str, Any] | None = None,
        exclusive: bool = True,
    ) -> SyncRun:
        """Push path (webhooks): process already-received records as one run."""
        run = await self.create_run(task_id, trigger, exclusive=exclusive)
        async with self.sessionmaker() as session:
            run, task, source = await self._load(session, run.id)
            try:
                connector = build_connector(source.connector_type, self._context(source, task, run))
                stats = await self._process_records(session, connector, run, records)
                # Lock the task row so concurrent webhook runs never move the cursor backwards.
                await session.execute(
                    select(SyncTask)
                    .where(SyncTask.id == task.id)
                    .with_for_update(of=SyncTask)
                    .execution_options(populate_existing=True)
                )
                self._apply_page(run, task, stats, _merge_cursor(task.last_checkpoint, cursor))
                status = SyncStatus.SUCCESS if run.failed_count == 0 else SyncStatus.PARTIAL_SUCCESS
                await self._finish(session, run, task, status)
            except Exception as exc:
                await session.rollback()
                run, task, source = await self._load(session, run.id)
                logger.exception("webhook ingestion failed for run %s", run.id)
                run.error_message = f"{type(exc).__name__}: {exc}"[:2000]
                await self._finish(session, run, task, SyncStatus.FAILED)
                raise
            return run

    # -- stages ----------------------------------------------------------------------------
    async def _process_records(
        self,
        session: AsyncSession,
        connector: BaseConnector,
        run: SyncRun,
        records: Iterable[RawRecord],
    ) -> PageStats:
        stats = PageStats()
        mask = bool(getattr(connector.config, "mask_pii", False))
        for record in records:
            stats.fetched += 1
            result = await connector.validate(record)
            if not result.ok:
                stats.failed += 1
                stats.log.append(
                    {
                        "level": "warning",
                        "message": "validation failed",
                        "external_id": record.external_id,
                        "errors": result.errors[:5],
                    }
                )
                continue
            try:
                doc = await connector.normalize(record)
            except Exception as exc:  # noqa: BLE001 - one bad record must not stop the page
                stats.failed += 1
                stats.log.append(
                    {
                        "level": "warning",
                        "message": f"normalize failed: {type(exc).__name__}: {exc}",
                        "external_id": record.external_id,
                    }
                )
                continue
            doc = apply_governance(doc, mask=mask)
            outcome, _ = await store_document(session, run_id=run.id, record=record, doc=doc)
            if outcome is StoreOutcome.INSERTED:
                stats.inserted += 1
            elif outcome is StoreOutcome.UPDATED:
                stats.updated += 1
            else:
                stats.duplicate += 1
            stats.last_external_id = record.external_id
        return stats

    def _apply_page(
        self, run: SyncRun, task: SyncTask, stats: PageStats, cursor: dict[str, Any] | None
    ) -> None:
        run.pages_processed += 1
        run.fetched_count += stats.fetched
        run.inserted_count += stats.inserted
        run.updated_count += stats.updated
        run.duplicate_count += stats.duplicate
        run.failed_count += stats.failed
        run.checkpoint_after = cursor
        for entry in stats.log:
            _log(run, entry.pop("level"), entry.pop("message"), **entry)
        task.last_checkpoint = cursor
        if stats.last_external_id:
            task.last_external_id = stats.last_external_id[:255]

    async def _finish(
        self, session: AsyncSession, run: SyncRun, task: SyncTask, status: SyncStatus
    ) -> None:
        run.status = status
        run.finished_at = utcnow()
        task.last_sync_status = status
        if status in (SyncStatus.SUCCESS, SyncStatus.PARTIAL_SUCCESS) and not run.error_message:
            task.last_success_time = run.finished_at
        _log(
            run,
            "info",
            f"run finished: {status.value}",
            fetched=run.fetched_count,
            inserted=run.inserted_count,
            updated=run.updated_count,
            duplicate=run.duplicate_count,
            failed=run.failed_count,
        )
        await session.commit()
