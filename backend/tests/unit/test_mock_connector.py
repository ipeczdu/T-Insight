import pytest

from app.connectors import ConnectorError
from app.schemas.enums import SourceType
from tests.unit.helpers import make


def mock(config: dict, checkpoint=None):
    return make("mock", SourceType.MOCK, config, checkpoint=checkpoint)


async def drain(connector) -> list:
    await connector.connect()
    records = []
    while True:
        batch = await connector.fetch()
        records.extend(batch.records)
        await connector.checkpoint()
        if not batch.has_more:
            return records


async def test_pages_and_checkpoint():
    c = mock({"total_messages": 25, "page_size": 10})
    await c.connect()
    b1 = await c.fetch()
    assert len(b1.records) == 10 and b1.has_more
    assert await c.checkpoint() == {"offset": 10}
    b2, b3 = await c.fetch(), await c.fetch()
    assert len(b2.records) == 10 and len(b3.records) == 5 and not b3.has_more
    assert await c.checkpoint() == {"offset": 25}


async def test_resume_from_checkpoint_only_returns_new_records():
    records = await drain(mock({"total_messages": 30, "page_size": 10}, checkpoint={"offset": 25}))
    assert [r.external_id for r in records] == [f"mock-{n:06d}" for n in range(25, 30)]


async def test_deterministic_content():
    a = await drain(mock({"total_messages": 5}))
    b = await drain(mock({"total_messages": 5}))
    assert [r.payload for r in a] == [r.payload for r in b]


async def test_duplicates_and_invalid_records():
    c = mock({"total_messages": 10, "page_size": 10, "duplicate_every": 5, "invalid_every": 5})
    records = await drain(c)
    assert len(records) == 12
    results = [await c.validate(r) for r in records]
    assert sum(not r.ok for r in results) == 2


async def test_revision_changes_content_of_every_nth_message():
    base = await drain(mock({"total_messages": 4}))
    edited = await drain(mock({"total_messages": 4, "revision": 2, "edit_every": 2}))
    changed = [a.external_id for a, b in zip(base, edited, strict=True) if a.payload != b.payload]
    assert changed == ["mock-000000", "mock-000002"]


async def test_failure_injection_after_pages():
    c = mock({"total_messages": 50, "page_size": 10, "fail_after_pages": 2})
    await c.connect()
    await c.fetch()
    await c.fetch()
    with pytest.raises(ConnectorError) as exc:
        await c.fetch()
    assert exc.value.transient


async def test_normalize_produces_standard_document():
    c = mock({"total_messages": 1})
    (record,) = await drain(c)
    d = await c.normalize(record)
    assert d.external_id == "mock-000000" and d.event_time is not None
    assert d.metadata["synthetic"] is True
