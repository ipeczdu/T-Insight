"""Telegram webhook receiver (doc sections 4.2 and 5.2, event-driven sync).

Register with Telegram (once per bot):
    POST https://api.telegram.org/bot<TOKEN>/setWebhook
         url=https://<host>/api/v1/webhooks/telegram/<source_id>
         secret_token=<value of the env var named by webhook_secret_env>
         allowed_updates=["message","edited_message","channel_post","edited_channel_post"]

Authentication is the X-Telegram-Bot-Api-Secret-Token header (constant-time compared).
Non-2xx responses make Telegram redeliver; redelivery is harmless because storage is idempotent.
"""

import hmac
import json
import logging
import uuid

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import ManagerDep, SessionDep
from app.connectors import ConnectorContext, build_connector
from app.connectors.telegram_bot import TelegramBotConnector
from app.models import SourceRegistry, SyncTask
from app.schemas.enums import SyncTrigger, TaskTriggerType

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
logger = logging.getLogger(__name__)

MAX_UPDATE_BYTES = 1024 * 1024


@router.post("/telegram/{source_id}")
async def telegram_webhook(
    source_id: uuid.UUID, request: Request, session: SessionDep, manager: ManagerDep
) -> dict:
    source = await session.get(SourceRegistry, source_id)
    if source is None or source.connector_type != TelegramBotConnector.connector_type:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")

    ctx = ConnectorContext(
        source_id=source.id,
        source_type=source.source_type,
        config=source.config.config if source.config else {},
    )
    connector: TelegramBotConnector = build_connector(source.connector_type, ctx)  # type: ignore[assignment]
    expected = connector.secret(connector.config.webhook_secret_env, required=False)
    supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid webhook secret")

    if not source.enabled:
        return {"ok": True, "ignored": "source disabled"}

    body = await request.body()
    if len(body) > MAX_UPDATE_BYTES:
        raise HTTPException(413, "update too large")
    try:
        update = json.loads(body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid JSON") from exc
    if not isinstance(update, dict) or not isinstance(update.get("update_id"), int):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "not a Telegram update")

    task = (
        (
            await session.execute(
                select(SyncTask)
                .where(SyncTask.source_id == source_id)
                .order_by(SyncTask.created_at)
            )
        )
        .scalars()
        .first()
    )
    if task is None:
        task = SyncTask(
            source_id=source_id,
            name=f"{source.name} webhook",
            trigger_type=TaskTriggerType.MANUAL,
            interval_seconds=None,
        )
        session.add(task)
        await session.commit()
        await session.refresh(task)

    last = (task.last_checkpoint or {}).get("last_update_id")
    if isinstance(last, int) and update["update_id"] <= last:
        return {"ok": True, "duplicate": True}

    records = connector.records_from_update(update)
    if not records:
        return {"ok": True, "ignored": "no message or chat not allowed"}

    await session.commit()  # end the read transaction before the pipeline runs
    run = await manager.executor.execute_records(
        task.id,
        SyncTrigger.WEBHOOK,
        records,
        cursor={"last_update_id": update["update_id"]},
        exclusive=False,
    )
    return {"ok": True, "run_id": str(run.id), "status": run.status.value}
