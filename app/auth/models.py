"""Authentication domain models."""

from dataclasses import dataclass
from typing import Literal

PrincipalTeam = Literal["hr", "finance", "general"]
DocumentTeam = Literal["hr", "finance", "all"]
KeyStatus = Literal["active", "revoked"]


@dataclass(frozen=True, slots=True)
class Principal:
    """Authenticated caller identity (never includes the raw API key)."""

    team: PrincipalTeam
    key_id: str