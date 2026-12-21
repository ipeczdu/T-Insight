import uuid

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, select

from app.api.deps import ManagerDep, PrincipalDep, SessionDep
from app.ingestion.pipeline import SyncAlreadyRunning, SyncNotAllowed
from app.models import SourceRegistry, SyncRun, SyncTask
from app.schemas.common import Page
from app.schemas.enums import SyncStatus, SyncTrigger
from app.schemas.sync import (
    SyncRunDetail,
    SyncRunOut,
    SyncTaskCreate,
    SyncTaskOut,
    SyncTaskReset,
    SyncTaskUpdate,
)
from app.services.audit import record_audit

router = APIRouter(tags=["sync"])


def _scheduler(request: Request):
    return getattr(request.app.state, "scheduler", None)


async def _get_task(session, task_id: uuid.UUID) -> SyncTask:
    task = await session.get(SyncTask, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "sync task not found")
    return task


def _start_error(exc: Exception) -> HTTPException:
    if isinstance(exc, SyncAlreadyRunning):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, SyncNotAllowed):
        return HTTPException(status.HTTP_409_CONFLICT, f"sync not allowed: {exc}")
    if isinstance(exc, LookupError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))


# -- tasks -------------------------------------------------------------------------------
@router.get("/sync-tasks", response_model=list[SyncTaskOut])
async def list_tasks(
    session: SessionDep, _: PrincipalDep, source_id: uuid.UUID | None = None
) -> list[SyncTask]:
    stmt = select(SyncTask).order_by(SyncTask.created_at)
    if source_id:
        stmt = stmt.where(SyncTask.source_id == source_id)
    return list((await session.execute(stmt)).scalars())


@router.post("/sync-tasks", response_model=SyncTaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    body: SyncTaskCreate, request: Request, session: SessionDep, principal: PrincipalDep
):
    if await session.get(SourceRegistry, body.source_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "source not found")
    task = SyncTask(**body.model_dump())
    session.add(task)
    await session.flush()
    record_audit(
        session, principal, "sync_task.create", "sync_task", task.id, body.model_dump(mode="json")
    )
    await session.commit()
    await session.refresh(task)
    if sched := _scheduler(request):
        sched.sync_task_job(task)
    return task


@router.get("/sync-tasks/{task_id}", response_model=SyncTaskOut)
async def get_task(task_id: uuid.UUID, session: SessionDep, _: PrincipalDep):
    return await _get_task(session, task_id)


@router.patch("/sync-tasks/{task_id}", response_model=SyncTaskOut)
async def update_task(
    task_id: uuid.UUID,
    body: SyncTaskUpdate,
    request: Request,
    session: SessionDep,
    principal: PrincipalDep,
):
    task = await _get_task(session, task_id)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(task, key, value)
    record_audit(
        session,
        principal,
        "sync_task.update",
        "sync_task",
        task.id,
        {k: str(v) for k, v in changes.items()},
    )
    await session.commit()
    await session.refresh(task)
    if sched := _scheduler(request):
        sched.sync_task_job(task)
    return task


@router.delete("/sync-tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: uuid.UUID, request: Request, session: SessionDep, principal: PrincipalDep
):
    task = await _get_task(session, task_id)
    record_audit(session, principal, "sync_task.delete", "sync_task", task.id, {"name": task.name})
    await session.delete(task)
    await session.commit()
    if sched := _scheduler(request):
        sched.remove_task_job(task_id)


@router.post("/sync-tasks/{task_id}/reset-checkpoint", response_model=SyncTaskOut)
async def reset_checkpoint(
    task_id: uuid.UUID, body: SyncTaskReset, session: SessionDep, principal: PrincipalDep
):
    """Set or clear the cursor. Re-reading old data is safe: storage is idempotent."""
    task = await _get_task(session, task_id)
    record_audit(
        session,
        principal,
        "sync_task.reset_checkpoint",
        "sync_task",
        task.id,
        {"before": task.last_checkpoint, "after": body.checkpoint},
    )
    task.last_checkpoint = body.checkpoint
    await session.commit()
    await session.refresh(task)
    return task


@router.post(
    "/sync-tasks/{task_id}/run", response_model=SyncRunOut, status_code=status.HTTP_202_ACCEPTED
)
async def run_task(
    task_id: uuid.UUID,
    session: SessionDep,
    manager: ManagerDep,
    principal: PrincipalDep,
    wait: bool = Query(False, description="Run inline and return the finished run"),
):
    await _get_task(session, task_id)
    # End this request's transaction before the (possibly long) run uses its own sessions.
    await session.commit()
    try:
        run = await manager.start(task_id, SyncTrigger.MANUAL, wait=wait)
    except (SyncAlreadyRunning, SyncNotAllowed, LookupError) as exc:
        raise _start_error(exc) from exc
    record_audit(session, principal, "sync_task.run", "sync_task", task_id, {"run_id": str(run.id)})
    await session.commit()
    return run


# -- runs --------------------------------------------------------------------------------
@router.get("/sync-runs", response_model=Page[SyncRunOut])
async def list_runs(
    session: SessionDep,
    _: PrincipalDep,
    task_id: uuid.UUID | None = None,
    source_id: uuid.UUID | None = None,
    status_: SyncStatus | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
):
    stmt = select(SyncRun)
    if task_id:
        stmt = stmt.where(SyncRun.task_id == task_id)
    if source_id:
        stmt = stmt.where(SyncRun.source_id == source_id)
    if status_:
        stmt = stmt.where(SyncRun.status == status_)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await session.execute(
            stmt.order_by(SyncRun.started_at.desc()).offset((page - 1) * size).limit(size)
        )
    ).scalars()
    return Page(
        items=[SyncRunOut.model_validate(r) for r in rows], total=total, page=page, size=size
    )


@router.get("/sync-runs/{run_id}", response_model=SyncRunDetail)
async def get_run(run_id: uuid.UUID, session: SessionDep, _: PrincipalDep):
    run = await session.get(SyncRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "sync run not found")
    return run


@router.post(
    "/sync-runs/{run_id}/retry", response_model=SyncRunOut, status_code=status.HTTP_202_ACCEPTED
)
async def retry_run(
    run_id: uuid.UUID,
    session: SessionDep,
    manager: ManagerDep,
    principal: PrincipalDep,
    wait: bool = Query(False),
):
    try:
        run = await manager.retry(run_id, wait=wait)
    except (SyncAlreadyRunning, SyncNotAllowed, LookupError, ValueError) as exc:
        raise _start_error(exc) from exc
    record_audit(
        session, principal, "sync_run.retry", "sync_run", run_id, {"new_run_id": str(run.id)}
    )
    await session.commit()
    return run
