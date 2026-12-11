"""FastAPI authentication dependencies."""

from fastapi import Header, HTTPException, Request, status

from app.auth.api_keys import get_principal
from app.auth.context import set_principal
from app.auth.errors import AuthenticationError
from app.auth.models import Principal


async def get_current_principal(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> Principal:
    """
    Authenticate via ``X-API-Key`` header only.

    Team is never read from the request body or query string.
    """
    try:
        principal = get_principal(x_api_key)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    request.state.principal = principal
    set_principal(principal)
    return principal