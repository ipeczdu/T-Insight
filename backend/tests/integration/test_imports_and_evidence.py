from pathlib import Path

from tests.conftest import FIXTURES
from tests.integration.conftest import create_source, create_task, run_task

EXPORT = (FIXTURES / "telegram_export_chat.json").read_bytes()


async def upload(client, source_id, data=EXPORT, name="result.json"):
    return await client.post(
        "/api/v1/imports/telegram-json?wait=true",
        data={"source_id": source_id},
        files={"file": (name, data, "application/json")},
    )


async def test_import_upload_dedup_and_trace(client):
    src = await create_source(client, "export", "telegram_export", "telegram_json_import", {})
    r = await upload(client, src["id"])
    assert r.status_code == 202, r.text
    run = r.json()
    assert (run["status"], run["trigger"], run["inserted_count"]) == ("success", "import", 5)

    again = await upload(client, src["id"], name="renamed.json")
    assert again.status_code == 409 and "already imported" in again.json()["detail"]

    docs = (await client.get("/api/v1/documents", params={"source_id": src["id"]})).json()
    assert docs["total"] == 5
    doc = next(d for d in docs["items"] if d["external_id"] == "1987654321:3")
    trace = (await client.get(f"/api/v1/documents/{doc['document_id']}/trace")).json()
    raw = trace["raw_documents"][0]
    assert raw["storage_uri"].startswith("local://raw/imports/")
    assert raw["payload"]["message"]["id"] == 3

    files = (await client.get("/api/v1/evidence-files")).json()
    assert files["total"] == 1 and files["items"][0]["file_name"] == "result.json"


async def test_import_rejects_invalid_files(client):
    src = await create_source(client, "export", "telegram_export", "telegram_json_import", {})
    assert (await upload(client, src["id"], data=b"not json")).status_code == 422
    r = await upload(client, src["id"], data=b'{"some": "json"}')
    assert r.status_code == 422 and r.json()["detail"]["errors"]
    mock = await create_source(client, "m", "mock", "mock", {})
    assert (await upload(client, mock["id"])).status_code == 404


async def test_watch_directory_import(client):
    from tests.conftest import TMP_ROOT

    inbox = Path(TMP_ROOT / "inbox" / "drop")
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "chat.json").write_bytes(EXPORT)
    src = await create_source(
        client, "watch", "telegram_export", "telegram_json_import", {"watch_dir": "drop"}
    )
    task = await create_task(client, src["id"])
    assert (await run_task(client, task["id"]))["inserted_count"] == 5
    second = await run_task(client, task["id"])
    assert second["fetched_count"] == 0
    detail = (await client.get(f"/api/v1/sync-runs/{second['id']}")).json()
    assert any("skipped already imported" in e["message"] for e in detail["log"])


async def test_evidence_upload_dedup_download_and_integrity(app, client):
    files = {"file": ("note.txt", b"evidence bytes", "text/plain")}
    first = await client.post("/api/v1/evidence-files", files=files)
    assert first.status_code == 201
    ev = first.json()
    same = await client.post("/api/v1/evidence-files", files={"file": ("x.txt", b"evidence bytes")})
    assert same.status_code == 200 and same.json()["id"] == ev["id"]

    dl = await client.get(f"/api/v1/evidence-files/{ev['id']}/download")
    assert dl.content == b"evidence bytes" and dl.headers["x-content-sha256"] == ev["sha256"]

    assert (await client.post("/api/v1/system/integrity-check")).json() == {
        "checked": 1,
        "failed": 0,
    }
    # Tamper with the stored object -> integrity check flags it, download refuses it.
    storage = app.state.storage
    path = storage._path(storage._key(ev["storage_uri"]))
    path.write_bytes(b"tampered")
    assert (await client.post("/api/v1/system/integrity-check")).json()["failed"] == 1
    listed = (await client.get("/api/v1/evidence-files")).json()["items"][0]
    assert listed["status"] == "integrity_failed"
    assert (await client.get(f"/api/v1/evidence-files/{ev['id']}/download")).status_code == 409


async def test_evidence_link_to_document(client):
    src = await create_source(client, "m", "mock", "mock", {"total_messages": 1})
    await run_task(client, (await create_task(client, src["id"]))["id"])
    doc = (await client.get("/api/v1/documents")).json()["items"][0]
    r = await client.post(
        "/api/v1/evidence-files",
        data={"document_id": doc["document_id"]},
        files={"file": ("a.bin", b"\x00\x01")},
    )
    assert r.status_code == 201
    linked = (
        await client.get("/api/v1/evidence-files", params={"document_id": doc["document_id"]})
    ).json()
    assert linked["total"] == 1


async def test_upload_size_limit(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_bytes", 10)
    r = await client.post("/api/v1/evidence-files", files={"file": ("big", b"x" * 11)})
    assert r.status_code == 413
