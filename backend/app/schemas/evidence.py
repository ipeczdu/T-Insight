import uuid
from datetime import datetime

from app.schemas.common import ORMModel
from app.schemas.enums import EvidenceStatus


class EvidenceFileOut(ORMModel):
    id: uuid.UUID
    source_id: uuid.UUID | None
    file_name: str
    mime_type: str | None
    size_bytes: int
    sha256: str
    storage_uri: str
    status: EvidenceStatus
    uploaded_by: str
    created_at: datetime
    last_verified_at: datetime | None
