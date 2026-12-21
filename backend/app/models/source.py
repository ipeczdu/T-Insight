import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, Timestamps, UUIDPrimaryKey
from app.models._types import JSONType, str_enum
from app.schemas.enums import AuthorizationStatus, SourceType


class SourceRegistry(UUIDPrimaryKey, Timestamps, Base):
    """One registered data source (a bot, an export, a REST API, ...)."""

    __tablename__ = "source_registry"

    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    source_type: Mapped[SourceType] = mapped_column(
        str_enum(SourceType, "source_type"), nullable=False
    )
    connector_type: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    authorization_status: Mapped[AuthorizationStatus] = mapped_column(
        str_enum(AuthorizationStatus, "authorization_status"),
        default=AuthorizationStatus.PENDING,
        nullable=False,
    )
    # Free-text note on the legal basis / owner for the authorization (who, when, scope).
    authorization_note: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    config: Mapped["ConnectorConfig | None"] = relationship(
        back_populates="source", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )


class ConnectorConfig(UUIDPrimaryKey, Timestamps, Base):
    """Connector settings for a source. Never contains secrets, only env-var names."""

    __tablename__ = "connector_configs"

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("source_registry.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    config: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    source: Mapped[SourceRegistry] = relationship(back_populates="config")
