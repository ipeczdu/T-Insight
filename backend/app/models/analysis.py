import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, UUIDPrimaryKey, utcnow
from app.models._types import JSONType, str_enum
from app.schemas.enums import HumanReviewStatus


class AnalysisResult(UUIDPrimaryKey, Base):
    """AI output, stored separately from human review conclusions (doc chapter 7)."""

    __tablename__ = "analysis_results"

    input_document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("normalized_documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analysis_type: Mapped[str] = mapped_column(String(32), nullable=False)
    model_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    analysis_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    analysis_result: Mapped[dict] = mapped_column(JSONType, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    human_review_status: Mapped[HumanReviewStatus] = mapped_column(
        str_enum(HumanReviewStatus, "human_review_status"),
        default=HumanReviewStatus.NOT_REVIEWED,
        nullable=False,
    )
