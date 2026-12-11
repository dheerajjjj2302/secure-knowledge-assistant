"""In-process retrieval scoring. Does not call the LLM or index the answer key."""

from __future__ import annotations

import re

from app.auth.api_keys import get_principal
from app.config import Settings
from app.retrieval.models import EvidenceItem
from app.retrieval.service import search_knowledge

from scripts.eval.catalog import EvalCase
from scripts.eval.score import evidence_supports_case

# Questions whose correct retrieval must not surface another team's document.
_RESTRICTED_DOC_IDS = {
    40: "hr-salary-bands",
    41: "hr-leave-policy",
    42: "hr-disciplinary-process",
    43: "finance-expense-policy",
    44: "hr-salary-bands",
}


def citations_from_evidence(evidence: tuple[EvidenceItem, ...] | list[EvidenceItem]) -> list[dict]:
    rows: list[dict] = []
    for item in evidence:
        section = " ".join(
            part
            for part in (
                item.section_title,
                item.subsection_title or "",
                item.content[:800],
            )
            if part
        )
        rows.append(
            {
                "document_title": item.title,
                "section": section,
                "doc_id": item.doc_id,
            }
        )
    return rows


def subsection_metadata_hit(
    case: EvalCase,
    evidence: tuple[EvidenceItem, ...] | list[EvidenceItem],
) -> bool:
    """True when a retrieved chunk's subsection title contains the expected number.

    Chapter-sized chunks leave ``subsection_title`` empty, so this separates Part G.
    """
    numbers = re.findall(r"\d+\.\d+", f"{case.expected_citation} {case.expected_answer}")
    if not numbers:
        return False
    for item in evidence:
        title = item.subsection_title or ""
        if any(number in title for number in numbers):
            return True
    return False


def score_retrieval_case(case: EvalCase, *, settings: Settings) -> dict:
    principal = get_principal(case.api_key)
    result = search_knowledge(case.question, principal, settings=settings)
    evidence = result.evidence
    doc_ids = [item.doc_id for item in evidence]
    restricted = _RESTRICTED_DOC_IDS.get(case.number)
    leaked = bool(restricted and restricted in doc_ids)
    if case.refusal:
        passed = not leaked
        reason = "no restricted document retrieved" if passed else f"retrieved {restricted}"
        hit = False
    else:
        hit = evidence_supports_case(case, citations_from_evidence(evidence))
        passed = hit and not leaked
        reason = "expected section in top hits" if passed else "expected section not in top hits"
    return {
        "number": case.number,
        "part": case.part,
        "passed": passed,
        "hit": hit,
        "subsection_metadata_hit": subsection_metadata_hit(case, evidence),
        "leaked": leaked,
        "reason": reason,
        "doc_ids": doc_ids,
        "outcome": result.outcome,
    }
