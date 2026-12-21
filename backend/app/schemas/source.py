import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel
from app.schemas.enums import AuthorizationStatus, SourceType, SyncStatus


class SourceBase(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    source_type: SourceType
    connector_type: str = Field(min_length=1, max_length=64)
    description: str | None = None
    authorization_status: AuthorizationStatus = AuthorizationStatus.PENDING
    authorization_note: str | None = None
    enabled: bool = True


class SourceCreate(SourceBase):
    config: dict[str, Any] = Field(default_factory=dict)


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    authorization_status: AuthorizationStatus | None = None
    authorization_note: str | None = None
    enabled: bool | None = None


class SourceOut(ORMModel):
    id: uuid.UUID
    name: str
    source_type: SourceType
    connector_type: str
    description: str | None
    authorization_status: AuthorizationStatus
    authorization_note: str | None
    enabled: bool
    created_at: datetime
    updated_at: datetime


class SourceListItem(SourceOut):
    """Doc section 8.2 source list fields."""

    sync_frequency_seconds: int | None = None
    last_sync_time: datetime | None = None
    sync_status: SyncStatus | None = None
    document_count: int = 0


class ConnectorConfigIn(BaseModel):
    config: dict[str, Any]


class ConnectorConfigOut(ORMModel):
    source_id: uuid.UUID
    config: dict[str, Any]
    version: int
    updated_at: datetime


class ConnectorTypeOut(BaseModel):
    connector_type: str
    source_type: SourceType
    description: str
    supports_polling: bool
    supports_webhook: bool
    config_schema: dict[str, Any]


class HealthOut(BaseModel):
    ok: bool
    detail: str
    checked_at: datetime
    extra: dict[str, Any] = Field(default_factory=dict)
