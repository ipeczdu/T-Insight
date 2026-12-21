"""Data Operations Dashboard aggregates (doc chapter 8)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import Date, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import NormalizedDocument, SourceRegistry, SyncRun, SyncTask
from app.schemas.dashboard import DashboardSummary, QualityMetrics, SourceDistribution, TrendPoint
from app.schemas.enums import SyncStatus, VerificationStatus

PENDING_REVIEW = (VerificationStatus.UNVERIFIED, VerificationStatus.UNDER_REVIEW)
OK_STATUSES = (SyncStatus.SUCCESS, SyncStatus.PARTIAL_SUCCESS, SyncStatus.RUNNING)


async def build_summary(session: AsyncSession, *, trend_days: int = 14) -> DashboardSummary:
    async def scalar(stmt):
        return (await session.execute(stmt)).scalar_one()

    source_count = await scalar(select(func.count()).select_from(SourceRegistry))
    # Healthy: enabled, and its most recent task status is not failed (or it has never failed).
    failing_sources = select(SyncTask.source_id).where(
        SyncTask.last_sync_status == SyncStatus.FAILED
    )
    healthy = await scalar(
        select(func.count())
        .select_from(SourceRegistry)
        .where(SourceRegistry.enabled, SourceRegistry.id.not_in(failing_sources))
    )
    task_count = await scalar(select(func.count()).select_from(SyncTask))
    run_counts = dict(
        (await session.execute(select(SyncRun.status, func.count()).group_by(SyncRun.status))).all()
    )
    doc_count = await scalar(select(func.count()).select_from(NormalizedDocument))
    pending = await scalar(
        select(func.count())
        .select_from(NormalizedDocument)
        .where(NormalizedDocument.verification_status.in_(PENDING_REVIEW))
    )
    last_sync = await scalar(
        select(func.max(SyncRun.finished_at)).where(SyncRun.status.in_(OK_STATUSES))
    )

    since = datetime.now(UTC).date() - timedelta(days=trend_days - 1)
    day = cast(func.timezone("UTC", NormalizedDocument.ingestion_time), Date)
    by_day = dict(
        (await session.execute(select(day, func.count()).where(day >= since).group_by(day))).all()
    )
    trend = [
        TrendPoint(day=since + timedelta(days=i), count=by_day.get(since + timedelta(days=i), 0))
        for i in range(trend_days)
    ]

    dist_rows = (
        await session.execute(
            select(
                SourceRegistry.id, SourceRegistry.name, func.count(NormalizedDocument.document_id)
            )
            .join(NormalizedDocument, NormalizedDocument.source_id == SourceRegistry.id)
            .group_by(SourceRegistry.id, SourceRegistry.name)
            .order_by(func.count(NormalizedDocument.document_id).desc())
        )
    ).all()

    totals = (
        await session.execute(
            select(
                func.coalesce(func.sum(SyncRun.fetched_count), 0),
                func.coalesce(func.sum(SyncRun.duplicate_count), 0),
                func.coalesce(func.sum(SyncRun.failed_count), 0),
            )
        )
    ).one()
    fetched, duplicates, failed = (int(x) for x in totals)
    empty = await scalar(
        select(func.count())
        .select_from(NormalizedDocument)
        .where(func.length(func.trim(NormalizedDocument.content)) == 0)
    )
    latency = await scalar(
        select(
            func.avg(
                func.extract(
                    "epoch", NormalizedDocument.ingestion_time - NormalizedDocument.event_time
                )
            )
        ).where(NormalizedDocument.event_time.is_not(None))
    )
    reviewed = await scalar(
        select(func.count(case((NormalizedDocument.verification_status.not_in(PENDING_REVIEW), 1))))
    )

    return DashboardSummary(
        source_count=source_count,
        healthy_source_count=healthy,
        task_count=task_count,
        run_success_count=run_counts.get(SyncStatus.SUCCESS, 0)
        + run_counts.get(SyncStatus.PARTIAL_SUCCESS, 0),
        run_failed_count=run_counts.get(SyncStatus.FAILED, 0),
        run_running_count=run_counts.get(SyncStatus.RUNNING, 0),
        document_count=doc_count,
        pending_review_count=pending,
        last_sync_time=last_sync,
        ingestion_trend=trend,
        source_distribution=[
            SourceDistribution(source_id=str(i), source_name=n, count=c) for i, n, c in dist_rows
        ],
        quality=QualityMetrics(
            duplicate_rate=round(duplicates / fetched, 4) if fetched else 0.0,
            empty_content_ratio=round(empty / doc_count, 4) if doc_count else 0.0,
            format_error_count=failed,
            avg_latency_seconds=float(latency) if latency is not None else None,
            review_completion_rate=round(reviewed / doc_count, 4) if doc_count else 0.0,
        ),
    )
