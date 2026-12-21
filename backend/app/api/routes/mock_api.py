"""Synthetic REST API for developing/testing the REST connector (doc L1 "模拟数据源").

Enabled only with TINSIGHT_ENABLE_MOCK_API=true. In-memory, per process. Supports cursor
pagination (opaque cursor = next offset), ascending order, appends and edits.

    GET   /mock/messages?cursor=&limit=        -> {"items": [...], "next_cursor": str|null}
    POST  /mock/messages {"count": n}          -> append n new messages
    PATCH /mock/messages/{id} {"content": ...}  -> edit a message (bumps revision)
    POST  /mock/fail {"times": n, "status": s} -> next n GETs fail with HTTP s
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from app.connectors.mock_data import synthetic_message

router = APIRouter(prefix="/mock", tags=["mock"])


class _Store:
    def __init__(self, initial: int = 120):
        self.reset(initial)

    def reset(self, initial: int) -> None:
        self.messages = [synthetic_message(n, seed=7) for n in range(initial)]
        self.fail_times = 0
        self.fail_status = 503


STORE = _Store()


class AppendIn(BaseModel):
    count: int = Field(default=1, ge=1, le=1000)


class EditIn(BaseModel):
    content: str = Field(max_length=10_000)


class FailIn(BaseModel):
    times: int = Field(default=1, ge=0, le=100)
    status: int = Field(default=503, ge=400, le=599)


class ResetIn(BaseModel):
    initial: int = Field(default=120, ge=0, le=100_000)


@router.get("/messages")
async def list_messages(cursor: str | None = None, limit: int = Query(50, ge=1, le=500)):
    if STORE.fail_times > 0:
        STORE.fail_times -= 1
        return JSONResponse({"error": "simulated failure"}, status_code=STORE.fail_status)
    try:
        start = int(cursor) if cursor else 0
    except ValueError as exc:
        raise HTTPException(400, "invalid cursor") from exc
    items = STORE.messages[start : start + limit]
    end = start + len(items)
    return {"items": items, "next_cursor": str(end) if end < len(STORE.messages) else None}


@router.post("/messages")
async def append_messages(body: AppendIn):
    start = len(STORE.messages)
    STORE.messages.extend(synthetic_message(n, seed=7) for n in range(start, start + body.count))
    return {"total": len(STORE.messages)}


@router.patch("/messages/{message_id}")
async def edit_message(message_id: str, body: EditIn):
    for msg in STORE.messages:
        if msg["id"] == message_id:
            msg["content"] = body.content
            msg["revision"] = msg.get("revision", 0) + 1
            msg["updated_at"] = datetime.now(UTC).isoformat()
            return msg
    raise HTTPException(404, "message not found")


@router.post("/fail")
async def inject_failure(body: FailIn):
    STORE.fail_times, STORE.fail_status = body.times, body.status
    return {"fail_times": STORE.fail_times, "status": STORE.fail_status}


@router.post("/reset")
async def reset(body: ResetIn):
    STORE.reset(body.initial)
    return {"total": len(STORE.messages)}
