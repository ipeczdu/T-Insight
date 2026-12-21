"""The unified data schema every connector produces (doc section 6.2)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import ORMModel
from app.schemas.enums import ContentType, ProcessingStatus, SourceType, VerificationStatus


class RawRecord(BaseModel):
    """One record as fetched from a source, before validation/normalization."""

    external_id: str = Field(min_length=1, max_length=255)
    payload: dict[str, Any]
    # Where the record came from inside the source (file uri, page cursor, update_id...).
    origin: dict[str, Any] = Field(default_factory=dict)


class StandardDocument(BaseModel):
    """Connector output. document_id / ingestion_time / hashes are assigned by the pipeline."""

    model_config = ConfigDict(use_enum_values=False)

    document_id: uuid.UUID | None = None
    source_id: uuid.UUID
    source_type: SourceType
    external_id: str = Field(min_length=1, max_length=255)
    content_type: ContentType = ContentType.TEXT
    content: str = ""
    event_time: datetime | None = None
    ingestion_time: datetime | None = None
    content_hash: str | None = None
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    processing_status: ProcessingStatus = ProcessingStatus.PENDING
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentOut(ORMModel):
    document_id: uuid.UUID
    source_id: uuid.UUID
    source_type: SourceType
    external_id: str
    content_type: ContentType
    content: str
    event_time: datetime | None
    ingestion_time: datetime
    updated_at: datetime
    content_hash: str
    verification_status: VerificationStatus
    processing_status: ProcessingStatus
    metadata: dict[str, Any] = Field(validation_alias="metadata_")
    version: int
    category_id: uuid.UUID | None
    raw_document_id: uuid.UUID | None
    last_sync_run_id: uuid.UUID | None


class DocumentVersionOut(ORMModel):
    id: uuid.UUID
    version: int
    content_type: ContentType
    content: str
    content_hash: str
    metadata: dict[str, Any] = Field(validation_alias="metadata_")
    event_time: datetime | None
    raw_document_id: uuid.UUID | None
    sync_run_id: uuid.UUID | None
    created_at: datetime


class RawDocumentOut(ORMModel):
    id: uuid.UUID
    source_id: uuid.UUID
    sync_run_id: uuid.UUID | None
    external_id: str
    payload: dict[str, Any]
    payload_sha256: str
    storage_uri: str | None
    received_at: datetime


class ReviewIn(BaseModel):
    to_status: VerificationStatus
    comment: str | None = Field(default=None, max_length=4000)


class ReviewOut(ORMModel):
    id: uuid.UUID
    document_id: uuid.UUID
    reviewer: str
    from_status: VerificationStatus
    to_status: VerificationStatus
    comment: str | None
    created_at: datetime


class DocumentTrace(BaseModel):
    """Full provenance chain: document -> versions -> raw payloads -> sync runs -> source."""

    document: DocumentOut
    source_name: str
    versions: list[DocumentVersionOut]
    raw_documents: list[RawDocumentOut]
    reviews: list[ReviewOut]
