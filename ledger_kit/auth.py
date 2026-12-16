"""Auth Bearer fail-closed para rotas /api/*."""

from __future__ import annotations

import hmac
import os

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer = HTTPBearer(auto_error=False)


def _truthy(raw: str | None) -> bool:
    return (raw or "").strip().lower() in ("1", "true", "yes", "on")


def require_api_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    """Exige Authorization: Bearer <API_TOKEN>. Fail-closed se token ausente."""
    if _truthy(os.getenv("API_AUTH_DISABLED")):
        return

    expected = (os.getenv("API_TOKEN") or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "API_TOKEN não configurado. Defina API_TOKEN no ambiente "
                "ou API_AUTH_DISABLED=true apenas em desenvolvimento local."
            ),
        )

    if credentials is None or (credentials.scheme or "").lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization Bearer obrigatório",
            headers={"WWW-Authenticate": "Bearer"},
        )

    provided = credentials.credentials or ""
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido",
            headers={"WWW-Authenticate": "Bearer"},
        )
