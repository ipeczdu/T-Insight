from fastapi import APIRouter

from app.analytics.dashboard import build_summary
from app.api.deps import PrincipalDep, SessionDep
from app.schemas.dashboard import DashboardSummary

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
async def summary(session: SessionDep, _: PrincipalDep) -> DashboardSummary:
    return await build_summary(session)
