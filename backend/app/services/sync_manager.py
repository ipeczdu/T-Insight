"""Starts runs (in the background or inline), handles retries and stale-run recovery."""

import asyncio
import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from app.database.base import utcnow
from app.ingestion.pipeline import PipelineExecutor
from app.models import SyncRun, SyncTask
from app.schemas.enums import SyncStatus, SyncTrigger

logger = logging.getLogger(__name__)

RETRYABLE = {SyncStatus.FAILED, SyncStatus.PARTIAL_SUCCESS}


class SyncManager:
    def __init__(self, executor: PipelineExecutor):
        self.executor = executor
        self.scheduler = None  # set by SchedulerService when enabled
        self._background: set[asyncio.Task] = set()

    async def start(
        self,
        task_id: uuid.UUID,
        trigger: SyncTrigger,
        *,
        wait: bool = False,
        retry_of: SyncRun | None = None,
        params: dict[str, Any] | None = None,
    ) -> SyncRun:
        """Create the run synchronously (so conflicts surface to the caller), then execute."""
        run = await self.executor.create_run(task_id, trigger, retry_of=retry_of, params=params)
        if wait:
            return await self._execute(run.id)
        bg = asyncio.create_task(self._execute(run.id), name=f"sync-run-{run.id}")
        self._background.add(bg)
        bg.add_done_callback(self._background.discard)
        return run

    async def retry(self, run_id: uuid.UUID, *, wait: bool = False) -> SyncRun:
        async with self.executor.sessionmaker() as session:
            previous = await session.get(SyncRun, run_id)
            if previous is None:
                raise LookupError("sync run not found")
            if previous.status not in RETRYABLE | {SyncStatus.CANCELLED}:
                raise ValueError(f"run status {previous.status.value} cannot be retried")
        return await self.start(previous.task_id, SyncTrigger.RETRY, wait=wait, retry_of=previous)

    async def _execute(self, run_id: uuid.UUID) -> SyncRun:
        run = await self.executor.execute_run(run_id)
        try:
            await self._maybe_schedule_retry(run)
        except Exception:  # noqa: BLE001
            logger.exception("failed to schedule retry for run %s", run_id)
        return run

    async def _maybe_schedule_retry(self, run: SyncRun) -> None:
        """Automatic retry with linear backoff for transient failures (doc section 5.5)."""
        if self.scheduler is None or run.status not in RETRYABLE or not run.error_message:
            return
        transient = any(e.get("transient") for e in (run.log or []) if e.get("level") == "error")
        async with self.executor.sessionmaker() as session:
            task = await session.get(SyncTask, run.task_id)
            if task is None or not transient or run.attempt > task.max_retries:
                return
        delay = self.executor.settings.retry_backoff_seconds * run.attempt
        self.scheduler.schedule_retry(run, delay)

    async def recover_stale_runs(self, older_than_minutes: int | None = None) -> int:
        """Mark runs left 'running' by a crashed process as failed. Cursor is already safe."""
        minutes = (
            older_than_minutes
            if older_than_minutes is not None
            else (self.executor.settings.stale_run_minutes)
        )
        cutoff = utcnow() - timedelta(minutes=minutes)
        active = {t.get_name() for t in self._background}
        async with self.executor.sessionmaker() as session:
            stale = (
                (
                    await session.execute(
                        select(SyncRun).where(
                            SyncRun.status == SyncStatus.RUNNING, SyncRun.started_at < cutoff
                        )
                    )
                )
                .scalars()
                .all()
            )
            count = 0
            for run in stale:
                if f"sync-run-{run.id}" in active:
                    continue
                run.status = SyncStatus.FAILED
                run.finished_at = utcnow()
                run.error_message = (
                    "interrupted: process stopped while running; resumes from last checkpoint"
                )
                run.log = [
                    *(run.log or []),
                    {
                        "at": utcnow().isoformat(),
                        "level": "error",
                        "message": run.error_message,
                        "transient": True,
                    },
                ]
                await session.execute(
                    update(SyncTask)
                    .where(SyncTask.id == run.task_id)
                    .values(last_sync_status=SyncStatus.FAILED)
                )
                count += 1
            await session.commit()
            return count

    async def shutdown(self) -> None:
        for task in list(self._background):
            task.cancel()
        if self._background:
            await asyncio.gather(*self._background, return_exceptions=True)
