from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.ingestion.governance import (
    apply_governance,
    clean_text,
    mask_pii,
    parse_time,
    payload_hash,
)
from app.schemas.document import StandardDocument
from app.schemas.enums import ContentType, SourceType
from tests.unit.helpers import SOURCE_ID


def doc(**kw) -> StandardDocument:
    base = dict(source_id=SOURCE_ID, source_type=SourceType.MOCK, external_id="x", content="hi")
    return StandardDocument(**{**base, **kw})


def test_payload_hash_ignores_key_order():
    assert payload_hash({"a": 1, "b": [1, 2]}) == payload_hash({"b": [1, 2], "a": 1})
    assert payload_hash({"a": 1}) != payload_hash({"a": 2})


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1709283600, datetime(2024, 3, 1, 9, 0, tzinfo=UTC)),
        ("1709283600", datetime(2024, 3, 1, 9, 0, tzinfo=UTC)),
        ("2024-03-01T09:00:00Z", datetime(2024, 3, 1, 9, 0, tzinfo=UTC)),
        ("2024-03-01T17:00:00+08:00", datetime(2024, 3, 1, 9, 0, tzinfo=UTC)),
        (None, None),
    ],
)
def test_parse_time(value, expected):
    assert parse_time(value) == expected


def test_parse_time_naive_uses_assumed_timezone():
    tz = timezone(timedelta(hours=8))
    assert parse_time("2024-03-01T17:00:00", assume_tz=tz) == datetime(2024, 3, 1, 9, tzinfo=UTC)


def test_parse_time_rejects_garbage():
    with pytest.raises(ValueError):
        parse_time("not-a-date")


def test_clean_text_strips_nul_and_normalizes_newlines():
    assert clean_text("a\x00b\r\nc\rd") == "ab\nc\nd"


def test_mask_pii_masks_email_and_phone_but_not_dates():
    text = "mail a.b@example.org or call +86 138 0013 8000 on 2024-03-01 10:00:00, id 12345"
    masked, n = mask_pii(text)
    assert "[email]" in masked and "[phone]" in masked
    assert "2024-03-01 10:00:00" in masked and "12345" in masked
    assert n == 2


def test_apply_governance_sets_hash_quality_and_utc():
    d = apply_governance(doc(content="  ", event_time=datetime(2024, 1, 1, 8, 0)))
    assert d.content_hash and len(d.content_hash) == 64
    assert d.metadata["quality"]["empty_content"] is True
    assert d.event_time.tzinfo is UTC


def test_content_hash_changes_with_content_and_type_only():
    a = apply_governance(doc(content="x", metadata={"author": "a"}))
    b = apply_governance(doc(content="x", metadata={"author": "b"}))
    c = apply_governance(doc(content="y"))
    d = apply_governance(doc(content="x", content_type=ContentType.PHOTO))
    assert a.content_hash == b.content_hash
    assert len({a.content_hash, c.content_hash, d.content_hash}) == 3


def test_masking_is_optional():
    assert apply_governance(doc(content="x@y.com")).content == "x@y.com"
    assert apply_governance(doc(content="x@y.com"), mask=True).content == "[email]"
