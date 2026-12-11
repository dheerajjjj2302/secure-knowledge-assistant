"""POST /ask API tests."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.agent.models import AgentRunResult
from app.audit.logger import clear_audit_sink, set_audit_sink
from app.audit.storage import AuditSink
from app.config import clear_settings_cache
from app.llm.models import Citation
from app.main import create_app


REFUSAL = "I don't know"


class _MemoryAuditSink(AuditSink):
    def __init__(self) -> None:
        self.events: list[dict] = []

    def append(self, event: dict) -> None:
        self.events.append(event)


@pytest.fixture
def client() -> TestClient:
    clear_settings_cache()
    clear_audit_sink()
    sink = _MemoryAuditSink()
    set_audit_sink(sink)
    return TestClient(create_app())


def _citation() -> Citation:
    return Citation(
        doc_id="hr-leave-policy",
        document_title="Leave Policy",
        version="2.0",
        section_title="Annual Leave",
        subsection_title=None,
        source_filename="hr_leave_policy_v2.md",
        chunk_id="hr-leave-policy::annual::0000",
    )


def test_successful_authenticated_ask(client: TestClient) -> None:
    with patch("app.api.ask.run_agent") as run_agent:
        run_agent.return_value = AgentRunResult(
            original_query="annual leave",
            intent="search",
            answer="Employees receive 24 days of annual leave.",
            citations=[_citation()],
            abstained=False,
        )
        response = client.post(
            "/ask",
            json={"query": "How many annual leave days?"},
            headers={"X-API-Key": "hr_key"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["abstained"] is False
    assert "24 days" in body["answer"]
    assert body["citations"][0]["doc_id"] == "hr-leave-policy"
    assert "intent" not in body
    run_agent.assert_called_once()
    assert run_agent.call_args.kwargs.get("record_audit") is False


def test_missing_api_key_returns_401(client: TestClient) -> None:
    response = client.post("/ask", json={"query": "hello"})
    assert response.status_code == 401


def test_invalid_api_key_returns_401(client: TestClient) -> None:
    response = client.post(
        "/ask",
        json={"query": "hello"},
        headers={"X-API-Key": "not-valid"},
    )
    assert response.status_code == 401


def test_empty_query_returns_422(client: TestClient) -> None:
    response = client.post(
        "/ask",
        json={"query": "   "},
        headers={"X-API-Key": "hr_key"},
    )
    assert response.status_code == 422


def test_oversized_query_returns_422(client: TestClient) -> None:
    response = client.post(
        "/ask",
        json={"query": "x" * 2001},
        headers={"X-API-Key": "hr_key"},
    )
    assert response.status_code == 422


def test_abstention_response(client: TestClient) -> None:
    with patch("app.api.ask.run_agent") as run_agent:
        run_agent.return_value = AgentRunResult(
            original_query="salary",
            intent="search",
            answer=REFUSAL,
            citations=[],
            abstained=True,
        )
        response = client.post(
            "/ask",
            json={"query": "Band C salary"},
            headers={"X-API-Key": "finance_key"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body == {"answer": REFUSAL, "citations": [], "abstained": True}


def test_finance_does_not_receive_hr_content(client: TestClient) -> None:
    with patch("app.api.ask.run_agent") as run_agent:
        run_agent.return_value = AgentRunResult(
            original_query="salary bands",
            intent="search",
            answer=REFUSAL,
            citations=[],
            abstained=True,
        )
        response = client.post(
            "/ask",
            json={"query": "salary bands"},
            headers={"X-API-Key": "finance_key"},
        )
    assert response.status_code == 200
    assert response.json()["answer"] == REFUSAL
    assert response.json()["citations"] == []


def test_general_does_not_receive_hr_content(client: TestClient) -> None:
    with patch("app.api.ask.run_agent") as run_agent:
        run_agent.return_value = AgentRunResult(
            original_query="annual leave entitlement",
            intent="search",
            answer=REFUSAL,
            citations=[],
            abstained=True,
        )
        response = client.post(
            "/ask",
            json={"query": "annual leave entitlement"},
            headers={"X-API-Key": "general_key"},
        )
    assert response.status_code == 200
    assert response.json()["abstained"] is True


def test_agent_failure_returns_500(client: TestClient) -> None:
    with patch("app.api.ask.run_agent") as run_agent:
        run_agent.side_effect = RuntimeError("boom")
        response = client.post(
            "/ask",
            json={"query": "question"},
            headers={"X-API-Key": "hr_key"},
        )
    assert response.status_code == 500
    assert response.json()["detail"] == "Internal server error"


def test_response_has_no_internal_fields(client: TestClient) -> None:
    with patch("app.api.ask.run_agent") as run_agent:
        run_agent.return_value = AgentRunResult(
            original_query="q",
            intent="search",
            answer="ok",
            citations=[_citation()],
            abstained=False,
            rewrite_count=1,
            rewritten_query="retry",
            error=None,
        )
        response = client.post(
            "/ask",
            json={"query": "q"},
            headers={"X-API-Key": "hr_key"},
        )
    payload = response.text.lower()
    assert "rewritten_query" not in payload
    assert "chunk" not in payload
    assert "evidence" not in payload


def test_ask_audit_single_event_without_api_key(client: TestClient) -> None:
    sink = _MemoryAuditSink()
    set_audit_sink(sink)
    with patch("app.api.ask.run_agent") as run_agent:
        run_agent.return_value = AgentRunResult(
            original_query="leave",
            intent="search",
            answer="24 days",
            citations=[_citation()],
            abstained=False,
        )
        client.post(
            "/ask",
            json={"query": "leave"},
            headers={"X-API-Key": "hr_key"},
        )
    ask_events = [event for event in sink.events if event.get("tool") == "ask"]
    assert len(ask_events) == 1
    assert ask_events[0]["team"] == "hr"
    serialized = str(sink.events)
    assert "hr_key" not in serialized
    assert "X-API-Key" not in serialized