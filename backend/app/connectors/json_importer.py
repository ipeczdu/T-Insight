"""Telegram Desktop JSON export importer (doc section 4.3).

Accepts both export shapes produced by Telegram Desktop ("Export chat history" -> JSON):
* single chat:   {"name", "type", "id", "messages": [...]}
* full account:  {"chats": {"list": [{"name", "type", "id", "messages": [...]}, ...]}}

Files come from two places:
* uploads: the import API stores the file in object storage and passes it as a run param;
* a watch directory (optional), scanned by the scheduled task (every 10 min by default).

Each file is identified by SHA-256. Files already in checkpoint["processed_files"] are skipped.
"""

import asyncio
import json
from datetime import UTC
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import jsonschema
from pydantic import BaseModel, Field, field_validator

from app.connectors.base import (
    BaseConnector,
    ConnectorConfigError,
    ConnectorError,
    FetchResult,
    HealthStatus,
    ValidationResult,
)
from app.connectors.registry import register_connector
from app.ingestion.governance import parse_time, sha256_hex
from app.schemas.document import RawRecord, StandardDocument
from app.schemas.enums import ContentType, SourceType

MESSAGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["id", "type", "date"],
    "properties": {
        "id": {"type": "integer"},
        "type": {"type": "string"},
        "date": {"type": "string"},
        "date_unixtime": {"type": "string"},
        "text": {"type": ["string", "array"]},
    },
}

CHAT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["messages"],
    "properties": {
        "id": {"type": "integer"},
        "name": {"type": ["string", "null"]},
        "type": {"type": "string"},
        "messages": {"type": "array", "items": {"type": "object"}},
    },
}

EXPORT_SCHEMA: dict[str, Any] = {
    "oneOf": [
        CHAT_SCHEMA,
        {
            "type": "object",
            "required": ["chats"],
            "properties": {
                "chats": {
                    "type": "object",
                    "required": ["list"],
                    "properties": {"list": {"type": "array", "items": CHAT_SCHEMA}},
                }
            },
        },
    ]
}

_MESSAGE_VALIDATOR = jsonschema.Draft202012Validator(MESSAGE_SCHEMA)
_EXPORT_VALIDATOR = jsonschema.Draft202012Validator(EXPORT_SCHEMA)

_MEDIA_TYPE_MAP = {
    "video_file": ContentType.VIDEO,
    "animation": ContentType.VIDEO,
    "video_message": ContentType.VIDEO,
    "audio_file": ContentType.AUDIO,
    "voice_message": ContentType.VOICE,
    "sticker": ContentType.STICKER,
}


class TelegramExportConfig(BaseModel):
    # Optional directory (relative to TINSIGHT_IMPORT_WATCH_ROOT) scanned for *.json exports.
    watch_dir: str | None = None
    # Timezone used only when a message has no date_unixtime (export dates are local time).
    assume_timezone: str = "UTC"
    page_size: int = Field(default=500, ge=1, le=10_000)
    max_file_bytes: int = Field(default=200 * 1024 * 1024, ge=1)
    mask_pii: bool = False

    @field_validator("assume_timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone {v!r}") from exc
        return v


def flatten_text(text: Any) -> str:
    """Export 'text' is a string or a list of strings / {"type", "text"} entity objects."""
    if text is None:
        return ""
    if isinstance(text, str):
        return text
    if isinstance(text, list):
        return "".join(
            part if isinstance(part, str) else str(part.get("text", "")) for part in text
        )
    return str(text)


def validate_export(data: Any, *, max_errors: int = 20) -> list[str]:
    errors = sorted(_EXPORT_VALIDATOR.iter_errors(data), key=lambda e: list(e.path))
    out = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors[:max_errors]]
    if errors and not out:
        out = ["file is not a Telegram Desktop JSON export"]
    return out


def iter_chats(data: dict[str, Any]) -> list[dict[str, Any]]:
    if "messages" in data:
        return [data]
    return list((data.get("chats") or {}).get("list") or [])


def resolve_watch_dir(watch_root: str, watch_dir: str) -> Path:
    """Resolve watch_dir strictly inside watch_root (no traversal to arbitrary paths)."""
    root = Path(watch_root).resolve()
    target = (root / watch_dir).resolve()
    if target != root and root not in target.parents:
        raise ConnectorConfigError("watch_dir must be inside the import watch root")
    return target


