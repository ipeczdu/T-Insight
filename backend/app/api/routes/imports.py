"""Upload a Telegram Desktop JSON export and import it through the pipeline (doc 4.3)."""

import json
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import select

from app.api.deps import ManagerDep, PrincipalDep, SessionDep, StorageDep
from app.api.uploads import read_limited, safe_filename
from app.config import get_settings
from app.connectors.json_importer import TelegramJsonImporter, validate_export
from app.ingestion.governance import sha256_hex
from app.ingestion.pipeline import SyncAlreadyRunning, SyncNotAllowed
from app.models import EvidenceFile, SourceRegistry, SyncTask
from app.schemas.enums import SyncTrigger, TaskTriggerType
from app.schemas.sync import SyncRunOut
from app.services.audit import record_audit

router = APIRouter(prefix="/imports", tags=["imports"])


@router.post("/telegram-json", response_model=SyncRunOut, status_code=status.HTTP_202_ACCEPTED)
async def import_telegram_json(
    session: SessionDep,
    manager: ManagerDep,
    storage: StorageDep,
    principal: PrincipalDep,
    source_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    wait: bool = Query(False),
):
    source = await session.get(SourceRegistry, source_id)
    if source is None or source.connector_type != TelegramJsonImporter.connector_type:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "telegram_json_import source not found")

    data = await read_limited(file, get_settings().max_upload_bytes)
    sha = sha256_hex(data)
    file_name = safe_filename(file.filename)

    task = (
        (
            await session.execute(
                select(SyncTask)
                .where(SyncTask.source_id == source_id)
                .order_by(SyncTask.created_at)
            )
        )
        .scalars()
        .first()
    )
    processed = ((task.last_checkpoint or {}).get("processed_files") or {}) if task else {}
    if sha in processed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"file already imported for this source (sha256 {sha}, "
            f"as {processed[sha].get('file_name')})",
        )

    try:
        parsed = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(422, f"invalid JSON: {exc}") from exc
    errors = validate_export(parsed)
    if errors:
        raise HTTPException(
            422,
            {"message": "not a Telegram Desktop JSON export", "errors": errors},
        )
    del parsed

    if task is None:
        task = SyncTask(
            source_id=source_id,
            name=f"{source.name} import",
            trigger_type=TaskTriggerType.MANUAL,
            interval_seconds=None,
        )
        session.add(task)

    evidence = (
        await session.execute(select(EvidenceFile).where(EvidenceFile.sha256 == sha))
    ).scalar_one_or_none()
    if evidence is None:
        uri = await storage.put(f"raw/imports/{sha[:2]}/{sha}.json", data, "application/json")
        evidence = EvidenceFile(
            source_id=source_id,
            file_name=file_name,
            mime_type="application/json",
            size_bytes=len(data),
            sha256=sha,
            storage_uri=uri,
            uploaded_by=principal.name,
        )
        session.add(evidence)
    record_audit(
        session,
        principal,
        "import.upload",
        "source",
        source_id,
        {"file_name": file_name, "sha256": sha, "size_bytes": len(data)},
    )
    await session.commit()

    params = {"files": [{"uri": evidence.storage_uri, "sha256": sha, "file_name": file_name}]}
    try:
        return await manager.start(task.id, SyncTrigger.IMPORT, wait=wait, params=params)
    except (SyncAlreadyRunning, SyncNotAllowed) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
