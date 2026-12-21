"""Shared enumerations. Used by ORM models, Pydantic schemas and the frontend contract."""

from enum import StrEnum


class SourceType(StrEnum):
    TELEGRAM_BOT = "telegram_bot"
    TELEGRAM_EXPORT = "telegram_export"
    REST_API = "rest_api"
    MOCK = "mock"
    UPLOAD = "upload"


class AuthorizationStatus(StrEnum):
    """Whether we hold documented authorization to collect from this source."""

    PENDING = "pending"
    AUTHORIZED = "authorized"
    REVOKED = "revoked"
    NOT_REQUIRED = "not_required"  # synthetic/mock data


class SyncStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SyncTrigger(StrEnum):
    SCHEDULED = "scheduled"
    MANUAL = "manual"
    RETRY = "retry"
    WEBHOOK = "webhook"
    IMPORT = "import"


class TaskTriggerType(StrEnum):
    INTERVAL = "interval"  # run by the scheduler every interval_seconds
    MANUAL = "manual"  # only run on demand / by webhook / by import


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    UNDER_REVIEW = "under_review"
    CORROBORATED = "corroborated"
    DISPUTED = "disputed"
    EXCLUDED = "excluded"


class ProcessingStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ContentType(StrEnum):
    TEXT = "text"
    PHOTO = "photo"
    VIDEO = "video"
    AUDIO = "audio"
    VOICE = "voice"
    DOCUMENT = "document"
    STICKER = "sticker"
    LOCATION = "location"
    POLL = "poll"
    SERVICE = "service"
    OTHER = "other"


class EvidenceStatus(StrEnum):
    STORED = "stored"
    QUARANTINED = "quarantined"
    INTEGRITY_FAILED = "integrity_failed"


class HumanReviewStatus(StrEnum):
    NOT_REVIEWED = "not_reviewed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
