"""Telegram Bot API connector (doc section 4.2).

Only uses the official Bot API, so it only sees what the bot itself is permitted to see:
messages in groups/channels where the bot is a member/admin, subject to privacy mode.

Two ingestion modes:
* webhook: Telegram POSTs updates to /api/v1/webhooks/telegram/{source_id}; the receiver
  calls records_from_update() and the shared pipeline.
* polling: fetch() calls getUpdates with offset = last_update_id + 1 (local testing only;
  Telegram rejects getUpdates while a webhook is set).

Dedup: update_id is the cursor; the stored record key is "{chat_id}:{message_id}" so edits
of the same message become new versions of the same document.
"""

from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.connectors.base import (
    BaseConnector,
    ConnectorAuthError,
    ConnectorError,
    FetchResult,
    HealthStatus,
    ValidationResult,
)
from app.connectors.registry import register_connector
from app.ingestion.governance import parse_time
from app.schemas.document import RawRecord, StandardDocument
from app.schemas.enums import ContentType, SourceType

MESSAGE_KINDS = ("message", "edited_message", "channel_post", "edited_channel_post")

_MEDIA_TYPES: list[tuple[str, ContentType]] = [
    ("photo", ContentType.PHOTO),
    ("video", ContentType.VIDEO),
    ("animation", ContentType.VIDEO),
    ("video_note", ContentType.VIDEO),
    ("audio", ContentType.AUDIO),
    ("voice", ContentType.VOICE),
    ("document", ContentType.DOCUMENT),
    ("sticker", ContentType.STICKER),
    ("location", ContentType.LOCATION),
    ("venue", ContentType.LOCATION),
    ("poll", ContentType.POLL),
]

_SERVICE_KEYS = (
    "new_chat_members",
    "left_chat_member",
    "new_chat_title",
    "new_chat_photo",
    "delete_chat_photo",
    "pinned_message",
    "group_chat_created",
    "supergroup_chat_created",
    "channel_chat_created",
    "migrate_to_chat_id",
)


class TelegramBotConfig(BaseModel):
    bot_token_env: str = Field(default="TELEGRAM_BOT_TOKEN", min_length=1)
    # Env var holding the secret Telegram echoes in X-Telegram-Bot-Api-Secret-Token.
    webhook_secret_env: str = Field(default="TELEGRAM_WEBHOOK_SECRET", min_length=1)
    # Data minimization: when non-empty, updates from other chats are dropped.
    allowed_chat_ids: list[int] = Field(default_factory=list)
    allowed_updates: list[str] = Field(default_factory=lambda: list(MESSAGE_KINDS))
    api_base_url: str = "https://api.telegram.org"
    poll_limit: int = Field(default=100, ge=1, le=100)
    mask_pii: bool = False


