"""Team-based document visibility (single source of truth)."""

from typing import Final

_VALID_PRINCIPAL_TEAMS: Final[frozenset[str]] = frozenset({"hr", "finance", "general"})
_VALID_DOCUMENT_TEAMS: Final[frozenset[str]] = frozenset({"hr", "finance", "all"})

_VISIBLE_DOCUMENT_TEAMS: Final[dict[str, frozenset[str]]] = {
    "hr": frozenset({"hr", "all"}),
    "finance": frozenset({"finance", "all"}),
    "general": frozenset({"all"}),
}


def can_access(team: str, doc_team: str) -> bool:
    """
    Return True if a principal team may read documents tagged with ``doc_team``.

    Deny by default. Unknown principal teams and invalid document-team values are denied.
    """
    if team not in _VALID_PRINCIPAL_TEAMS:
        return False
    if doc_team not in _VALID_DOCUMENT_TEAMS:
        return False
    return doc_team in _VISIBLE_DOCUMENT_TEAMS[team]


def visible_document_teams(team: str) -> frozenset[str]:
    """Document team tags reachable by ``team`` (for retrieval filters in later phases)."""
    if team not in _VALID_PRINCIPAL_TEAMS:
        return frozenset()
    return _VISIBLE_DOCUMENT_TEAMS[team]


def is_valid_principal_team(team: str) -> bool:
    return team in _VALID_PRINCIPAL_TEAMS


def is_valid_document_team(doc_team: str) -> bool:
    return doc_team in _VALID_DOCUMENT_TEAMS