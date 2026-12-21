"""Documents: search/filter, provenance trace, and human review (doc 5.1 review queue, 6.3)."""

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select

from app.api.deps import PrincipalDep, SessionDep
from app.models import (
    DocumentVersion,
    NormalizedDocument,
    RawDocument,
    ReviewRecord,
    SourceRegistry,
)
from app.schemas.common import Page
from app.schemas.document import (
    DocumentOut,
    DocumentTrace,
    DocumentVersionOut,
    RawDocumentOut,
    ReviewIn,
    ReviewOut,
)
from app.schemas.enums import ContentType, SourceType, VerificationStatus
from app.services.audit import record_audit
from app.services.review import InvalidTransition, apply_review

router = APIRouter(prefix="/documents", tags=["documents"])


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("", response_model=Page[DocumentOut])
async def list_documents(
    session: SessionDep,
    _: PrincipalDep,
    q: str | None = Query(None, max_length=200, description="Substring match on content"),
    source_id: uuid.UUID | None = None,
    source_type: SourceType | None = None,
    content_type: ContentType | None = None,
    verification_status: list[VerificationStatus] | None = Query(None),
    event_from: datetime | None = None,
    event_to: datetime | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
):
    """Interim database search. OpenSearch-backed full-text search replaces `q` in Sprint 5."""
    stmt = select(NormalizedDocument)
    if q:
        pattern = f"%{_escape_like(q)}%"
        stmt = stmt.where(
            or_(
                NormalizedDocument.content.ilike(pattern, escape="\\"),
                NormalizedDocument.external_id.ilike(pattern, escape="\\"),
            )
        )
    if source_id:
        stmt = stmt.where(NormalizedDocument.source_id == source_id)
    if source_type:
        stmt = stmt.where(NormalizedDocument.source_type == source_type)
    if content_type:
        stmt = stmt.where(NormalizedDocument.content_type == content_type)
    if verification_status:
        stmt = stmt.where(NormalizedDocument.verification_status.in_(verification_status))
    if event_from:
        stmt = stmt.where(NormalizedDocument.event_time >= event_from)
    if event_to:
        stmt = stmt.where(NormalizedDocument.event_time < event_to)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await session.execute(
            stmt.order_by(
                NormalizedDocument.event_time.desc().nulls_last(),
                NormalizedDocument.document_id,
            )
            .offset((page - 1) * size)
            .limit(size)
        )
    ).scalars()
    return Page(
        items=[DocumentOut.model_validate(r) for r in rows], total=total, page=page, size=size
    )


async def _get_doc(session, document_id: uuid.UUID) -> NormalizedDocument:
    doc = await session.get(NormalizedDocument, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return doc


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(document_id: uuid.UUID, session: SessionDep, _: PrincipalDep):
    return await _get_doc(session, document_id)


@router.get("/{document_id}/trace", response_model=DocumentTrace)
async def trace_document(document_id: uuid.UUID, session: SessionDep, _: PrincipalDep):
    """Provenance: every version, the raw payload behind each, the runs, and reviews."""
    doc = await _get_doc(session, document_id)
    source = await session.get(SourceRegistry, doc.source_id)
    versions = (
        (
            await session.execute(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document_id)
                .order_by(DocumentVersion.version)
            )
        )
        .scalars()
        .all()
    )
    raw = (
        (
            await session.execute(
                select(RawDocument)
                .where(
                    RawDocument.source_id == doc.source_id,
                    RawDocument.external_id == doc.external_id,
                )
                .order_by(RawDocument.received_at)
            )
        )
        .scalars()
        .all()
    )
    reviews = (
        (
            await session.execute(
                select(ReviewRecord)
                .where(ReviewRecord.document_id == document_id)
                .order_by(ReviewRecord.created_at)
            )
        )
        .scalars()
        .all()
    )
    return DocumentTrace(
        document=DocumentOut.model_validate(doc),
        source_name=source.name if source else "",
        versions=[DocumentVersionOut.model_validate(v) for v in versions],
        raw_documents=[RawDocumentOut.model_validate(r) for r in raw],
        reviews=[ReviewOut.model_validate(r) for r in reviews],
    )


@router.post(
    "/{document_id}/reviews", response_model=ReviewOut, status_code=status.HTTP_201_CREATED
)
async def review_document(
    document_id: uuid.UUID, body: ReviewIn, session: SessionDep, principal: PrincipalDep
):
    doc = (
        await session.execute(
            select(NormalizedDocument)
            .where(NormalizedDocument.document_id == document_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    try:
        record = apply_review(doc, body.to_status, reviewer=principal.name, comment=body.comment)
    except InvalidTransition as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    session.add(record)
    record_audit(
        session,
        principal,
        "document.review",
        "document",
        document_id,
        {"from": record.from_status.value, "to": record.to_status.value},
    )
    await session.commit()
    await session.refresh(record)
    return record
