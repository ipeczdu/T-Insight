"""APScheduler integration (doc section 5.2).

Jobs:
* one interval job per enabled interval sync task (job id = task id), max_instances=1;
* retry jobs (one-off) scheduled by SyncManager after transient failures;
* daily integrity check of stored evidence files (SHA-256);
* stale-run recovery every 10 minutes.

Run the scheduler in exactly one process (TINSIGHT_SCHEDULER_ENABLED=true). The DB check in
PipelineExecutor.create_run also prevents two concurrent runs of the same task.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from app.ingestion.pipeline import SyncAlreadyRunning, SyncNotAllowed
from app.models import SourceRegistry, SyncRun, SyncTask
from app.schemas.enums import SyncTrigger, TaskTriggerType
from app.services.integrity import IntegrityChecker
from app.services.sync_manager import SyncManager

logger = logging.getLogger(__name__)


class SchedulerService:
    def __init__(self, manager: SyncManager, integrity: IntegrityChecker, integrity_hour: int):
        self.manager = manager
        self.integrity = integrity
        self.integrity_hour = integrity_hour
        self.scheduler = AsyncIOScheduler(timezone=UTC)
        manager.scheduler = self

    async def start(self) -> None:
        await self.manager.recover_stale_runs(older_than_minutes=0)
        async with self.manager.executor.sessionmaker() as session:
            tasks = (
                (
                    await session.execute(
                        select(SyncTask).join(SourceRegistry).where(SyncTask.enabled)
                    )
                )
                .scalars()
                .all()
            )
            for task in tasks:
                self.sync_task_job(task)
        self.scheduler.add_job(
            self.integrity.run,
            CronTrigger(hour=self.integrity_hour),
            id="integrity-check",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.add_job(
            self.manager.recover_stale_runs,
            IntervalTrigger(minutes=10),
            id="stale-run-recovery",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.start()
        logger.info("scheduler started with %d sync job(s)", len(tasks))

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def sync_task_job(self, task: SyncTask) -> None:
        """Add, replace or remove the interval job for a task after it changes."""
        job_id = str(task.id)
        if task.enabled and task.trigger_type == TaskTriggerType.INTERVAL and task.interval_seconds:
            self.scheduler.add_job(
                self._run_task,
                IntervalTrigger(seconds=task.interval_seconds),
                args=[task.id],
                id=job_id,
                replace_existing=True,
                max_instances=1,
                coalesce=True,
                next_run_time=datetime.now(UTC) + timedelta(seconds=5),
            )
        else:
            self.remove_task_job(task.id)

    def remove_task_job(self, task_id: uuid.UUID) -> None:
        if self.scheduler.get_job(str(task_id)):
            self.scheduler.remove_job(str(task_id))

    def schedule_retry(self, run: SyncRun, delay_seconds: int) -> None:
        when = datetime.now(UTC) + timedelta(seconds=delay_seconds)
        self.scheduler.add_job(
            self._retry_run,
            DateTrigger(run_date=when),
            args=[run.id],
            id=f"retry-{run.id}",
            replace_existing=True,
        )
        logger.info("retry of run %s scheduled at %s", run.id, when.isoformat())

    async def _run_task(self, task_id: uuid.UUID) -> None:
        try:
            await self.manager.start(task_id, SyncTrigger.SCHEDULED, wait=True)
        except (SyncAlreadyRunning, SyncNotAllowed) as exc:
            logger.info("scheduled run of task %s skipped: %s", task_id, exc)
        except LookupError:
            self.remove_task_job(task_id)

    async def _retry_run(self, run_id: uuid.UUID) -> None:
        try:
            await self.manager.retry(run_id, wait=True)
        except (SyncAlreadyRunning, SyncNotAllowed, LookupError, ValueError) as exc:
            logger.info("automatic retry of run %s skipped: %s", run_id, exc)

    def jobs(self) -> list[dict]:
        return [
            {"id": j.id, "next_run_time": j.next_run_time.isoformat() if j.next_run_time else None}
            for j in self.scheduler.get_jobs()
        ]
