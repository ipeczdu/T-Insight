import json
from pathlib import Path

import pytest

from app.connectors import ConnectorError
from app.connectors.json_importer import flatten_text, resolve_watch_dir, validate_export
from app.ingestion.governance import sha256_hex
from app.schemas.enums import ContentType, SourceType
from app.services.storage import LocalStorage
from tests.conftest import FIXTURES
from tests.unit.helpers import make

EXPORT = (FIXTURES / "telegram_export_chat.json").read_bytes()


async def importer(tmp_path: Path, files=None, config=None, checkpoint=None, data=EXPORT):
    storage = LocalStorage(tmp_path / "storage")
    entries = []
    for name in files or []:
        uri = await storage.put(f"raw/imports/{name}", data)
        entries.append({"uri": uri, "sha256": sha256_hex(data), "file_name": name})
    return make(
        "telegram_json_import",
        SourceType.TELEGRAM_EXPORT,
        config or {},
        storage=storage,
        checkpoint=checkpoint,
        runtime={"files": entries, "watch_root": str(tmp_path / "inbox")},
    )


async def drain(c):
    await c.connect()
    out = []
    while True:
        b = await c.fetch()
        out.extend(b.records)
        await c.checkpoint()
        if not b.has_more:
            return out


def test_flatten_text_handles_entity_lists():
    assert flatten_text(["See ", {"type": "link", "text": "x"}, "!"]) == "See x!"
    assert flatten_text(None) == "" and flatten_text("plain") == "plain"


def test_validate_export_accepts_chat_and_account_exports():
    chat = json.loads(EXPORT)
    assert validate_export(chat) == []
    assert validate_export({"chats": {"list": [chat]}}) == []
    assert validate_export({"hello": 1}) != []
    assert validate_export({"messages": "nope"}) != []


async def test_imports_all_messages_and_records_file(tmp_path):
    c = await importer(tmp_path, ["a.json"])
    records = await drain(c)
    assert [r.external_id for r in records] == [f"1987654321:{i}" for i in range(1, 6)]
    cp = await c.checkpoint()
    assert cp["processed_files"][sha256_hex(EXPORT)]["message_count"] == 5


async def test_normalize_maps_types_text_and_times(tmp_path):
    c = await importer(tmp_path, ["a.json"])
    docs = {r.external_id: await c.normalize(r) for r in await drain(c)}
    assert docs["1987654321:1"].content_type == ContentType.SERVICE
    assert docs["1987654321:3"].content == "See https://example.org/report for details."
    assert docs["1987654321:3"].metadata["edited_at"].startswith("2024-03-01T09:10")
    assert docs["1987654321:4"].content_type == ContentType.PHOTO
    assert docs["1987654321:5"].content_type == ContentType.DOCUMENT
    assert int(docs["1987654321:2"].event_time.timestamp()) == 1709283900


async def test_already_processed_file_is_skipped(tmp_path):
    cp = {"processed_files": {sha256_hex(EXPORT): {"file_name": "a.json"}}}
    c = await importer(tmp_path, ["b.json"], checkpoint=cp)
    assert await drain(c) == []
    assert c.skipped_files == ["b.json"]


async def test_paging_within_a_file(tmp_path):
    c = await importer(tmp_path, ["a.json"], config={"page_size": 2})
    await c.connect()
    sizes = []
    while True:
        b = await c.fetch()
        sizes.append(len(b.records))
        if not b.has_more:
            break
    assert sizes == [2, 2, 1]


async def test_tampered_file_fails_sha_check(tmp_path):
    c = await importer(tmp_path, ["a.json"])
    c.ctx.runtime["files"][0]["sha256"] = "0" * 64
    await c.connect()
    with pytest.raises(ConnectorError, match="SHA-256 mismatch"):
        await c.fetch()


async def test_invalid_export_raises(tmp_path):
    c = await importer(tmp_path, ["bad.json"], data=b'{"foo": 1}')
    await c.connect()
    with pytest.raises(ConnectorError, match="not a Telegram export"):
        await c.fetch()


async def test_watch_dir_scan(tmp_path):
    inbox = tmp_path / "inbox" / "exports"
    inbox.mkdir(parents=True)
    (inbox / "x.json").write_bytes(EXPORT)
    c = await importer(tmp_path, config={"watch_dir": "exports"})
    assert len(await drain(c)) == 5


def test_watch_dir_cannot_escape_root(tmp_path):
    with pytest.raises(ConnectorError):
        resolve_watch_dir(str(tmp_path), "../etc")


async def test_naive_dates_use_assumed_timezone(tmp_path):
    data = json.loads(EXPORT)
    for m in data["messages"]:
        m.pop("date_unixtime")
    c = await importer(
        tmp_path,
        ["n.json"],
        config={"assume_timezone": "Asia/Shanghai"},
        data=json.dumps(data).encode(),
    )
    first = await c.normalize((await drain(c))[1])
    assert first.event_time.isoformat() == "2024-03-01T01:05:00+00:00"
