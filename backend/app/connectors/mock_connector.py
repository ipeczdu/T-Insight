"""Mock Connector (doc section 4.5): deterministic synthetic data with fault injection.

Simulates: new messages (raise total_messages), content updates (bump revision and reset the
cursor), duplicates, malformed records, network interruptions and API errors, and paging.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.connectors.base import (
    BaseConnector,
    ConnectorConfigError,
    ConnectorError,
    FetchResult,
    HealthStatus,
    ValidationResult,
)
from app.connectors.mock_data import synthetic_message
from app.connectors.registry import register_connector
from app.ingestion.governance import parse_time
from app.schemas.document import RawRecord, StandardDocument
from app.schemas.enums import ContentType, SourceType


class MockConnectorConfig(BaseModel):
    total_messages: int = Field(default=50, ge=0, le=1_000_000)
    page_size: int = Field(default=20, ge=1, le=1000)
    seed: int = 42
    # Every Nth message carries this revision (simulates edits after a cursor reset).
    revision: int = Field(default=0, ge=0)
    edit_every: int = Field(default=1, ge=1)
    # Re-emit every Nth message in the same page (simulates duplicate deliveries).
    duplicate_every: int = Field(default=0, ge=0)
    # Emit a malformed record every Nth message.
    invalid_every: int = Field(default=0, ge=0)
    # Fail when asked for page N+1 of a run (simulates interruption mid-run).
    fail_after_pages: int | None = Field(default=None, ge=0)
    fail_mode: Literal["network", "api_error", "auth"] = "network"
    fail_on_connect: bool = False


@register_connector
class MockConnector(BaseConnector):
    connector_type = "mock"
    source_type = SourceType.MOCK
    description = "Synthetic messages with configurable duplicates, edits and failures."
    config_model = MockConnectorConfig
    supports_polling = True

    config: MockConnectorConfig

    async def connect(self) -> None:
        if self.config.fail_on_connect:
            raise ConnectorError("mock: simulated connection failure", transient=True)
        self._pages_this_run = 0

    def _offset(self) -> int:
        return int(self._staged_checkpoint.get("offset", 0))

    async def fetch(self) -> FetchResult:
        cfg = self.config
        if cfg.fail_after_pages is not None and self._pages_this_run >= cfg.fail_after_pages:
            if cfg.fail_mode == "auth":
                raise ConnectorError("mock: simulated 401 unauthorized", transient=False)
            if cfg.fail_mode == "api_error":
                raise ConnectorError("mock: simulated HTTP 503 from API", transient=True)
            raise ConnectorError("mock: simulated network interruption", transient=True)

        start = self._offset()
        end = min(start + cfg.page_size, cfg.total_messages)
        records: list[RawRecord] = []
        for n in range(start, end):
            revision = cfg.revision if n % cfg.edit_every == 0 else 0
            msg = synthetic_message(n, seed=cfg.seed, revision=revision)
            if cfg.invalid_every and n % cfg.invalid_every == cfg.invalid_every - 1:
                msg = {"id": msg["id"], "content": None, "created_at": "not-a-date"}
            record = RawRecord(external_id=msg["id"], payload=msg, origin={"offset": n})
            records.append(record)
            if cfg.duplicate_every and n % cfg.duplicate_every == 0:
                records.append(record.model_copy(deep=True))

        self._staged_checkpoint = {"offset": end}
        self._pages_this_run += 1
        return FetchResult(records=records, has_more=end < cfg.total_messages)

    async def validate(self, data: RawRecord) -> ValidationResult:
        errors: list[str] = []
        p = data.payload
        if not isinstance(p.get("content"), str):
            errors.append("content must be a string")
        try:
            if parse_time(p.get("created_at")) is None:
                errors.append("created_at is required")
        except ValueError:
            errors.append("created_at is not a valid timestamp")
        return ValidationResult(errors)

    async def normalize(self, data: RawRecord) -> StandardDocument:
        p = data.payload
        return StandardDocument(
            source_id=self.source_id,
            source_type=SourceType.MOCK,
            external_id=data.external_id,
            content_type=ContentType.TEXT,
            content=p["content"],
            event_time=parse_time(p["created_at"]),
            metadata={
                "author": p.get("author"),
                "topic": p.get("topic"),
                "revision": p.get("revision", 0),
                "synthetic": True,
            },
        )

    async def health_check(self) -> HealthStatus:
        if self.config.fail_on_connect:
            return HealthStatus(ok=False, detail="mock: simulated outage")
        return HealthStatus(
            ok=True, detail="mock connector ready", extra={"offset": self._offset()}
        )


__all__ = ["MockConnector", "MockConnectorConfig", "ConnectorConfigError"]
