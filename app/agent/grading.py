"""Evidence grading abstraction."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Protocol

from app.agent.prompts import (
    GRADE_JSON_SCHEMA,
    GRADE_SYSTEM_INSTRUCTION,
    build_grade_user_prompt,
)
from app.llm.ollama_client import OllamaClient
from app.retrieval.lexical import contains_token, lexical_bonuses, query_tokens
from app.retrieval.models import EvidenceItem

_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class GradeResult:
    relevant: bool
    reason: str
    supporting_evidence_ids: tuple[str, ...]


class EvidenceGrader(Protocol):
    def grade(self, *, question: str, evidence: tuple[EvidenceItem, ...]) -> GradeResult: ...


def validate_grade_result(
    result: GradeResult,
    evidence: tuple[EvidenceItem, ...],
) -> GradeResult:
    """Ensure grading output only references retrieved evidence."""
    allowed = {item.chunk_id for item in evidence}
    filtered = tuple(chunk_id for chunk_id in result.supporting_evidence_ids if chunk_id in allowed)
    relevant = result.relevant and bool(filtered)
    if result.relevant and not filtered:
        return GradeResult(
            relevant=False,
            reason="No valid supporting evidence IDs",
            supporting_evidence_ids=(),
        )
    if result.relevant and len(filtered) != len(result.supporting_evidence_ids):
        return GradeResult(
            relevant=relevant,
            reason="Removed unknown evidence IDs",
            supporting_evidence_ids=filtered,
        )
    return GradeResult(
        relevant=relevant,
        reason=result.reason,
        supporting_evidence_ids=filtered,
    )


class OllamaEvidenceGrader:
    """Evidence grader backed by a local Ollama model."""

    def __init__(self, client: OllamaClient) -> None:
        self._client = client

    def grade(self, *, question: str, evidence: tuple[EvidenceItem, ...]) -> GradeResult:
        if not evidence:
            return GradeResult(relevant=False, reason="No evidence", supporting_evidence_ids=())

        rescued = lexical_supporting_ids(question, evidence)
        if rescued:
            return GradeResult(
                relevant=True,
                reason="Retrieved text overlaps the question",
                supporting_evidence_ids=rescued,
            )

        user_prompt = build_grade_user_prompt(question, evidence)
        try:
            raw = self._client.complete(
                system=GRADE_SYSTEM_INSTRUCTION,
                user=user_prompt,
                schema=GRADE_JSON_SCHEMA,
                temperature=0.0,
            )
        except Exception as exc:
            _logger.exception("Evidence grading failed")
            raise RuntimeError("Evidence grading failed") from exc

        parsed = _parse_grade_json(raw)
        return validate_grade_result(parsed, evidence)


_GENERIC = {
    "days",
    "does",
    "have",
    "just",
    "like",
    "long",
    "make",
    "many",
    "more",
    "most",
    "much",
    "must",
    "need",
    "offer",
    "offered",
    "offers",
    "only",
    "people",
    "soon",
    "team",
    "than",
    "that",
    "them",
    "they",
    "this",
    "time",
    "week",
    "will",
    "with",
    "work",
    "year",
    "your",
}
_FIGURE_QUESTION = re.compile(
    r"\b(how many|how much|how long|how soon|how quickly|how fast|what is the|who must)\b",
    re.IGNORECASE,
)
_FAQ = re.compile(r"frequently asked|\b26\.\d+\b", re.IGNORECASE)
_OPTIONAL_MISSING = {
    "applies",
    "confirmed",
    "fast",
    "joins",
    "quickly",
    "someone",
    "using",
    "within",
}
_POINTER = re.compile(r"does not (set out|repeat|give|cover)", re.IGNORECASE)


def lexical_supporting_ids(question: str, evidence: tuple[EvidenceItem, ...]) -> tuple[str, ...]:
    """Chunk ids whose heading names the topic the question asks about.

    A section that only repeats the words in its body is not selected. That keeps
    a public mention from standing in for a policy the caller cannot see.
    """
    base = [token for token in query_tokens(question, expand=False) if _distinctive(token)]
    distinctive = [token for token in query_tokens(question) if _distinctive(token)]
    if not base or not evidence:
        return ()
    found = _tokens_in_corpus(evidence, base)
    missing = [token for token in base if token not in found and token not in _OPTIONAL_MISSING]
    if missing or not found:
        return ()
    base = [token for token in base if token in found]
    need = 1 if len(base) < 2 else max(2, (len(base) + 1) // 2)

    headings = [_heading(item) for item in evidence]
    pairs = [(heading, item.content) for heading, item in zip(headings, evidence, strict=True)]
    bonuses = lexical_bonuses(question, pairs)
    eligible: list[tuple[float, frozenset[str], EvidenceItem]] = []
    asks_figure = _FIGURE_QUESTION.search(question) is not None
    for bonus, heading, item in zip(bonuses, headings, evidence, strict=True):
        title_hits = _matched(heading, distinctive)
        if not title_hits:
            continue
        if asks_figure and not re.search(r"\d", item.content):
            continue
        if _POINTER.search(item.content) and not _states_handbook_discipline(item.content):
            continue
        if len(_matched(f"{heading} {item.content}", base)) < need:
            continue
        eligible.append((bonus, title_hits, item))
    if not eligible:
        return ()

    specific = [row for row in eligible if not _is_faq(row[2])]
    pool = specific or eligible
    pool.sort(key=lambda row: row[0], reverse=True)
    chosen = [pool[0][2]]
    covered = set(pool[0][1])
    for _, title_hits, item in pool[1:]:
        if title_hits - covered:
            chosen.append(item)
            break
    if len(chosen) == 1 and re.search(r"\d", question):
        sibling = _numeric_sibling(chosen[0], evidence, base)
        if sibling is not None:
            chosen.append(sibling)
    return tuple(item.chunk_id for item in chosen[:2])


def _heading(item: EvidenceItem) -> str:
    """Use the subsection title when the document has one.

    The parent chapter often shares a broad word ("office", "travel") with a
    question that the subsection does not actually answer.
    """
    return item.subsection_title or item.section_title


def _matched(text: str, tokens: list[str]) -> frozenset[str]:
    return frozenset(token for token in tokens if contains_token(text, token))


def _tokens_in_corpus(evidence: tuple[EvidenceItem, ...], tokens: list[str]) -> set[str]:
    found: set[str] = set()
    for item in evidence:
        found |= _matched(f"{_heading(item)} {item.content}", tokens)
    return found


def _states_handbook_discipline(content: str) -> bool:
    lowered = content.lower()
    return all(term in lowered for term in ("investigation", "accompanied", "appeal"))


def _figures(text: str) -> set[str]:
    return set(re.findall(r"\d+", text))


def _distinctive(token: str) -> bool:
    return token not in _GENERIC and len(token) >= 4


def _is_faq(item: EvidenceItem) -> bool:
    return _FAQ.search(_heading(item)) is not None


def _numeric_sibling(
    best: EvidenceItem,
    evidence: tuple[EvidenceItem, ...],
    distinctive: list[str],
) -> EvidenceItem | None:
    best_hits = -1
    sibling: EvidenceItem | None = None
    for item in evidence:
        if item.chunk_id == best.chunk_id or item.doc_id != best.doc_id or _is_faq(item):
            continue
        if not re.search(r"\d", item.content):
            continue
        hits = sum(1 for token in distinctive if contains_token(item.content, token))
        extra_figures = len(_figures(item.content) - _figures(best.content))
        hits += extra_figures
        if hits > best_hits:
            best_hits = hits
            sibling = item
    if sibling is None or best_hits < 1:
        return None
    return sibling


def _parse_grade_json(raw_text: str) -> GradeResult:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    data = json.loads(text)
    return GradeResult(
        relevant=bool(data["relevant"]),
        reason=str(data.get("reason", "")),
        supporting_evidence_ids=tuple(data.get("supporting_evidence_ids") or []),
    )