import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import ORMModel
from app.schemas.enums import SyncStatus, SyncTrigger, TaskTriggerType


class SyncTaskCreate(BaseModel):
    source_id: uuid.UUID
    name: str = Field(min_length=1, max_length=128)
    trigger_type: TaskTriggerType = TaskTriggerType.INTERVAL
    interval_seconds: int | None = Field(default=900, ge=10, le=7 * 24 * 3600)
    enabled: bool = True
    max_retries: int = Field(default=3, ge=0, le=10)
    max_pages_per_run: int = Field(default=100, ge=1, le=10_000)

    @model_validator(mode="after")
    def _interval_required(self) -> "SyncTaskCreate":
        if self.trigger_type == TaskTriggerType.INTERVAL and not self.interval_seconds:
            raise ValueError("interval_seconds is required for interval tasks")
        return self


class SyncTaskUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    trigger_type: TaskTriggerType | None = None
    interval_seconds: int | None = Field(default=None, ge=10, le=7 * 24 * 3600)
    enabled: bool | None = None
    max_retries: int | None = Field(default=None, ge=0, le=10)
    max_pages_per_run: int | None = Field(default=None, ge=1, le=10_000)


class SyncTaskOut(ORMModel):
    id: uuid.UUID
    source_id: uuid.UUID
    name: str
    trigger_type: TaskTriggerType
    interval_seconds: int | None
    enabled: bool
    max_retries: int
    max_pages_per_run: int
    last_success_time: datetime | None
    last_external_id: str | None
    last_checkpoint: dict[str, Any] | None
    last_sync_status: SyncStatus | None
    last_run_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SyncTaskReset(BaseModel):
    """Reset the incremental cursor (forces a full re-sync; idempotency prevents duplicates)."""

    checkpoint: dict[str, Any] | None = None


class SyncRunOut(ORMModel):
    id: uuid.UUID
    task_id: uuid.UUID
    source_id: uuid.UUID
    status: SyncStatus
    trigger: SyncTrigger
    attempt: int
    retry_of: uuid.UUID | None
    started_at: datetime
    finished_at: datetime | None
    pages_processed: int
    fetched_count: int
    inserted_count: int
    updated_count: int
    duplicate_count: int
    failed_count: int
    checkpoint_before: dict[str, Any] | None
    checkpoint_after: dict[str, Any] | None
    error_message: str | None


class SyncRunDetail(SyncRunOut):
    log: list[dict[str, Any]]
    params: dict[str, Any] | None