@register_connector
class TelegramJsonImporter(BaseConnector):
    connector_type = "telegram_json_import"
    source_type = SourceType.TELEGRAM_EXPORT
    description = "Imports Telegram Desktop JSON exports (uploaded or from a watch directory)."
    config_model = TelegramExportConfig
    supports_polling = True

    config: TelegramExportConfig

    async def connect(self) -> None:
        self._tz = ZoneInfo(self.config.assume_timezone)
        processed: dict[str, Any] = dict(self._staged_checkpoint.get("processed_files") or {})
        self._staged_checkpoint = {"processed_files": processed}
        self.skipped_files: list[str] = []
        self._pending: list[dict[str, Any]] = []
        seen: set[str] = set()
        for f in self.ctx.runtime.get("files") or []:
            self._queue_file(f, processed, seen)
        for f in self._scan_watch_dir():
            self._queue_file(f, processed, seen)
        self._current: dict[str, Any] | None = None

    def _queue_file(self, f: dict[str, Any], processed: dict[str, Any], seen: set[str]) -> None:
        sha = f.get("sha256")
        if sha and (sha in processed or sha in seen):
            self.skipped_files.append(f.get("file_name") or sha)
            return
        if sha:
            seen.add(sha)
        self._pending.append(f)

    def _scan_watch_dir(self) -> list[dict[str, Any]]:
        if not self.config.watch_dir:
            return []
        watch_root = self.ctx.runtime.get("watch_root")
        if not watch_root:
            raise ConnectorConfigError("watch_dir is set but no import watch root is configured")
        directory = resolve_watch_dir(watch_root, self.config.watch_dir)
        if not directory.is_dir():
            raise ConnectorError(
                f"watch_dir {self.config.watch_dir!r} does not exist", transient=True
            )
        files = []
        for path in sorted(directory.glob("*.json")):
            if path.stat().st_size > self.config.max_file_bytes:
                self.skipped_files.append(f"{path.name} (too large)")
                continue
            files.append({"path": str(path), "file_name": path.name, "sha256": None})
        return files

    async def _load(self, f: dict[str, Any]) -> tuple[bytes, str]:
        if f.get("uri"):
            if self.ctx.storage is None:
                raise ConnectorConfigError("storage is required to read uploaded files")
            data = await self.ctx.storage.get(f["uri"])
        else:
            data = await asyncio.to_thread(Path(f["path"]).read_bytes)
        return data, f.get("uri") or f"file://{f['path']}"

    async def _open_next_file(self) -> bool:
        processed = self._staged_checkpoint["processed_files"]
        while self._pending:
            f = self._pending.pop(0)
            data, location = await self._load(f)
            sha = sha256_hex(data)
            if f.get("sha256") and f["sha256"] != sha:
                raise ConnectorError(
                    f"{f['file_name']}: SHA-256 mismatch, file altered", transient=False
                )
            if sha in processed:
                self.skipped_files.append(f.get("file_name") or sha)
                continue
            try:
                parsed = json.loads(data)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ConnectorError(
                    f"{f['file_name']}: invalid JSON ({exc})", transient=False
                ) from None
            errors = validate_export(parsed)
            if errors:
                raise ConnectorError(
                    f"{f['file_name']}: not a Telegram export: {'; '.join(errors[:3])}",
                    transient=False,
                )
            messages: list[tuple[dict, dict]] = []
            for chat in iter_chats(parsed):
                chat_meta = {
                    "id": chat.get("id"),
                    "name": chat.get("name"),
                    "type": chat.get("type"),
                }
                messages.extend((chat_meta, m) for m in chat.get("messages") or [])
            self._current = {
                "file_name": f.get("file_name"),
                "sha256": sha,
                "location": location,
                "messages": messages,
                "pos": 0,
            }
            return True
        return False

    async def fetch(self) -> FetchResult:
        if self._current is None and not await self._open_next_file():
            return FetchResult(records=[], has_more=False)
        cur = self._current
        assert cur is not None
        chunk = cur["messages"][cur["pos"] : cur["pos"] + self.config.page_size]
        records = []
        for chat_meta, msg in chunk:
            external_id = f"{chat_meta['id']}:{msg.get('id')}"
            records.append(
                RawRecord(
                    external_id=external_id[:255],
                    payload={"chat": chat_meta, "message": msg},
                    origin={
                        "file": cur["file_name"],
                        "file_sha256": cur["sha256"],
                        "storage_uri": cur["location"],
                    },
                )
            )
        cur["pos"] += len(chunk)
        notes: list[str] = []
        if cur["pos"] >= len(cur["messages"]):
            self._staged_checkpoint["processed_files"][cur["sha256"]] = {
                "file_name": cur["file_name"],
                "message_count": len(cur["messages"]),
            }
            notes.append(f"file {cur['file_name']} ({len(cur['messages'])} messages) completed")
            self._current = None
        return FetchResult(
            records=records, has_more=self._current is not None or bool(self._pending), notes=notes
        )

    async def checkpoint(self) -> dict[str, Any]:
        # Only fully imported files are recorded; a partially imported file is re-read on the
        # next run and its already-stored messages are deduplicated by (source_id, external_id).
        return await super().checkpoint()

    async def validate(self, data: RawRecord) -> ValidationResult:
        msg = data.payload.get("message")
        if not isinstance(msg, dict):
            return ValidationResult(["message must be an object"])
        errors = [e.message for e in _MESSAGE_VALIDATOR.iter_errors(msg)]
        if not errors:
            try:
                self._event_time(msg)
            except ValueError as exc:
                errors.append(f"invalid date: {exc}")
        if data.payload.get("chat", {}).get("id") is None:
            errors.append("chat id is missing")
        return ValidationResult(errors)

    def _event_time(self, msg: dict[str, Any]):
        if msg.get("date_unixtime"):
            return parse_time(msg["date_unixtime"])
        return parse_time(msg["date"], assume_tz=getattr(self, "_tz", UTC))

    async def normalize(self, data: RawRecord) -> StandardDocument:
        chat, msg = data.payload["chat"], data.payload["message"]
        if msg.get("type") == "service":
            ctype = ContentType.SERVICE
        elif "photo" in msg:
            ctype = ContentType.PHOTO
        elif msg.get("media_type") in _MEDIA_TYPE_MAP:
            ctype = _MEDIA_TYPE_MAP[msg["media_type"]]
        elif "file" in msg:
            ctype = ContentType.DOCUMENT
        elif "location_information" in msg:
            ctype = ContentType.LOCATION
        elif "poll" in msg:
            ctype = ContentType.POLL
        else:
            ctype = ContentType.TEXT
        attachments = []
        for key in ("photo", "file", "thumbnail"):
            if msg.get(key):
                attachments.append(
                    {
                        "type": key,
                        "path": msg[key],
                        "mime_type": msg.get("mime_type"),
                        "file_size": msg.get("file_size") or msg.get("photo_file_size"),
                    }
                )
        edited = msg.get("edited_unixtime") or msg.get("edited")
        return StandardDocument(
            source_id=self.source_id,
            source_type=SourceType.TELEGRAM_EXPORT,
            external_id=data.external_id,
            content_type=ctype,
            content=flatten_text(msg.get("text")),
            event_time=self._event_time(msg),
            metadata={
                "chat": chat,
                "message_id": msg.get("id"),
                "from": msg.get("from") or msg.get("actor"),
                "from_id": msg.get("from_id") or msg.get("actor_id"),
                "reply_to_message_id": msg.get("reply_to_message_id"),
                "forwarded_from": msg.get("forwarded_from"),
                "action": msg.get("action"),
                "edited_at": parse_time(edited).isoformat() if edited else None,
                "media_type": msg.get("media_type"),
                "attachments": attachments,
                "export_file": data.origin.get("file"),
                "export_file_sha256": data.origin.get("file_sha256"),
                "time_source": "date_unixtime" if msg.get("date_unixtime") else "date",
            },
        )

    async def health_check(self) -> HealthStatus:
        processed = self._committed_checkpoint.get("processed_files") or {}
        detail = "importer ready"
        if self.config.watch_dir:
            root = self.ctx.runtime.get("watch_root")
            try:
                ok = bool(root) and resolve_watch_dir(root, self.config.watch_dir).is_dir()
            except ConnectorConfigError as exc:
                return HealthStatus(ok=False, detail=str(exc))
            if not ok:
                return HealthStatus(ok=False, detail="watch_dir not found")
            detail = "watch_dir reachable"
        return HealthStatus(ok=True, detail=detail, extra={"processed_files": len(processed)})
