"""Evidence/material files (doc L4: MinIO attachments). Content-addressed by SHA-256."""

import mimetypes
import uuid
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import PrincipalDep, SessionDep, StorageDep
from app.api.uploads import read_limited, safe_filename
from app.config import get_settings
from app.ingestion.governance import sha256_hex
from app.models import EvidenceFile, EvidenceRelation, NormalizedDocument
from app.schemas.common import Page
from app.schemas.evidence import EvidenceFileOut
from app.services.audit import record_audit

router = APIRouter(prefix="/evidence-files", tags=["evidence"])


@router.post("", response_model=EvidenceFileOut, status_code=status.HTTP_201_CREATED)
async def upload_evidence(
    response: Response,
    session: SessionDep,
    storage: StorageDep,
    principal: PrincipalDep,
    file: UploadFile = File(...),
    source_id: uuid.UUID | None = Form(None),
    document_id: uuid.UUID | None = Form(None),
    note: str | None = Form(None, max_length=2000),
):
    data = await read_limited(file, get_settings().max_upload_bytes)
    sha = sha256_hex(data)
    name = safe_filename(file.filename)
    if document_id and await session.get(NormalizedDocument, document_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")

    evidence = (
        await session.execute(select(EvidenceFile).where(EvidenceFile.sha256 == sha))
    ).scalar_one_or_none()
    if evidence is None:
        mime = file.content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
        uri = await storage.put(f"attachments/{sha[:2]}/{sha}", data, mime)
        evidence = EvidenceFile(
            source_id=source_id,
            file_name=name,
            mime_type=mime,
            size_bytes=len(data),
            sha256=sha,
            storage_uri=uri,
            uploaded_by=principal.name,
        )
        session.add(evidence)
        await session.flush()
        record_audit(
            session,
            principal,
            "evidence.upload",
            "evidence_file",
            evidence.id,
            {"file_name": name, "sha256": sha, "size_bytes": len(data)},
        )
    else:
        response.status_code = status.HTTP_200_OK  # identical content already stored
    if document_id:
        session.add(
            EvidenceRelation(
                evidence_file_id=evidence.id,
                document_id=document_id,
                note=note,
                created_by=principal.name,
            )
        )
        record_audit(
            session,
            principal,
            "evidence.link",
            "evidence_file",
            evidence.id,
            {"document_id": str(document_id)},
        )
    await session.commit()
    await session.refresh(evidence)
    return evidence


@router.get("", response_model=Page[EvidenceFileOut])
async def list_evidence(
    session: SessionDep,
    _: PrincipalDep,
    document_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
):
    stmt = select(EvidenceFile)
    if document_id:
        stmt = stmt.join(EvidenceRelation).where(EvidenceRelation.document_id == document_id)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await session.execute(
            stmt.order_by(EvidenceFile.created_at.desc()).offset((page - 1) * size).limit(size)
        )
    ).scalars()
    return Page(
        items=[EvidenceFileOut.model_validate(r) for r in rows], total=total, page=page, size=size
    )


@router.get("/{evidence_id}/download")
async def download_evidence(
    evidence_id: uuid.UUID, session: SessionDep, storage: StorageDep, principal: PrincipalDep
) -> Response:
    evidence = await session.get(EvidenceFile, evidence_id)
    if evidence is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "evidence file not found")
    data = await storage.get(evidence.storage_uri)
    if sha256_hex(data) != evidence.sha256:
        raise HTTPException(status.HTTP_409_CONFLICT, "stored file failed SHA-256 verification")
    record_audit(session, principal, "evidence.download", "evidence_file", evidence.id, {})
    await session.commit()
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(evidence.file_name)}",
            "X-Content-SHA256": evidence.sha256,
            "X-Content-Type-Options": "nosniff",
        },
    )
