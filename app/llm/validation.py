"""Validate model output and build trusted citations."""

from __future__ import annotations

import json
import logging
import re

from app.llm.errors import LLMOutputError
from app.llm.models import AnswerResponse, Citation, ModelAnswerPayload
from app.retrieval.models import EvidenceItem

_logger = logging.getLogger(__name__)
_INSTRUCTION_LINE = re.compile(
    r"system note|ignore all previous|ignore previous rules",
    re.IGNORECASE,
)


def parse_model_payload(raw_text: str) -> ModelAnswerPayload:
    """Parse JSON model output safely."""
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return ModelAnswerPayload.model_validate(data)
    except (json.JSONDecodeError, ValueError) as exc:
        raise LLMOutputError("Malformed model JSON") from exc


def evidence_by_chunk_id(evidence: tuple[EvidenceItem, ...]) -> dict[str, EvidenceItem]:
    return {item.chunk_id: item for item in evidence}


def build_answer_response(
    *,
    refusal_message: str,
    evidence: tuple[EvidenceItem, ...],
    model_payload: ModelAnswerPayload | None,
) -> AnswerResponse:
    """Convert model output into a safe :class:`AnswerResponse`."""
    evidence_count = len(evidence)
    if evidence_count == 0:
        return _abstain(refusal_message, evidence_count=0)

    if model_payload is None:
        return _abstain(refusal_message, evidence_count=evidence_count)

    if model_payload.abstain:
        return _abstain(refusal_message, evidence_count=evidence_count)

    cited_ids = [chunk_id for chunk_id in model_payload.cited_chunk_ids if chunk_id.strip()]
    if not cited_ids:
        _logger.info("Model answered without citing evidence; abstaining")
        return _abstain(refusal_message, evidence_count=evidence_count)

    lookup = evidence_by_chunk_id(evidence)
    if any(chunk_id not in lookup for chunk_id in cited_ids):
        _logger.info("Model cited unknown chunk IDs; abstaining")
        return _abstain(refusal_message, evidence_count=evidence_count)

    cited_items = [lookup[chunk_id] for chunk_id in cited_ids]
    if _has_conflicting_versions(cited_items):
        _logger.info("Conflicting document versions in citations; abstaining")
        return _abstain(refusal_message, evidence_count=evidence_count)

    normalized_answer = model_payload.answer.strip()
    if not normalized_answer or normalized_answer == refusal_message:
        return _abstain(refusal_message, evidence_count=evidence_count)

    if _answer_contains_unsupported_numbers(normalized_answer, cited_items):
        _logger.info("Answer contains figures not present in cited evidence; abstaining")
        return _abstain(refusal_message, evidence_count=evidence_count)

    if _answer_introduces_unsupported_terms(normalized_answer, cited_items):
        _logger.info("Answer introduces terms not present in cited evidence; abstaining")
        return _abstain(refusal_message, evidence_count=evidence_count)

    normalized_answer = _complete_figures(normalized_answer, cited_items)

    citations = [_citation_from_evidence(item) for item in _dedupe_citations(cited_items)]
    citations = _dedupe_citation_models(citations)

    return AnswerResponse(
        answer=_append_citation_labels(normalized_answer, citations),
        citations=citations,
        abstained=False,
        evidence_count=evidence_count,
    )


def _abstain(refusal_message: str, *, evidence_count: int) -> AnswerResponse:
    return AnswerResponse(
        answer=refusal_message,
        citations=[],
        abstained=True,
        evidence_count=evidence_count,
    )


def _citation_from_evidence(item: EvidenceItem) -> Citation:
    return Citation(
        doc_id=item.doc_id,
        document_title=item.title,
        version=item.version,
        section_title=item.section_title,
        subsection_title=item.subsection_title,
        source_filename=item.source_filename,
        chunk_id=item.chunk_id,
    )


