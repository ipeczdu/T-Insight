import pytest

from tests.integration.conftest import MOCK_BASE, create_source, create_task, run_task

SECRET = "webhook-secret-for-tests"


@pytest.fixture
def telegram_env(monkeypatch, fake_telegram):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", fake_telegram.token)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)


async def rest_source(client):
    cfg = {
        "base_url": MOCK_BASE,
        "endpoint": "/messages",
        "items_field": "items",
        "pagination": {"type": "cursor", "page_size": 50},
        "mapping": {"metadata_fields": ["author", "topic", "revision"]},
    }
    src = await create_source(client, "mock-rest", "rest_api", "rest_api", cfg)
    return src, await create_task(client, src["id"])


async def test_rest_connector_end_to_end_incremental(client):
    _, task = await rest_source(client)
    first = await run_task(client, task["id"])
    assert (first["status"], first["inserted_count"], first["pages_processed"]) == (
        "success",
        120,
        3,
    )
    assert first["checkpoint_after"] == {"cursor": "100"}

    await client.post(f"{MOCK_BASE.removeprefix('http://mock.local')}/messages", json={"count": 30})
    second = await run_task(client, task["id"])
    # Re-reads the last page (20 duplicates) and picks up the 30 appended messages.
    assert (second["inserted_count"], second["duplicate_count"]) == (30, 20)

    await client.patch("/api/v1/mock/messages/mock-000003", json={"content": "edited upstream"})
    await client.post(f"/api/v1/sync-tasks/{task['id']}/reset-checkpoint", json={})
    third = await run_task(client, task["id"])
    assert (third["updated_count"], third["inserted_count"]) == (1, 0)
    doc = (await client.get("/api/v1/documents", params={"q": "edited upstream"})).json()["items"][
        0
    ]
    assert doc["version"] == 2 and doc["metadata"]["revision"] == 1


async def test_rest_api_errors_mark_run_failed_transient(client):
    _, task = await rest_source(client)
    await client.post("/api/v1/mock/fail", json={"times": 1, "status": 503})
    run = await run_task(client, task["id"])
    assert run["status"] == "failed" and "503" in run["error_message"]
    detail = (await client.get(f"/api/v1/sync-runs/{run['id']}")).json()
    assert detail["log"][0]["transient"] is True
    retry = (await client.post(f"/api/v1/sync-runs/{run['id']}/retry?wait=true")).json()
    assert retry["status"] == "success" and retry["inserted_count"] == 120


async def telegram_source(client, **cfg):
    return await create_source(client, "tg-bot", "telegram_bot", "telegram_bot", cfg)


async def test_telegram_polling(client, fake_telegram, telegram_env):
    src = await telegram_source(client)
    task = await create_task(client, src["id"])
    fake_telegram.add_message(100, -1001, 1, "first")
    fake_telegram.add_message(101, -1001, 2, "second")
    fake_telegram.add_message(102, -1001, 1, "first (edited)", kind="edited_message")
    run = await run_task(client, task["id"])
    assert (run["inserted_count"], run["updated_count"]) == (2, 1)
    assert run["checkpoint_after"] == {"last_update_id": 102}

    run2 = await run_task(client, task["id"])
    assert run2["fetched_count"] == 0
    assert fake_telegram.calls[-1] == (
        "getUpdates",
        {
            "timeout": 0,
            "limit": 100,
            "offset": 103,
            "allowed_updates": ["message", "edited_message", "channel_post", "edited_channel_post"],
        },
    )

    health = (await client.post(f"/api/v1/sources/{src['id']}/health")).json()
    assert health["ok"] and health["extra"]["username"] == "tinsight_test_bot"


async def test_telegram_webhook(client, fake_telegram, telegram_env):
    src = await telegram_source(client, allowed_chat_ids=[-1001])
    url = f"/api/v1/webhooks/telegram/{src['id']}"
    upd = fake_telegram.add_message(500, -1001, 9, "via webhook")

    no_auth = {"Authorization": ""}
    assert (await client.post(url, json=upd, headers=no_auth)).status_code == 403
    bad = {"X-Telegram-Bot-Api-Secret-Token": "nope"}
    assert (await client.post(url, json=upd, headers=bad)).status_code == 403

    hdr = {"X-Telegram-Bot-Api-Secret-Token": SECRET}
    r = await client.post(url, json=upd, headers=hdr)
    assert r.status_code == 200 and r.json()["status"] == "success"
    # Redelivery of the same update_id is acknowledged without processing.
    assert (await client.post(url, json=upd, headers=hdr)).json()["duplicate"] is True

    edit = fake_telegram.add_message(501, -1001, 9, "via webhook (edited)", kind="edited_message")
    assert (await client.post(url, json=edit, headers=hdr)).json()["status"] == "success"
    other_chat = fake_telegram.add_message(502, -2002, 1, "not allowed")
    assert "ignored" in (await client.post(url, json=other_chat, headers=hdr)).json()

    docs = (await client.get("/api/v1/documents", params={"source_id": src["id"]})).json()
    assert docs["total"] == 1 and docs["items"][0]["version"] == 2
    assert docs["items"][0]["metadata"]["edited"] is True

    tasks = (await client.get("/api/v1/sync-tasks", params={"source_id": src["id"]})).json()
    assert tasks[0]["last_checkpoint"] == {"last_update_id": 501}
    assert (await client.post(url, content=b"{", headers=hdr)).status_code == 400


async def test_webhook_rejected_when_secret_not_configured(client, fake_telegram, monkeypatch):
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    src = await telegram_source(client)
    r = await client.post(
        f"/api/v1/webhooks/telegram/{src['id']}",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": ""},
    )
    assert r.status_code == 403


async def test_webhook_unknown_source_is_404(client):
    r = await client.post(
        "/api/v1/webhooks/telegram/00000000-0000-0000-0000-000000000000", json={"update_id": 1}
    )
    assert r.status_code == 404
