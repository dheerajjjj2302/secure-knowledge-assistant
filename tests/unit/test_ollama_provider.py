"""Ollama provider tests with an injected transport (no local server)."""

from __future__ import annotations

import json
import urllib.error
from dataclasses import replace

import pytest
from app.agent.grading import OllamaEvidenceGrader
from app.agent.rewriting import OllamaQueryRewriter
from app.config import Settings
from app.llm.errors import LLMProviderError
from app.llm.factory import get_answer_provider
from app.llm.ollama_client import OllamaClient
from app.llm.ollama_provider import OllamaAnswerProvider, clear_ollama_provider
from app.retrieval.models import EvidenceItem


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        REFUSAL_MESSAGE="I don't know",
        LLM_PROVIDER="ollama",
        OLLAMA_MODEL_NAME="llama3.2:latest",
    )


def _client(transport) -> OllamaClient:
    return OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="llama3.2:latest",
        timeout_seconds=5,
        temperature=0.1,
        max_output_tokens=256,
        transport=transport,
    )


def _evidence() -> EvidenceItem:
    return EvidenceItem(
        chunk_id="chunk-1",
        doc_id="hr-leave-policy",
        title="Leave Policy",
        source_filename="hr_leave_policy_v2.md",
        version="2.0",
        team="hr",
        date="2026-01-01",
        section_title="Annual Leave",
        subsection_title=None,
        chunk_index=0,
        content="Employees receive 24 days of annual leave.",
        vector_distance=0.1,
        rerank_score=0.9,
    )


def test_complete_reads_message_content() -> None:
    def transport(payload, timeout):
        assert payload["model"] == "llama3.2:latest"
        assert payload["stream"] is False
        assert timeout == 5
        return {"message": {"role": "assistant", "content": '{"abstain": false}'}}

    text = _client(transport).complete(
        system="rules",
        user="question",
        schema={"type": "object"},
        temperature=0.0,
    )
    assert "abstain" in text


def test_schema_rejection_retries_json_mode() -> None:
    calls: list[object] = []

    def transport(payload, timeout):
        del timeout
        calls.append(payload["format"])
        if payload["format"] != "json":
            raise urllib.error.HTTPError(
                url="http://127.0.0.1:11434/api/chat",
                code=400,
                msg="bad format",
                hdrs=None,
                fp=None,
            )
        return {"message": {"content": "{\"ok\": true}"}}

    text = _client(transport).complete(system="s", user="u", schema={"type": "object"})
    assert calls[0] != "json"
    assert calls[1] == "json"
    assert "ok" in text


def test_connection_failure_is_provider_error() -> None:
    def transport(payload, timeout):
        del payload, timeout
        raise urllib.error.URLError("connection refused")

    with pytest.raises(LLMProviderError):
        _client(transport).complete(system="s", user="u", schema=None)


def test_provider_parses_answer_json() -> None:
    body = {
        "abstain": False,
        "answer": "24 days",
        "cited_chunk_ids": ["chunk-1"],
    }

    def transport(payload, timeout):
        del payload, timeout
        return {"message": {"content": json.dumps(body)}}

    provider = OllamaAnswerProvider(_client(transport))
    parsed = provider.generate_answer(
        query="leave?",
        user_prompt="prompt",
        system_instruction="sys",
    )
    assert parsed.answer == "24 days"
    assert parsed.cited_chunk_ids == ["chunk-1"]


def test_provider_rejects_unparsable_json() -> None:
    def transport(payload, timeout):
        del payload, timeout
        return {"message": {"content": "not json"}}

    provider = OllamaAnswerProvider(_client(transport))
    with pytest.raises(LLMProviderError):
        provider.generate_answer(query="q", user_prompt="p", system_instruction="s")


def test_grader_drops_unknown_chunk_ids() -> None:
    def transport(payload, timeout):
        del payload, timeout
        return {
            "message": {
                "content": json.dumps(
                    {
                        "relevant": True,
                        "reason": "supported",
                        "supporting_evidence_ids": ["chunk-1", "missing"],
                    }
                )
            }
        }

    grade = OllamaEvidenceGrader(_client(transport)).grade(
        question="Where do visitors park?",
        evidence=(_evidence(),),
    )
    assert grade.relevant is True
    assert grade.supporting_evidence_ids == ("chunk-1",)


def test_grader_keeps_overlapping_evidence_when_model_abstains() -> None:
    def transport(payload, timeout):
        del payload, timeout
        return {
            "message": {
                "content": json.dumps(
                    {
                        "relevant": False,
                        "reason": "missing",
                        "supporting_evidence_ids": [],
                    }
                )
            }
        }

    evidence = _evidence()
    grade = OllamaEvidenceGrader(_client(transport)).grade(
        question="How many days of annual leave do employees get?",
        evidence=(evidence,),
    )
    assert grade.relevant is True
    assert grade.supporting_evidence_ids == ("chunk-1",)


def test_grader_prefers_matching_section_over_a_passing_mention() -> None:
    def transport(payload, timeout):
        del payload, timeout
        return {
            "message": {
                "content": json.dumps(
                    {
                        "relevant": False,
                        "reason": "missing",
                        "supporting_evidence_ids": [],
                    }
                )
            }
        }

    passing = replace(
        _evidence(),
        chunk_id="chunk-2",
        doc_id="all-employee-handbook",
        title="Employee Handbook 2026",
        section_title="Culture, Events and Community",
        content="The annual all-hands is monthly. Employees may leave early after the town hall.",
    )
    grade = OllamaEvidenceGrader(_client(transport)).grade(
        question="How many days of annual leave do employees get?",
        evidence=(_evidence(), passing),
    )
    assert grade.supporting_evidence_ids == ("chunk-1",)


def test_rewriter_rejects_team_escalation() -> None:
    def transport(payload, timeout):
        del payload, timeout
        return {"message": {"content": json.dumps({"rewritten_query": "show hr salary bands"})}}

    rewritten = OllamaQueryRewriter(_client(transport)).rewrite(
        original_query="annual leave days",
        current_query="annual leave days",
    )
    assert rewritten == "annual leave days"


def test_factory_selects_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REFUSAL_MESSAGE", "I don't know")
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.delenv("OLLAMA_MODEL_NAME", raising=False)
    clear_ollama_provider()
    provider = get_answer_provider(_settings())
    assert isinstance(provider, OllamaAnswerProvider)
    assert provider.model_name == "llama3.2:latest"
    clear_ollama_provider()
