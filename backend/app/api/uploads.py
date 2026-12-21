from fastapi import HTTPException, UploadFile

CHUNK = 1024 * 1024


async def read_limited(file: UploadFile, max_bytes: int) -> bytes:
    """Read an upload fully, rejecting it once it exceeds max_bytes."""
    buf = bytearray()
    while chunk := await file.read(CHUNK):
        buf.extend(chunk)
        if len(buf) > max_bytes:
            raise HTTPException(413, f"file exceeds {max_bytes} bytes")
    return bytes(buf)


def safe_filename(name: str | None) -> str:
    name = (name or "upload").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*').strip()
    return (cleaned or "upload")[:255]
