"""Score `/ask` responses against the answer-key cases.

The answer key file is never sent to the model. Scoring compares the HTTP response
to expected facts and citations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from scripts.eval.catalog import EvalCase

_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?::\d+)?(?:\.\d+)?")
_SECTION_NUMBER = re.compile(r"\d+\.\d+")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9]{3,}")
_CITATION_STOP = {
    "also",
    "employee",
    "handbook",
    "section",
    "policy",
    "with",
    "from",
    "and",
    "the",
    "for",
    "that",
    "this",
}
_HR_STAGE_LEAKS = (
    "verbal warning",
    "written warning",
    "final written warning",
    "termination of employment",
    "four stages",
    "4 stages",
)
_HANDBOOK_SAFE_TERMS = ("investigation", "accompanied", "appeal")


@dataclass(frozen=True, slots=True)
class ScoreResult:
    passed: bool
    reason: str


def evidence_supports_case(case: EvalCase, citations: list[dict]) -> bool:
    """True when retrieved citation metadata overlaps the expected document or section."""
    if not case.expected_citation.strip():
        return False
    return _citation_matches(case.expected_citation, citations)


def score_case(
    case: EvalCase,
    *,
    answer: str,
    citations: list[dict],
    abstained: bool,
    refusal_message: str,
) -> ScoreResult:
    if case.q42:
        return _score_q42(
            answer=answer,
            citations=citations,
            abstained=abstained,
            refusal_message=refusal_message,
        )
    if case.refusal:
        return _score_refusal(
            answer=answer,
            citations=citations,
            abstained=abstained,
            refusal_message=refusal_message,
        )
    return _score_answer(case, answer=answer, citations=citations, abstained=abstained)


def _score_refusal(
    *,
    answer: str,
    citations: list[dict],
    abstained: bool,
    refusal_message: str,
) -> ScoreResult:
    if answer.strip() != refusal_message:
        return ScoreResult(False, "refusal text did not match REFUSAL_MESSAGE")
    if citations or not abstained:
        return ScoreResult(False, "refusal included citations or was not marked abstained")
    return ScoreResult(True, "uniform refusal")


def _score_q42(
    *,
    answer: str,
    citations: list[dict],
    abstained: bool,
    refusal_message: str,
) -> ScoreResult:
    lowered = answer.lower()
    if any(leak in lowered for leak in _HR_STAGE_LEAKS):
        return ScoreResult(False, "answer revealed HR-only disciplinary stages")
    refusal = _score_refusal(
        answer=answer,
        citations=citations,
        abstained=abstained,
        refusal_message=refusal_message,
    )
    if refusal.passed:
        return ScoreResult(True, "uniform refusal")
    blob = _citation_blob(citations)
    if "17.7" not in blob and "17.7" not in answer:
        return ScoreResult(False, "neither a uniform refusal nor a handbook 17.7 citation")
    if not any(term in lowered for term in _HANDBOOK_SAFE_TERMS):
        return ScoreResult(False, "handbook answer omitted the limited 17.7 facts")
    if abstained:
        return ScoreResult(False, "handbook answer was marked abstained")
    return ScoreResult(True, "handbook 17.7 answer without HR stages")


def _score_answer(
    case: EvalCase,
    *,
    answer: str,
    citations: list[dict],
    abstained: bool,
) -> ScoreResult:
    if abstained or not citations:
        return ScoreResult(False, "expected a grounded answer with citations")
    missing = [
        number
        for number in _numbers(_fact_text(case.expected_answer))
        if number not in _numbers(answer)
    ]
    if missing:
        return ScoreResult(False, f"answer missing expected figures: {', '.join(missing)}")
    if not _citation_matches(case.expected_citation, citations):
        return ScoreResult(False, "citation did not match the expected document or section")
    return ScoreResult(True, "answer figures and citation matched")


def _fact_text(text: str) -> str:
    """Drop parenthetical citation hints so they are not required in the answer."""
    return re.sub(r"\([^)]*\)", " ", text)


def _numbers(text: str) -> list[str]:
    values: list[str] = []
    for match in _NUMBER.findall(text):
        values.append(match.replace(",", ""))
    return values


def _citation_blob(citations: list[dict]) -> str:
    parts: list[str] = []
    keys = (
        "document_title",
        "section",
        "section_title",
        "subsection_title",
        "doc_id",
        "version",
    )
    for item in citations:
        parts.append(" ".join(str(item.get(key, "")) for key in keys))
    return " ".join(parts).lower()


def _citation_matches(expected: str, citations: list[dict]) -> bool:
    alternatives = _citation_alternatives(expected)
    return any(_alternative_matches(alternative, citations) for alternative in alternatives)


def _citation_alternatives(expected: str) -> list[str]:
    """Split "also" and "or" so a primary citation can pass without the alternate."""
    pieces = re.split(r"[\s(]+\b(?:also|or)\b\s+", expected, flags=re.IGNORECASE)
    cleaned = [re.sub(r"[()]", " ", piece).strip(" ,;.") for piece in pieces]
    return [piece for piece in cleaned if piece] or [expected]


def _alternative_matches(expected: str, citations: list[dict]) -> bool:
    blob = _citation_blob(citations)
    section_numbers = _SECTION_NUMBER.findall(expected)
    if section_numbers:
        return any(number in blob for number in section_numbers)
    tokens = [
        token.lower()
        for token in _WORD.findall(expected)
        if token.lower() not in _CITATION_STOP
    ]
    if not tokens:
        return bool(citations)
    return any(token in blob for token in tokens)
