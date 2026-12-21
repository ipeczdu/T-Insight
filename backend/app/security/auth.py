"""Management API authentication.

Sprint 1-4: a single bearer token from TINSIGHT_API_TOKEN (constant-time comparison).
Sprint 6 replaces this with user login + RBAC on the users/roles/permissions tables; routes
already depend on `require_principal`, so only this module changes.
"""

import hmac
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    name: str
    client_ip: str | None = None


def require_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> Principal:
    expected = settings.api_token.get_secret_value()
    supplied = credentials.credentials if credentials else ""
    if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Principal(name="admin", client_ip=request.client.host if request.client else None)
