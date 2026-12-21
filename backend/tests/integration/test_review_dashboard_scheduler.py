import asyncio

from app.scheduler.service import SchedulerService
from tests.integration.conftest import create_source, create_task, run_task


async def seeded(client, n=10, **cfg):
    src = await create_source(client, "m", "mock", "mock", {"total_messages": n, **cfg})
    task = await create_task(client, src["id"])
    await run_task(client, task["id"])
    return src, task


async def test_review_flow_and_reopen_on_content_change(client):
    src, task = await seeded(client, 5)
    doc = (await client.get("/api/v1/documents", params={"q": "mock-000000"})).json()["items"][0]
    url = f"/api/v1/documents/{doc['document_id']}/reviews"

    assert (await client.post(url, json={"to_status": "corroborated"})).status_code == 409
    assert (await client.post(url, json={"to_status": "under_review"})).status_code == 201
    assert (await client.post(url, json={"to_status": "corroborated"})).status_code == 409
    r = await client.post(url, json={"to_status": "corroborated", "comment": "matches export"})
    assert r.status_code == 201 and r.json()["reviewer"] == "admin"

    pending = (
        await client.get(
            "/api/v1/documents", params={"verification_status": ["unverified", "under_review"]}
        )
    ).json()
    assert pending["total"] == 4

    # Upstream edit of a corroborated document reopens the review.
    await client.put(
        f"/api/v1/sources/{src['id']}/config",
        json={"config": {"total_messages": 5, "revision": 3, "edit_every": 5}},
    )
    await client.post(f"/api/v1/sync-tasks/{task['id']}/reset-checkpoint", json={})
    await run_task(client, task["id"])
    trace = (await client.get(f"/api/v1/documents/{doc['document_id']}/trace")).json()
    assert trace["document"]["verification_status"] == "under_review"
    assert [(x["reviewer"], x["to_status"]) for x in trace["reviews"]] == [
        ("admin", "under_review"),
        ("admin", "corroborated"),
        ("system", "under_review"),
    ]


async def test_document_filters(client):
    await seeded(client, 30)
    r = await client.get(
        "/api/v1/documents",
        params={
            "event_from": "2024-01-01T00:10:00Z",
            "event_to": "2024-01-01T00:20:00Z",
            "size": 100,
        },
    )
    assert r.json()["total"] == 10
    assert (await client.get("/api/v1/documents", params={"q": "100%_"})).json()["total"] == 0
    assert (await client.get("/api/v1/documents", params={"content_type": "photo"})).json()[
        "total"
    ] == 0


async def test_dashboard_summary(client):
    await seeded(client, 20, duplicate_every=4, invalid_every=10)
    failing = await create_source(client, "f", "mock", "mock", {"fail_on_connect": True})
    await run_task(client, (await create_task(client, failing["id"]))["id"])
    s = (await client.get("/api/v1/dashboard/summary")).json()
    assert (s["source_count"], s["healthy_source_count"], s["task_count"]) == (2, 1, 2)
    assert (s["run_success_count"], s["run_failed_count"]) == (1, 1)
    assert s["document_count"] == 18 and s["pending_review_count"] == 18
    assert s["quality"]["format_error_count"] == 2
    assert s["quality"]["duplicate_rate"] == round(5 / 25, 4)
    assert s["ingestion_trend"][-1]["count"] == 18 and len(s["ingestion_trend"]) == 14
    assert s["source_distribution"][0]["count"] == 18


async def test_scheduler_runs_interval_tasks_and_schedules_retries(app, client):
    ok = await create_source(client, "ok", "mock", "mock", {"total_messages": 3})
    task = await create_task(client, ok["id"], trigger_type="interval", interval_seconds=60)
    bad = await create_source(
        client, "bad", "mock", "mock", {"fail_after_pages": 0, "fail_mode": "network"}
    )
    bad_task = await create_task(client, bad["id"], max_retries=1)

    sched = SchedulerService(app.state.sync_manager, app.state.integrity, integrity_hour=3)
    await sched.start()
    try:
        ids = {j["id"] for j in sched.jobs()}
        assert {task["id"], "integrity-check", "stale-run-recovery"} <= ids
        assert bad_task["id"] not in ids  # manual tasks are not scheduled

        await sched._run_task(task["id"])
        assert (await client.get(f"/api/v1/sync-tasks/{task['id']}")).json()[
            "last_sync_status"
        ] == "success"

        failed = await app.state.sync_manager.start(bad_task["id"], "manual", wait=True)
        assert failed.status == "failed"
        assert any(j["id"] == f"retry-{failed.id}" for j in sched.jobs())

        await client.patch(f"/api/v1/sync-tasks/{task['id']}", json={"enabled": False})
        sched.sync_task_job(
            type(
                "T",
                (),
                {
                    "id": task["id"],
                    "enabled": False,
                    "trigger_type": "interval",
                    "interval_seconds": 60,
                },
            )()
        )
        assert task["id"] not in {j["id"] for j in sched.jobs()}
    finally:
        sched.shutdown()
        app.state.sync_manager.scheduler = None
        await asyncio.sleep(0)
