import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, UUIDPrimaryKey, utcnow
from app.models._types import str_enum
from app.schemas.enums import VerificationStatus


class ReviewRecord(UUIDPrimaryKey, Base):
    """One human review decision on a document's verification status."""

    __tablename__ = "review_records"

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("normalized_documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reviewer: Mapped[str] = mapped_column(String(64), nullable=False)
    from_status: Mapped[VerificationStatus] = mapped_column(
        str_enum(VerificationStatus, "review_from_status"), nullable=False
    )
    to_status: Mapped[VerificationStatus] = mapped_column(
        str_enum(VerificationStatus, "review_to_status"), nullable=False
    )
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
