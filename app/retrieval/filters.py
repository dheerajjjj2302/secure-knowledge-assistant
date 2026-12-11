"""Server-side ChromaDB metadata filters from the Phase 2 authorization policy."""

from __future__ import annotations

from typing import Any

from app.auth.authorization import is_valid_principal_team, visible_document_teams
from app.retrieval.errors import RetrievalAuthorizationError


def build_authorized_chroma_filter(principal_team: str) -> dict[str, Any]:
    """
    Build a Chroma ``where`` clause restricting search to teams the principal may read.

    Only ``current`` documents are included (superseded chunks are never searchable).
    """
    if not is_valid_principal_team(principal_team):
        raise RetrievalAuthorizationError("Invalid principal for retrieval")

    teams = visible_document_teams(principal_team)
    if not teams:
        raise RetrievalAuthorizationError("No authorized document teams for principal")

    team_values = sorted(teams)
    if len(team_values) == 1:
        team_clause: dict[str, Any] = {"team": team_values[0]}
    else:
        team_clause = {"team": {"$in": team_values}}

    return {
        "$and": [
            {"status": {"$eq": "current"}},
            team_clause,
        ]
    }