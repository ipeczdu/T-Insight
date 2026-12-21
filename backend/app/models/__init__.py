"""ORM models. Importing this package registers every table on Base.metadata."""

from app.models.analysis import AnalysisResult
from app.models.audit import AuditLog
from app.models.auth import Permission, Role, User, role_permissions, user_roles
from app.models.document import ContentCategory, DocumentVersion, NormalizedDocument, RawDocument
from app.models.evidence import ClaimsRegistry, EvidenceFile, EvidenceRelation
from app.models.review import ReviewRecord
from app.models.source import ConnectorConfig, SourceRegistry
from app.models.sync import SyncRun, SyncTask

__all__ = [
    "AnalysisResult",
    "AuditLog",
    "ClaimsRegistry",
    "ConnectorConfig",
    "ContentCategory",
    "DocumentVersion",
    "EvidenceFile",
    "EvidenceRelation",
    "NormalizedDocument",
    "Permission",
    "RawDocument",
    "ReviewRecord",
    "Role",
    "SourceRegistry",
    "SyncRun",
    "SyncTask",
    "User",
    "role_permissions",
    "user_roles",
]
