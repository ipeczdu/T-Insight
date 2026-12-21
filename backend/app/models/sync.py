import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, Timestamps, UUIDPrimaryKey, utcnow
from app.models._types import JSONType, str_enum
from app.models.source import SourceRegistry
from app.schemas.enums import SyncStatus, SyncTrigger, TaskTriggerType


class SyncTask(UUIDPrimaryKey, Timestamps, Base):
    """A sync job definition for a source. Holds the source's incremental sync state."""

    __tablename__ = "sync_tasks"

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("source_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    trigger_type: Mapped[TaskTriggerType] = mapped_column(
        str_enum(TaskTriggerType, "task_trigger_type"), nullable=False
    )
    interval_seconds: Mapped[int | None] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    max_pages_per_run: Mapped[int] = mapped_column(Integer, default=100, nullable=False)

    # Incremental sync state (doc section 5.3)
    last_success_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_external_id: Mapped[str | None] = mapped_column(String(255))
    last_checkpoint: Mapped[dict | None] = mapped_column(JSONType)
    last_sync_status: Mapped[SyncStatus | None] = mapped_column(
        str_enum(SyncStatus, "last_sync_status")
    )
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    source: Mapped[SourceRegistry] = relationship(lazy="joined")


class SyncRun(UUIDPrimaryKey, Base):
    """One execution of a sync task (scheduled, manual, retry, webhook or import)."""

    __tablename__ = "sync_runs"
    __table_args__ = (Index("ix_sync_runs_task_started", "task_id", "started_at"),)

    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sync_tasks.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("source_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[SyncStatus] = mapped_column(
        str_enum(SyncStatus, "sync_status"), default=SyncStatus.PENDING, nullable=False, index=True
    )
    trigger: Mapped[SyncTrigger] = mapped_column(
        str_enum(SyncTrigger, "sync_trigger"), nullable=False
    )
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    retry_of: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sync_runs.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    pages_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fetched_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    inserted_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    checkpoint_before: Mapped[dict | None] = mapped_column(JSONType)
    checkpoint_after: Mapped[dict | None] = mapped_column(JSONType)
    error_message: Mapped[str | None] = mapped_column(Text)
    log: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    params: Mapped[dict | None] = mapped_column(JSONType)

    task: Mapped[SyncTask] = relationship(lazy="joined")
