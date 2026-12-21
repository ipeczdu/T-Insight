import uuid
from datetime import datetime
from typing import Any

from app.schemas.common import ORMModel


class AuditLogOut(ORMModel):
    id: uuid.UUID
    actor: str
    action: str
    target_type: str
    target_id: str | None
    detail: dict[str, Any]
    client_ip: str | None
    created_at: datetime
