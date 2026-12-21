"""Object storage abstraction (doc section 3.3). MinIO in deployment, local disk for dev/tests.

Key layout (same in both backends):
    raw/          original import files
    normalized/   normalized exports
    attachments/  uploaded evidence files
    exports/      user exports
    quarantine/   files that failed validation or integrity checks
    backups/      database/object backups
"""

import asyncio
import io
from pathlib import Path
from typing import Protocol

from app.config import Settings

PREFIXES = ("raw", "normalized", "attachments", "exports", "quarantine", "backups")


class StorageError(Exception):
    pass


class ObjectStorage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str: ...
    async def get(self, uri: str) -> bytes: ...
    async def exists(self, uri: str) -> bool: ...


def _check_key(key: str) -> str:
    key = key.lstrip("/")
    parts = key.split("/")
    if parts[0] not in PREFIXES or any(p in ("", ".", "..") for p in parts):
        raise StorageError(f"invalid storage key {key!r}")
    return key


class LocalStorage:
    scheme = "local://"

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        for prefix in PREFIXES:
            (self.root / prefix).mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / _check_key(key)).resolve()
        if self.root not in path.parents:
            raise StorageError("path escapes storage root")
        return path

    def _key(self, uri: str) -> str:
        if not uri.startswith(self.scheme):
            raise StorageError(f"not a local storage uri: {uri!r}")
        return uri[len(self.scheme) :]

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)
        return f"{self.scheme}{_check_key(key)}"

    async def get(self, uri: str) -> bytes:
        path = self._path(self._key(uri))
        if not path.is_file():
            raise StorageError(f"object not found: {uri}")
        return await asyncio.to_thread(path.read_bytes)

    async def exists(self, uri: str) -> bool:
        return self._path(self._key(uri)).is_file()


class MinioStorage:
    def __init__(self, settings: Settings):
        from minio import Minio

        self.bucket = settings.minio_bucket
        self.scheme = f"s3://{self.bucket}/"
        self.client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key.get_secret_value(),
            secret_key=settings.minio_secret_key.get_secret_value(),
            secure=settings.minio_secure,
        )

    async def ensure_bucket(self) -> None:
        def _ensure() -> None:
            if not self.client.bucket_exists(self.bucket):
                self.client.make_bucket(self.bucket)

        await asyncio.to_thread(_ensure)

    def _key(self, uri: str) -> str:
        if not uri.startswith(self.scheme):
            raise StorageError(f"not an s3 uri for bucket {self.bucket}: {uri!r}")
        return _check_key(uri[len(self.scheme) :])

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> str:
        key = _check_key(key)
        await asyncio.to_thread(
            self.client.put_object,
            self.bucket,
            key,
            io.BytesIO(data),
            len(data),
            content_type=content_type or "application/octet-stream",
        )
        return f"{self.scheme}{key}"

    async def get(self, uri: str) -> bytes:
        key = self._key(uri)

        def _get() -> bytes:
            resp = self.client.get_object(self.bucket, key)
            try:
                return resp.read()
            finally:
                resp.close()
                resp.release_conn()

        return await asyncio.to_thread(_get)

    async def exists(self, uri: str) -> bool:
        from minio.error import S3Error

        try:
            await asyncio.to_thread(self.client.stat_object, self.bucket, self._key(uri))
            return True
        except S3Error:
            return False


async def create_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_backend == "minio":
        storage = MinioStorage(settings)
        await storage.ensure_bucket()
        return storage
    return LocalStorage(settings.storage_local_root)
