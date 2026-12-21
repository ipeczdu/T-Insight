import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, UUIDPrimaryKey, utcnow
from app.models._types import JSONType, str_enum
from app.schemas.enums import ContentType, ProcessingStatus, SourceType, VerificationStatus


class RawDocument(UUIDPrimaryKey, Base):
    """Original payload exactly as received. One row per distinct payload per record."""

    __tablename__ = "raw_documents"
    __table_args__ = (UniqueConstraint("source_id", "external_id", "payload_sha256"),)

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("source_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sync_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sync_runs.id", ondelete="SET NULL"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONType, nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # Where the containing file lives in object storage (imports), if any.
    storage_uri: Mapped[str | None] = mapped_column(String(512))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class ContentCategory(UUIDPrimaryKey, Base):
    __tablename__ = "content_categories"

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("content_categories.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class NormalizedDocument(Base):
    """The unified document (doc section 6.2). UNIQUE(source_id, external_id) = idempotency."""

    __tablename__ = "normalized_documents"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id"),
        Index("ix_normalized_documents_event_time", "event_time"),
        Index("ix_normalized_documents_ingestion_time", "ingestion_time"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("source_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[SourceType] = mapped_column(
        str_enum(SourceType, "doc_source_type"), nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[ContentType] = mapped_column(
        str_enum(ContentType, "content_type"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ingestion_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    verification_status: Mapped[VerificationStatus] = mapped_column(
        str_enum(VerificationStatus, "verification_status"),
        default=VerificationStatus.UNVERIFIED,
        nullable=False,
        index=True,
    )
    processing_status: Mapped[ProcessingStatus] = mapped_column(
        str_enum(ProcessingStatus, "processing_status"),
        default=ProcessingStatus.PENDING,
        nullable=False,
    )
    # "metadata" is reserved on declarative classes, so the attribute is metadata_.
    metadata_: Mapped[dict] = mapped_column("metadata", JSONType, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("content_categories.id", ondelete="SET NULL")
    )
    raw_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("raw_documents.id", ondelete="SET NULL")
    )
    last_sync_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sync_runs.id", ondelete="SET NULL")
    )

    versions: Mapped[list["DocumentVersion"]] = relationship(
        back_populates="document",
        order_by="DocumentVersion.version",
        cascade="all, delete-orphan",
    )


class DocumentVersion(UUIDPrimaryKey, Base):
    """History of content changes for a document (doc section 5.4)."""

    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version"),)

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("normalized_documents.document_id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content_type: Mapped[ContentType] = mapped_column(
        str_enum(ContentType, "version_content_type"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONType, default=dict, nullable=False)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    raw_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("raw_documents.id", ondelete="SET NULL")
    )
    sync_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sync_runs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    document: Mapped[NormalizedDocument] = relationship(back_populates="versions")
