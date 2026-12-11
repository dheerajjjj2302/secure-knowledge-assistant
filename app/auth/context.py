"""Request-scoped principal context (reusable outside FastAPI)."""

from contextvars import ContextVar

from app.auth.models import Principal

_principal_var: ContextVar[Principal | None] = ContextVar("principal", default=None)


def set_principal(principal: Principal | None) -> None:
    _principal_var.set(principal)


def get_principal_context() -> Principal | None:
    return _principal_var.get()


def require_principal_context() -> Principal:
    principal = get_principal_context()
    if principal is None:
        raise RuntimeError("Authenticated principal is not set in context")
    return principal