from datetime import timedelta

from sqlalchemy import func, select

from app.database.base import utcnow
from app.database.session import get_sessionmaker
from app.models import DocumentVersion, NormalizedDocument, RawDocument, SyncRun
from app.schemas.enums import SyncStatus, SyncTrigger
from tests.integration.conftest import create_source, create_task, run_task


async def count(model, *where) -> int:
    async with get_sessionmaker()() as s:
        return (await s.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


async def setup_mock(client, **cfg):
    config = {"total_messages": 50, "page_size": 10, **cfg}
    src = await create_source(client, "mock", "mock", "mock", config)
    task = await create_task(client, src["id"])
    return src, task


async def test_full_sync_then_incremental_then_idempotent_resync(client):
    src, task = await setup_mock(client)
    run = await run_task(client, task["id"])
    assert run["status"] == "success"
    assert (run["fetched_count"], run["inserted_count"], run["pages_processed"]) == (50, 50, 5)
    assert run["checkpoint_after"] == {"offset": 50}

    # Incremental: nothing new -> nothing fetched.
    again = await run_task(client, task["id"])
    assert again["fetched_count"] == 0 and again["checkpoint_before"] == {"offset": 50}

    # New data at the source -> only the delta is fetched.
    await client.put(
        f"/api/v1/sources/{src['id']}/config",
        json={"config": {"total_messages": 65, "page_size": 10}},
    )
    delta = await run_task(client, task["id"])
    assert (delta["fetched_count"], delta["inserted_count"]) == (15, 15)

    # Full re-read after a cursor reset: idempotent, no new rows.
    await client.post(f"/api/v1/sync-tasks/{task['id']}/reset-checkpoint", json={})
    full = await run_task(client, task["id"])
    assert (full["inserted_count"], full["duplicate_count"]) == (0, 65)
    assert await count(NormalizedDocument) == 65
    assert await count(RawDocument) == 65

    t = (await client.get(f"/api/v1/sync-tasks/{task['id']}")).json()
    assert t["last_sync_status"] == "success" and t["last_external_id"] == "mock-000064"


async def test_content_change_creates_new_version_and_keeps_history(client):
    src, task = await setup_mock(client, total_messages=10)
    await run_task(client, task["id"])
    await client.put(
        f"/api/v1/sources/{src['id']}/config",
        json={"config": {"total_messages": 10, "page_size": 10, "revision": 1, "edit_every": 5}},
    )
    await client.post(f"/api/v1/sync-tasks/{task['id']}/reset-checkpoint", json={})
    run = await run_task(client, task["id"])
    assert (run["updated_count"], run["duplicate_count"]) == (2, 8)
    assert await count(DocumentVersion) == 12

    docs = (await client.get("/api/v1/documents", params={"q": "revision 1"})).json()
    assert docs["total"] == 2 and all(d["version"] == 2 for d in docs["items"])
    trace = (await client.get(f"/api/v1/documents/{docs['items'][0]['document_id']}/trace")).json()
    assert [v["version"] for v in trace["versions"]] == [1, 2]
    assert len(trace["raw_documents"]) == 2 and trace["source_name"] == "mock"
    assert "revision 1" not in trace["versions"][0]["content"]


async def test_duplicates_in_a_page_are_counted_not_stored(client):
    _, task = await setup_mock(client, total_messages=10, duplicate_every=2)
    run = await run_task(client, task["id"])
    assert (run["fetched_count"], run["inserted_count"], run["duplicate_count"]) == (15, 10, 5)


async def test_invalid_records_give_partial_success_with_log(client):
    _, task = await setup_mock(client, total_messages=10, invalid_every=5)
    run = await run_task(client, task["id"])
    assert run["status"] == "partial_success" and run["failed_count"] == 2
    detail = (await client.get(f"/api/v1/sync-runs/{run['id']}")).json()
    warnings = [e for e in detail["log"] if e["level"] == "warning"]
    assert {w["external_id"] for w in warnings} == {"mock-000004", "mock-000009"}


async def test_interrupted_run_resumes_from_checkpoint_on_retry(client):
    src, task = await setup_mock(client, fail_after_pages=2)
    run = await run_task(client, task["id"])
    assert run["status"] == "partial_success"
    assert run["inserted_count"] == 20 and run["checkpoint_after"] == {"offset": 20}
    assert "network interruption" in run["error_message"]
    assert await count(NormalizedDocument) == 20

    await client.put(
        f"/api/v1/sources/{src['id']}/config",
        json={"config": {"total_messages": 50, "page_size": 10}},
    )
    r = await client.post(f"/api/v1/sync-runs/{run['id']}/retry?wait=true")
    retry = r.json()
    assert r.status_code == 202 and retry["status"] == "success"
    assert (retry["attempt"], retry["retry_of"]) == (2, run["id"])
    assert retry["checkpoint_before"] == {"offset": 20} and retry["inserted_count"] == 30
    assert await count(NormalizedDocument) == 50


async def test_failure_on_first_page_is_failed_and_cursor_untouched(client):
    _, task = await setup_mock(client, fail_after_pages=0, fail_mode="auth")
    run = await run_task(client, task["id"])
    assert run["status"] == "failed" and run["checkpoint_after"] is None
    t = (await client.get(f"/api/v1/sync-tasks/{task['id']}")).json()
    assert t["last_sync_status"] == "failed" and t["last_checkpoint"] is None
    # successful runs cannot be retried
    ok_src = await create_source(client, "ok", "mock", "mock", {"total_messages": 1})
    ok_task = await create_task(client, ok_src["id"])
    ok_run = await run_task(client, ok_task["id"])
    assert (await client.post(f"/api/v1/sync-runs/{ok_run['id']}/retry")).status_code == 400


async def test_unauthorized_or_disabled_sources_cannot_sync(client):
    src = await create_source(client, "p", "mock", "mock", {}, authorization_status="pending")
    task = await create_task(client, src["id"])
    r = await client.post(f"/api/v1/sync-tasks/{task['id']}/run?wait=true")
    assert r.status_code == 409 and "authorization" in r.json()["detail"]
    await client.patch(
        f"/api/v1/sources/{src['id']}",
        json={"authorization_status": "authorized", "enabled": False},
    )
    r = await client.post(f"/api/v1/sync-tasks/{task['id']}/run?wait=true")
    assert r.status_code == 409 and "disabled" in r.json()["detail"]


async def test_one_running_run_per_task_and_stale_recovery(app, client):
    _, task = await setup_mock(client, total_messages=5)
    async with get_sessionmaker()() as s:
        s.add(
            SyncRun(
                task_id=task["id"],
                source_id=task["source_id"],
                status=SyncStatus.RUNNING,
                trigger=SyncTrigger.SCHEDULED,
                started_at=utcnow() - timedelta(hours=2),
                log=[],
            )
        )
        await s.commit()
    assert (await client.post(f"/api/v1/sync-tasks/{task['id']}/run")).status_code == 409

    recovered = await app.state.sync_manager.recover_stale_runs()
    assert recovered == 1
    runs = (await client.get("/api/v1/sync-runs", params={"status": "failed"})).json()
    assert runs["total"] == 1 and "interrupted" in runs["items"][0]["error_message"]
    assert (await run_task(client, task["id"]))["status"] == "success"


async def test_max_pages_per_run_limits_work_and_next_run_continues(client):
    src = await create_source(client, "m", "mock", "mock", {"total_messages": 50, "page_size": 10})
    task = await create_task(client, src["id"], max_pages_per_run=2)
    first = await run_task(client, task["id"])
    second = await run_task(client, task["id"])
    assert (first["inserted_count"], second["inserted_count"]) == (20, 20)
    assert any(
        "max_pages_per_run" in e["message"]
        for e in (await client.get(f"/api/v1/sync-runs/{first['id']}")).json()["log"]
    )


async def test_run_list_filters_and_paging(client):
    _, task = await setup_mock(client, total_messages=1)
    for _ in range(3):
        await run_task(client, task["id"])
    page = (await client.get("/api/v1/sync-runs", params={"task_id": task["id"], "size": 2})).json()
    assert page["total"] == 3 and len(page["items"]) == 2
