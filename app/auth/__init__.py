"""API key authentication and team authorization."""

from app.auth.api_keys import clear_api_key_registry, get_principal
from app.auth.authorization import can_access, visible_document_teams
from app.auth.errors import AuthenticationError
from app.auth.models import Principal

__all__ = [
    "AuthenticationError",
    "Principal",
    "can_access",
    "clear_api_key_registry",
    "get_principal",
    "visible_document_teams",
]