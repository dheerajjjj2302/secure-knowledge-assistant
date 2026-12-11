"""Evidence grading abstraction."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol

from app.agent.prompts import (
    GRADE_JSON_SCHEMA,
    GRADE_SYSTEM_INSTRUCTION,
    build_grade_user_prompt,
)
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


class GeminiEvidenceGrader:
    """Gemini-backed evidence grader using google-genai."""

    def __init__(self, client: Any, *, model_name: str, timeout_seconds: float = 60.0) -> None:
        self._client = client
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds

    def grade(self, *, question: str, evidence: tuple[EvidenceItem, ...]) -> GradeResult:
        if not evidence:
            return GradeResult(relevant=False, reason="No evidence", supporting_evidence_ids=())

        from google.genai import types

        user_prompt = build_grade_user_prompt(question, evidence)
        try:
            response = self._client.models.generate_content(
                model=self._model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=GRADE_SYSTEM_INSTRUCTION,
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_json_schema=GRADE_JSON_SCHEMA,
                    http_options=types.HttpOptions(timeout=int(self._timeout_seconds * 1000)),
                ),
            )
        except Exception as exc:
            _logger.exception("Evidence grading failed")
            raise RuntimeError("Evidence grading failed") from exc

        raw = getattr(response, "text", "") or ""
        parsed = _parse_grade_json(raw)
        return validate_grade_result(parsed, evidence)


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