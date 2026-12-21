from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog
from app.security.auth import Principal


def record_audit(
    session: AsyncSession,
    principal: Principal | str,
    action: str,
    target_type: str,
    target_id: Any = None,
    detail: dict[str, Any] | None = None,
) -> AuditLog:
    """Add an audit entry to the session; it commits together with the audited change."""
    actor = principal if isinstance(principal, str) else principal.name
    ip = None if isinstance(principal, str) else principal.client_ip
    entry = AuditLog(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        detail=detail or {},
        client_ip=ip,
    )
    session.add(entry)
    return entry
