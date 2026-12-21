from fastapi import APIRouter, Request
from sqlalchemy import text

from app.api.deps import PrincipalDep, SessionDep
from app.services.audit import record_audit

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(session: SessionDep) -> dict:
    """Unauthenticated liveness + database check (for Docker/K8s probes)."""
    await session.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/system/scheduler")
async def scheduler_jobs(request: Request, _: PrincipalDep) -> dict:
    sched = getattr(request.app.state, "scheduler", None)
    return {"enabled": sched is not None, "jobs": sched.jobs() if sched else []}


@router.post("/system/integrity-check")
async def run_integrity_check(
    request: Request, session: SessionDep, principal: PrincipalDep
) -> dict:
    result = await request.app.state.integrity.run()
    record_audit(session, principal, "system.integrity_check", "system", None, result)
    await session.commit()
    return result
