"""Daily data integrity check (doc section 5.2): re-hash stored evidence files."""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.base import utcnow
from app.ingestion.governance import sha256_hex
from app.models import EvidenceFile
from app.schemas.enums import EvidenceStatus
from app.services.audit import record_audit
from app.services.storage import ObjectStorage, StorageError

logger = logging.getLogger(__name__)


class IntegrityChecker:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], storage: ObjectStorage):
        self.sessionmaker = sessionmaker
        self.storage = storage

    async def run(self) -> dict[str, int]:
        checked = failed = 0
        async with self.sessionmaker() as session:
            files = (await session.execute(select(EvidenceFile))).scalars().all()
            for f in files:
                checked += 1
                try:
                    ok = sha256_hex(await self.storage.get(f.storage_uri)) == f.sha256
                except StorageError:
                    ok = False
                if ok:
                    f.last_verified_at = utcnow()
                    if f.status == EvidenceStatus.INTEGRITY_FAILED:
                        f.status = EvidenceStatus.STORED
                elif f.status != EvidenceStatus.INTEGRITY_FAILED:
                    failed += 1
                    f.status = EvidenceStatus.INTEGRITY_FAILED
                    record_audit(
                        session,
                        "system",
                        "integrity_failed",
                        "evidence_file",
                        f.id,
                        {"sha256": f.sha256, "storage_uri": f.storage_uri},
                    )
            await session.commit()
        result = {"checked": checked, "failed": failed}
        logger.info("integrity check finished: %s", result)
        return result
