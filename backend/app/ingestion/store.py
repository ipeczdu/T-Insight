"""Deduplicate + store stage of the pipeline (doc sections 5.1 and 5.4).

Idempotency rules:
* raw_documents: UNIQUE(source_id, external_id, payload_sha256) -> an identical payload
  received twice (redelivered webhook, re-read page) is archived once.
* normalized_documents: UNIQUE(source_id, external_id) -> one live document per record.
  Same content_hash -> duplicate (no write). Different content_hash -> new version, the
  previous content stays in document_versions.
"""

import uuid
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.base import utcnow
from app.ingestion.governance import payload_hash
from app.models import DocumentVersion, NormalizedDocument, RawDocument, ReviewRecord
from app.schemas.document import RawRecord, StandardDocument
from app.schemas.enums import ProcessingStatus, VerificationStatus


class StoreOutcome(StrEnum):
    INSERTED = "inserted"
    UPDATED = "updated"
    DUPLICATE = "duplicate"


# Content changed after a human decision -> the decision no longer covers the new content.
_REOPEN_ON_CHANGE = {VerificationStatus.CORROBORATED, VerificationStatus.DISPUTED}


async def archive_raw(
    session: AsyncSession, source_id: uuid.UUID, run_id: uuid.UUID | None, record: RawRecord
) -> uuid.UUID:
    sha = payload_hash(record.payload)
    stmt = (
        pg_insert(RawDocument)
        .values(
            id=uuid.uuid4(),
            source_id=source_id,
            sync_run_id=run_id,
            external_id=record.external_id,
            payload=record.payload,
            payload_sha256=sha,
            storage_uri=record.origin.get("storage_uri"),
            received_at=utcnow(),
        )
        .on_conflict_do_nothing(index_elements=["source_id", "external_id", "payload_sha256"])
        .returning(RawDocument.id)
    )
    raw_id = (await session.execute(stmt)).scalar_one_or_none()
    if raw_id is None:
        raw_id = (
            await session.execute(
                select(RawDocument.id).where(
                    RawDocument.source_id == source_id,
                    RawDocument.external_id == record.external_id,
                    RawDocument.payload_sha256 == sha,
                )
            )
        ).scalar_one()
    return raw_id


async def store_document(
    session: AsyncSession,
    *,
    run_id: uuid.UUID | None,
    record: RawRecord,
    doc: StandardDocument,
) -> tuple[StoreOutcome, uuid.UUID]:
    assert doc.content_hash, "apply_governance() must run before store_document()"
    raw_id = await archive_raw(session, doc.source_id, run_id, record)

    existing = await _lock_existing(session, doc)
    if existing is None:
        new_id = uuid.uuid4()
        now = utcnow()
        stmt = (
            pg_insert(NormalizedDocument)
            .values(
                document_id=new_id,
                source_id=doc.source_id,
                source_type=doc.source_type,
                external_id=doc.external_id,
                content_type=doc.content_type,
                content=doc.content,
                event_time=doc.event_time,
                ingestion_time=now,
                updated_at=now,
                content_hash=doc.content_hash,
                verification_status=VerificationStatus.UNVERIFIED,
                processing_status=ProcessingStatus.PENDING,
                metadata_=doc.metadata,
                version=1,
                raw_document_id=raw_id,
                last_sync_run_id=run_id,
            )
            .on_conflict_do_nothing(index_elements=["source_id", "external_id"])
            .returning(NormalizedDocument.document_id)
        )
        inserted = (await session.execute(stmt)).scalar_one_or_none()
        if inserted is not None:
            session.add(_version_row(new_id, 1, doc, raw_id, run_id))
            return StoreOutcome.INSERTED, new_id
        # Lost a race with a concurrent writer: fall through to the update path.
        existing = await _lock_existing(session, doc)
        assert existing is not None

    if existing.content_hash == doc.content_hash:
        return StoreOutcome.DUPLICATE, existing.document_id

    existing.version += 1
    existing.content_type = doc.content_type
    existing.content = doc.content
    existing.event_time = doc.event_time
    existing.content_hash = doc.content_hash
    existing.metadata_ = doc.metadata
    existing.raw_document_id = raw_id
    existing.last_sync_run_id = run_id
    existing.processing_status = ProcessingStatus.PENDING
    if existing.verification_status in _REOPEN_ON_CHANGE:
        session.add(
            ReviewRecord(
                document_id=existing.document_id,
                reviewer="system",
                from_status=existing.verification_status,
                to_status=VerificationStatus.UNDER_REVIEW,
                comment=f"content changed (version {existing.version}); review reopened",
            )
        )
        existing.verification_status = VerificationStatus.UNDER_REVIEW
    session.add(_version_row(existing.document_id, existing.version, doc, raw_id, run_id))
    return StoreOutcome.UPDATED, existing.document_id


async def _lock_existing(session: AsyncSession, doc: StandardDocument) -> NormalizedDocument | None:
    return (
        await session.execute(
            select(NormalizedDocument)
            .where(
                NormalizedDocument.source_id == doc.source_id,
                NormalizedDocument.external_id == doc.external_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()


def _version_row(
    document_id: uuid.UUID,
    version: int,
    doc: StandardDocument,
    raw_id: uuid.UUID,
    run_id: uuid.UUID | None,
) -> DocumentVersion:
    return DocumentVersion(
        document_id=document_id,
        version=version,
        content_type=doc.content_type,
        content=doc.content,
        content_hash=doc.content_hash,
        metadata_=doc.metadata,
        event_time=doc.event_time,
        raw_document_id=raw_id,
        sync_run_id=run_id,
    )
