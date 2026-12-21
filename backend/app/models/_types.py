from enum import StrEnum

from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB


def str_enum(enum_cls: type[StrEnum], name: str) -> SAEnum:
    """Store a StrEnum as VARCHAR + CHECK constraint (portable, easy to migrate)."""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


JSONType = JSONB
