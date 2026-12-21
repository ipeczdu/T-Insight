"""Data governance helpers (doc L3): hashing, time normalization, cleaning, PII masking."""

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any

from app.schemas.document import StandardDocument


def canonical_json(obj: Any) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def payload_hash(payload: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(payload))


def to_utc(value: datetime | None, *, assume_tz=UTC) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=assume_tz)
    return value.astimezone(UTC)


def parse_time(value: Any, *, assume_tz=UTC) -> datetime | None:
    """Accept unix seconds (int/float/digit string) or ISO 8601 strings."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return to_utc(value, assume_tz=assume_tz)
    if isinstance(value, int | float) or (isinstance(value, str) and value.isdigit()):
        return datetime.fromtimestamp(int(value), tz=UTC)
    if isinstance(value, str):
        text = value.strip().replace("Z", "+00:00")
        return to_utc(datetime.fromisoformat(text), assume_tz=assume_tz)
    raise ValueError(f"unsupported time value: {value!r}")


def clean_text(text: str | None) -> str:
    """Postgres TEXT cannot store NUL; also unify line endings."""
    if not text:
        return ""
    return text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<![\w])\+?\d[\d\s().-]{7,}\d(?![\w])")
_DATE_LIKE_RE = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}")


def mask_pii(text: str) -> tuple[str, int]:
    """Heuristically mask e-mails and phone numbers (9-15 digits, not dates).

    Returns (masked_text, mask_count). The raw payload is always kept unmasked in
    raw_documents; masking only affects the normalized, searchable content.
    """
    count = 0

    def email_repl(_m: re.Match) -> str:
        nonlocal count
        count += 1
        return "[email]"

    def phone_repl(m: re.Match) -> str:
        nonlocal count
        candidate = m.group(0)
        digits = sum(ch.isdigit() for ch in candidate)
        if not 9 <= digits <= 15 or _DATE_LIKE_RE.search(candidate):
            return candidate
        count += 1
        return "[phone]"

    text = _EMAIL_RE.sub(email_repl, text)
    text = _PHONE_RE.sub(phone_repl, text)
    return text, count


def content_hash(doc: StandardDocument) -> str:
    """Hash of what makes a version different: type, content and attachment identities."""
    attachments = doc.metadata.get("attachments") or []
    ids = sorted(
        str(a.get("file_unique_id") or a.get("path") or a.get("file_id") or "") for a in attachments
    )
    return sha256_hex(canonical_json({"t": doc.content_type.value, "c": doc.content, "a": ids}))


def apply_governance(doc: StandardDocument, *, mask: bool = False) -> StandardDocument:
    """Clean text, normalize time, optional masking, quality flags and content hash."""
    content = clean_text(doc.content)
    masked = 0
    if mask:
        content, masked = mask_pii(content)
    quality = {
        "empty_content": not content.strip(),
        "event_time_missing": doc.event_time is None,
    }
    if masked:
        quality["pii_masked"] = masked
    metadata = {**doc.metadata, "quality": quality}
    doc = doc.model_copy(
        update={"content": content, "event_time": to_utc(doc.event_time), "metadata": metadata}
    )
    return doc.model_copy(update={"content_hash": content_hash(doc)})