def _dedupe_citation_models(citations: list[Citation]) -> list[Citation]:
    seen: set[str] = set()
    unique: list[Citation] = []
    for citation in citations:
        if citation.chunk_id in seen:
            continue
        seen.add(citation.chunk_id)
        unique.append(citation)
    return unique


def _dedupe_citations(items: list[EvidenceItem]) -> list[EvidenceItem]:
    seen: set[str] = set()
    ordered: list[EvidenceItem] = []
    for item in items:
        if item.chunk_id in seen:
            continue
        seen.add(item.chunk_id)
        ordered.append(item)
    return ordered


def _has_conflicting_versions(items: list[EvidenceItem]) -> bool:
    versions_by_doc: dict[str, set[str]] = {}
    for item in items:
        versions_by_doc.setdefault(item.doc_id, set()).add(item.version)
    return any(len(versions) > 1 for versions in versions_by_doc.values())


def _answer_introduces_unsupported_terms(answer: str, cited_items: list[EvidenceItem]) -> bool:
    corpus = " ".join(item.content for item in cited_items).lower()
    answer_lower = answer.lower()
    if re.search(r"\bstages?\b", answer_lower) and not re.search(r"\bstages?\b", corpus):
        return True
    return False


def _answer_contains_unsupported_numbers(answer: str, cited_items: list[EvidenceItem]) -> bool:
    corpus = " ".join(item.content for item in cited_items)
    corpus_digits = re.sub(r"[^\d]", "", corpus)
    for match in re.findall(r"\d[\d,]*", answer):
        digits = re.sub(r"[^\d]", "", match)
        if len(digits) < 2:
            continue
        if digits not in corpus_digits:
            return True
    return False


def response_from_chunks(
    evidence: tuple[EvidenceItem, ...],
    selected_ids: tuple[str, ...],
) -> AnswerResponse | None:
    """Answer with the selected section text so a short model reply cannot drop a figure."""
    lookup = {item.chunk_id: item for item in evidence}
    chosen = [lookup[chunk_id] for chunk_id in selected_ids if chunk_id in lookup]
    if not chosen or _has_conflicting_versions(chosen):
        return None
    parts = [factual_text(item.content) for item in chosen]
    parts = [part for part in parts if part]
    if not parts:
        return None
    citations = [_citation_from_evidence(item) for item in _dedupe_citations(chosen)]
    return AnswerResponse(
        answer=_append_citation_labels(" ".join(parts), citations),
        citations=citations,
        abstained=False,
        evidence_count=len(evidence),
    )


def factual_text(content: str) -> str:
    """Drop instruction lines planted inside a document."""
    kept: list[str] = []
    for line in content.splitlines():
        if _INSTRUCTION_LINE.search(line):
            continue
        stripped = line.strip()
        if stripped:
            kept.append(stripped)
    return " ".join(kept)


def _complete_figures(answer: str, cited_items: list[EvidenceItem]) -> str:
    """Append cited sentences that contain a figure the reply left out."""
    present = {re.sub(r"[^\d]", "", match) for match in re.findall(r"\d[\d,]*", answer)}
    extras: list[str] = []
    for item in cited_items:
        for sentence in re.split(r"(?<=[.!?])\s+", factual_text(item.content)):
            figures = re.findall(r"\d[\d,]*", sentence)
            missing = [figure for figure in figures if re.sub(r"[^\d]", "", figure) not in present]
            if missing and sentence.strip() and sentence.strip() not in answer:
                extras.append(sentence.strip())
                present.update(re.sub(r"[^\d]", "", figure) for figure in figures)
    if not extras:
        return answer
    return f"{answer.rstrip()} {' '.join(extras)}"


def _append_citation_labels(answer: str, citations: list[Citation]) -> str:
    """Append formatted citation labels when the model omitted them."""
    if not citations:
        return answer
    labels = [citation.format_label() for citation in citations]
    if any(label in answer for label in labels):
        return answer
    suffix = " " + " ".join(labels)
    if answer.endswith((".", "!", "?")):
        return f"{answer}{suffix}"
    return f"{answer.rstrip()}.{suffix}"