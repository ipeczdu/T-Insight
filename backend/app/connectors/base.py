"""Unified connector contract (doc section 4.1). See docs/connector-contract.md.

Lifecycle used by the pipeline for one sync run:

    connector = build_connector(ctx)
    await connector.connect()
    while True:
        batch = await connector.fetch()              # one page, starting at the staged cursor
        for record in batch.records:
            result = await connector.validate(record)
            doc = await connector.normalize(record)  # -> StandardDocument
            ... dedupe + store ...
        cursor = await connector.checkpoint()        # safe to persist now the page is stored
        if not batch.has_more: break
    await connector.close()

The cursor returned by checkpoint() is persisted in the same DB transaction as the page's
documents, so a crash never skips data: the next run resumes from the last stored page.
"""

from __future__ import annotations

import os
import uuid
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, ClassVar

import httpx
from pydantic import BaseModel, ValidationError

from app.schemas.document import RawRecord, StandardDocument
from app.schemas.enums import SourceType

if TYPE_CHECKING:
    from app.services.storage import ObjectStorage


class ConnectorError(Exception):
    """A connector failure. transient=True means a retry may succeed (network, 5xx, 429)."""

    def __init__(self, message: str, *, transient: bool = True):
        super().__init__(message)
        self.transient = transient


class ConnectorConfigError(ConnectorError):
    def __init__(self, message: str):
        super().__init__(message, transient=False)


class ConnectorAuthError(ConnectorError):
    def __init__(self, message: str):
        super().__init__(message, transient=False)


@dataclass
class ConnectorContext:
    source_id: uuid.UUID
    source_type: SourceType
    config: dict[str, Any]
    checkpoint: dict[str, Any] | None = None
    http_client: httpx.AsyncClient | None = None
    storage: ObjectStorage | None = None
    # Per-run parameters, e.g. uploaded files for an import run.
    runtime: dict[str, Any] = field(default_factory=dict)
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)


@dataclass
class FetchResult:
    records: list[RawRecord]
    has_more: bool
    notes: list[str] = field(default_factory=list)


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class HealthStatus:
    ok: bool
    detail: str
    checked_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    extra: dict[str, Any] = field(default_factory=dict)


class BaseConnector(ABC):
    connector_type: ClassVar[str]
    source_type: ClassVar[SourceType]
    description: ClassVar[str] = ""
    config_model: ClassVar[type[BaseModel]]
    supports_polling: ClassVar[bool] = True
    supports_webhook: ClassVar[bool] = False

    def __init__(self, ctx: ConnectorContext):
        self.ctx = ctx
        self.config = self.parse_config(ctx.config)
        # Cursor as of the last *stored* page, and the cursor staged by the latest fetch().
        self._committed_checkpoint: dict[str, Any] = dict(ctx.checkpoint or {})
        self._staged_checkpoint: dict[str, Any] = dict(self._committed_checkpoint)

    @classmethod
    def parse_config(cls, raw: dict[str, Any]) -> Any:
        try:
            return cls.config_model.model_validate(raw or {})
        except ValidationError as exc:
            raise ConnectorConfigError(f"invalid {cls.connector_type} config: {exc}") from exc

    @property
    def source_id(self) -> uuid.UUID:
        return self.ctx.source_id

    def secret(self, env_name: str | None, *, required: bool = True) -> str | None:
        """Resolve a secret from the environment by name. Values are never logged."""
        value = self.ctx.env.get(env_name) if env_name else None
        if required and not value:
            raise ConnectorConfigError(f"secret env var {env_name!r} is not set")
        return value

    def http(self) -> httpx.AsyncClient:
        if self.ctx.http_client is None:
            raise ConnectorConfigError("connector requires an HTTP client")
        return self.ctx.http_client

    @abstractmethod
    async def connect(self) -> None:
        """Check config/credentials and prepare for fetching."""

    @abstractmethod
    async def fetch(self) -> FetchResult:
        """Return the next batch after the staged cursor and stage the new cursor."""

    @abstractmethod
    async def validate(self, data: RawRecord) -> ValidationResult:
        """Structural validation of one raw record."""

    @abstractmethod
    async def normalize(self, data: RawRecord) -> StandardDocument:
        """Map one valid raw record to the unified schema."""

    async def checkpoint(self) -> dict[str, Any]:
        """Cursor to persist after the last fetched batch has been stored."""
        self._committed_checkpoint = dict(self._staged_checkpoint)
        return dict(self._committed_checkpoint)

    @abstractmethod
    async def health_check(self) -> HealthStatus:
        """Cheap liveness/authorization probe against the source."""

    async def close(self) -> None:  # noqa: B027 - optional hook
        """Release resources. Optional."""