def extract_message(update: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    for kind in MESSAGE_KINDS:
        msg = update.get(kind)
        if isinstance(msg, dict):
            return kind, msg
    return None


def _attachments(msg: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key, _ctype in _MEDIA_TYPES:
        value = msg.get(key)
        if not value:
            continue
        if key == "photo" and isinstance(value, list):
            value = max(value, key=lambda p: p.get("file_size") or p.get("width", 0))
        if isinstance(value, dict) and "file_id" in value:
            out.append(
                {
                    "type": key,
                    "file_id": value.get("file_id"),
                    "file_unique_id": value.get("file_unique_id"),
                    "file_name": value.get("file_name"),
                    "mime_type": value.get("mime_type"),
                    "file_size": value.get("file_size"),
                }
            )
    return out


def _content_type(msg: dict[str, Any]) -> ContentType:
    for key, ctype in _MEDIA_TYPES:
        if msg.get(key):
            return ctype
    if "text" in msg:
        return ContentType.TEXT
    if any(k in msg for k in _SERVICE_KEYS):
        return ContentType.SERVICE
    return ContentType.OTHER


@register_connector
class TelegramBotConnector(BaseConnector):
    connector_type = "telegram_bot"
    source_type = SourceType.TELEGRAM_BOT
    description = "Official Telegram Bot API: webhook (production) or getUpdates polling (testing)."
    config_model = TelegramBotConfig
    supports_polling = True
    supports_webhook = True

    config: TelegramBotConfig

    # -- helpers -------------------------------------------------------------------------
    def _url(self, method: str) -> str:
        token = self.secret(self.config.bot_token_env)
        return f"{self.config.api_base_url.rstrip('/')}/bot{token}/{method}"

    async def _call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        try:
            resp = await self.http().post(self._url(method), json=params or {}, timeout=30)
        except httpx.HTTPError as exc:
            # Do not include str(exc): it contains the URL, which contains the bot token.
            raise ConnectorError(f"telegram {method}: {type(exc).__name__}") from None
        try:
            body = resp.json()
        except ValueError:
            raise ConnectorError(
                f"telegram {method}: non-JSON response ({resp.status_code})"
            ) from None
        if resp.status_code == 401:
            raise ConnectorAuthError("telegram: bot token rejected (401)")
        if not body.get("ok"):
            code = body.get("error_code", resp.status_code)
            desc = str(body.get("description", ""))[:200]
            transient = code == 429 or code >= 500
            raise ConnectorError(f"telegram {method}: {code} {desc}", transient=transient)
        return body.get("result")

    def is_allowed_chat(self, chat_id: int | None) -> bool:
        return not self.config.allowed_chat_ids or chat_id in self.config.allowed_chat_ids

    def records_from_update(self, update: dict[str, Any]) -> list[RawRecord]:
        """Map one Bot API Update to zero or one RawRecord (non-message updates are ignored)."""
        found = extract_message(update)
        if found is None:
            return []
        kind, msg = found
        chat_id = (msg.get("chat") or {}).get("id")
        if not self.is_allowed_chat(chat_id):
            return []
        external_id = f"{chat_id}:{msg.get('message_id')}"
        return [
            RawRecord(
                external_id=external_id,
                payload=update,
                origin={"update_id": update.get("update_id"), "kind": kind},
            )
        ]

    # -- contract ------------------------------------------------------------------------
    async def connect(self) -> None:
        self.secret(self.config.bot_token_env)

    async def fetch(self) -> FetchResult:
        last = self._staged_checkpoint.get("last_update_id")
        params: dict[str, Any] = {
            "timeout": 0,
            "limit": self.config.poll_limit,
            "allowed_updates": self.config.allowed_updates,
        }
        if last is not None:
            params["offset"] = int(last) + 1
        updates = await self._call("getUpdates", params) or []
        records: list[RawRecord] = []
        max_id = last
        for upd in updates:
            uid = upd.get("update_id")
            if isinstance(uid, int) and (max_id is None or uid > max_id):
                max_id = uid
            records.extend(self.records_from_update(upd))
        if max_id is not None:
            self._staged_checkpoint = {"last_update_id": max_id}
        skipped = len(updates) - len(records)
        notes = (
            [f"{skipped} update(s) ignored (non-message or chat not allowed)"] if skipped else []
        )
        return FetchResult(
            records=records, has_more=len(updates) >= self.config.poll_limit, notes=notes
        )

    async def validate(self, data: RawRecord) -> ValidationResult:
        errors: list[str] = []
        upd = data.payload
        if not isinstance(upd.get("update_id"), int):
            errors.append("update_id must be an integer")
        found = extract_message(upd)
        if found is None:
            errors.append("update has no message payload")
            return ValidationResult(errors)
        _, msg = found
        if not isinstance(msg.get("message_id"), int):
            errors.append("message.message_id must be an integer")
        if not isinstance((msg.get("chat") or {}).get("id"), int):
            errors.append("message.chat.id must be an integer")
        if not isinstance(msg.get("date"), int):
            errors.append("message.date must be a unix timestamp")
        return ValidationResult(errors)

    async def normalize(self, data: RawRecord) -> StandardDocument:
        kind, msg = extract_message(data.payload)  # type: ignore[misc]
        chat = msg.get("chat") or {}
        sender = msg.get("from") or {}
        sender_chat = msg.get("sender_chat") or {}
        edited = kind.startswith("edited_")
        event_ts = msg.get("edit_date") if edited and msg.get("edit_date") else msg.get("date")
        metadata: dict[str, Any] = {
            "update_id": data.payload.get("update_id"),
            "update_kind": kind,
            "edited": edited,
            "original_date": parse_time(msg.get("date")).isoformat(),
            "chat": {
                "id": chat.get("id"),
                "type": chat.get("type"),
                "title": chat.get("title"),
                "username": chat.get("username"),
            },
            "message_id": msg.get("message_id"),
            "sender": (
                {
                    "id": sender.get("id"),
                    "username": sender.get("username"),
                    "is_bot": sender.get("is_bot"),
                }
                if sender
                else {"chat_id": sender_chat.get("id"), "title": sender_chat.get("title")}
                if sender_chat
                else None
            ),
            "reply_to_message_id": (msg.get("reply_to_message") or {}).get("message_id"),
            "media_group_id": msg.get("media_group_id"),
            "entities": msg.get("entities") or msg.get("caption_entities") or [],
            "attachments": _attachments(msg),
        }
        return StandardDocument(
            source_id=self.source_id,
            source_type=SourceType.TELEGRAM_BOT,
            external_id=data.external_id,
            content_type=_content_type(msg),
            content=msg.get("text") or msg.get("caption") or "",
            event_time=parse_time(event_ts),
            metadata=metadata,
        )

    async def health_check(self) -> HealthStatus:
        me = await self._call("getMe")
        info = await self._call("getWebhookInfo")
        return HealthStatus(
            ok=True,
            detail=f"bot @{me.get('username')} reachable",
            extra={
                "bot_id": me.get("id"),
                "username": me.get("username"),
                "can_read_all_group_messages": me.get("can_read_all_group_messages"),
                "webhook_set": bool((info or {}).get("url")),
                "pending_update_count": (info or {}).get("pending_update_count"),
                "last_error_message": (info or {}).get("last_error_message"),
            },
        )
