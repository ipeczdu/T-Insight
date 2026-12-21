import json

import httpx
import pytest

from app.connectors import ConnectorAuthError, ConnectorError
from app.schemas.enums import ContentType, SourceType
from tests.unit.helpers import make

TOKEN = "999:SECRET-TOKEN"
ENV = {"TELEGRAM_BOT_TOKEN": TOKEN}


def tg(config=None, handler=None, checkpoint=None):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler)) if handler else None
    return make(
        "telegram_bot",
        SourceType.TELEGRAM_BOT,
        config or {},
        env=ENV,
        http_client=client,
        checkpoint=checkpoint,
    )


def update(uid, kind="message", chat_id=-100123, message_id=7, **msg):
    body = {
        "message_id": message_id,
        "date": 1709283600,
        "chat": {"id": chat_id, "type": "supergroup", "title": "G"},
        "from": {"id": 1, "is_bot": False, "username": "u"},
        **msg,
    }
    return {"update_id": uid, kind: body}


def test_records_from_update_keys_by_chat_and_message():
    c = tg()
    (r,) = c.records_from_update(update(10, text="hi"))
    assert r.external_id == "-100123:7" and r.origin == {"update_id": 10, "kind": "message"}
    (e,) = c.records_from_update(
        update(11, kind="edited_message", text="hi2", edit_date=1709283700)
    )
    assert e.external_id == r.external_id  # edit -> same document, new version


def test_non_message_and_disallowed_chats_are_ignored():
    c = tg({"allowed_chat_ids": [-100999]})
    assert c.records_from_update(update(1, text="x")) == []
    assert c.records_from_update({"update_id": 2, "my_chat_member": {}}) == []
    assert len(c.records_from_update(update(3, chat_id=-100999, text="x"))) == 1


async def test_validate_and_normalize_text_and_media():
    c = tg()
    (r,) = c.records_from_update(update(5, text="hello"))
    assert (await c.validate(r)).ok
    d = await c.normalize(r)
    assert d.content == "hello" and d.content_type == ContentType.TEXT
    assert d.metadata["chat"]["id"] == -100123 and d.metadata["edited"] is False

    photo = update(
        6,
        caption="pic",
        photo=[
            {"file_id": "a", "file_unique_id": "ua", "file_size": 10, "width": 90},
            {"file_id": "b", "file_unique_id": "ub", "file_size": 99, "width": 800},
        ],
    )
    (pr,) = c.records_from_update(photo)
    pd = await c.normalize(pr)
    assert pd.content_type == ContentType.PHOTO and pd.content == "pic"
    assert pd.metadata["attachments"][0]["file_unique_id"] == "ub"


async def test_edited_message_uses_edit_date():
    c = tg()
    (r,) = c.records_from_update(
        update(5, kind="edited_channel_post", text="x", edit_date=1709290000)
    )
    d = await c.normalize(r)
    assert int(d.event_time.timestamp()) == 1709290000 and d.metadata["edited"] is True


async def test_validate_reports_errors():
    c = tg()
    (r,) = c.records_from_update(update(5, text="x"))
    r.payload["message"]["date"] = "yesterday"
    assert "message.date must be a unix timestamp" in (await c.validate(r)).errors


async def test_polling_uses_offset_and_advances_cursor():
    seen = []

    def handler(request: httpx.Request):
        params = json.loads(request.content)
        seen.append(params.get("offset"))
        result = [update(41, text="a", message_id=1), update(42, text="b", message_id=2)]
        return httpx.Response(200, json={"ok": True, "result": result})

    c = tg(handler=handler, checkpoint={"last_update_id": 40})
    await c.connect()
    batch = await c.fetch()
    assert seen == [41] and len(batch.records) == 2 and not batch.has_more
    assert await c.checkpoint() == {"last_update_id": 42}


async def test_conflict_when_webhook_active_is_not_transient():
    def handler(_):
        return httpx.Response(
            409, json={"ok": False, "error_code": 409, "description": "Conflict: webhook is active"}
        )

    c = tg(handler=handler)
    with pytest.raises(ConnectorError) as exc:
        await c.fetch()
    assert not exc.value.transient and "409" in str(exc.value)


async def test_bad_token_raises_auth_error():
    c = tg(handler=lambda _: httpx.Response(401, json={"ok": False, "error_code": 401}))
    with pytest.raises(ConnectorAuthError):
        await c.health_check()


async def test_network_errors_never_leak_the_token():
    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    c = tg(handler=handler)
    with pytest.raises(ConnectorError) as exc:
        await c.fetch()
    assert TOKEN not in str(exc.value) and exc.value.transient


async def test_missing_token_env_is_config_error():
    c = make("telegram_bot", SourceType.TELEGRAM_BOT, {}, env={})
    with pytest.raises(ConnectorError) as exc:
        await c.connect()
    assert "TELEGRAM_BOT_TOKEN" in str(exc.value) and not exc.value.transient
