import pytest

from app.models import NormalizedDocument
from app.schemas.enums import VerificationStatus as V
from app.services.review import InvalidTransition, apply_review
from app.services.storage import LocalStorage, StorageError


def test_review_transitions():
    doc = NormalizedDocument(verification_status=V.UNVERIFIED)
    rec = apply_review(doc, V.UNDER_REVIEW, reviewer="r", comment=None)
    assert rec.from_status == V.UNVERIFIED and doc.verification_status == V.UNDER_REVIEW
    apply_review(doc, V.CORROBORATED, reviewer="r", comment="two sources agree")
    with pytest.raises(InvalidTransition):
        apply_review(doc, V.DISPUTED, reviewer="r", comment="x")


def test_final_decisions_require_comment():
    doc = NormalizedDocument(verification_status=V.UNDER_REVIEW)
    with pytest.raises(InvalidTransition, match="comment"):
        apply_review(doc, V.EXCLUDED, reviewer="r", comment=" ")


async def test_local_storage_roundtrip_and_key_validation(tmp_path):
    s = LocalStorage(tmp_path)
    uri = await s.put("attachments/ab/file", b"data")
    assert uri == "local://attachments/ab/file" and await s.get(uri) == b"data"
    assert await s.exists(uri)
    for bad in ("../x", "attachments/../../x", "other/x", "raw//x"):
        with pytest.raises(StorageError):
            await s.put(bad, b"")
    with pytest.raises(StorageError):
        await s.get("local://raw/../../etc/passwd")
