from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_session
from app.security.auth import Principal, require_principal
from app.services.storage import ObjectStorage
from app.services.sync_manager import SyncManager

SessionDep = Annotated[AsyncSession, Depends(get_session)]
PrincipalDep = Annotated[Principal, Depends(require_principal)]


def get_sync_manager(request: Request) -> SyncManager:
    return request.app.state.sync_manager


def get_storage(request: Request) -> ObjectStorage:
    return request.app.state.storage


def get_scheduler(request: Request):
    return getattr(request.app.state, "scheduler", None)


ManagerDep = Annotated[SyncManager, Depends(get_sync_manager)]
StorageDep = Annotated[ObjectStorage, Depends(get_storage)]
