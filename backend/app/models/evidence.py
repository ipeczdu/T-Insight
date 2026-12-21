import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Timestamps, UUIDPrimaryKey, utcnow
from app.models._types import str_enum
from app.schemas.enums import EvidenceStatus, VerificationStatus


class ClaimsRegistry(UUIDPrimaryKey, Timestamps, Base):
    """A statement that needs to be verified, optionally extracted from a document."""

    __tablename__ = "claims_registry"

    statement: Mapped[str] = mapped_column(Text, nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("normalized_documents.document_id", ondelete="SET NULL"), index=True
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        str_enum(VerificationStatus, "claim_verification_status"),
        default=VerificationStatus.UNVERIFIED,
        nullable=False,
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)


class EvidenceFile(UUIDPrimaryKey, Base):
    """A stored file (upload, import file, attachment). sha256 is verified on a schedule."""

    __tablename__ = "evidence_files"

    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("source_registry.id", ondelete="SET NULL"), index=True
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    storage_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[EvidenceStatus] = mapped_column(
        str_enum(EvidenceStatus, "evidence_status"), default=EvidenceStatus.STORED, nullable=False
    )
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvidenceRelation(UUIDPrimaryKey, Base):
    """Links an evidence file to a document and/or a claim."""

    __tablename__ = "evidence_relations"
    __table_args__ = (
        CheckConstraint("document_id IS NOT NULL OR claim_id IS NOT NULL", name="has_target"),
    )

    evidence_file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("evidence_files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("normalized_documents.document_id", ondelete="CASCADE"), index=True
    )
    claim_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("claims_registry.id", ondelete="CASCADE"), index=True
    )
    relation_type: Mapped[str] = mapped_column(String(32), default="attachment", nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
