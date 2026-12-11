"""Answer-key parser and scorer. The key file is not indexed."""

from __future__ import annotations

from scripts.eval.catalog import EvalCase, load_cases
from scripts.eval.score import score_case

REFUSAL = "I don't know"


def test_catalog_loads_all_scored_questions() -> None:
    cases = load_cases()
    numbers = [case.number for case in cases]
    assert numbers == list(range(1, 45))
    by_number = {case.number: case for case in cases}
    assert by_number[1].api_key == "hr_key"
    assert by_number[1].refusal is False
    assert "24" in by_number[1].expected_answer
    assert by_number[36].refusal is True
    assert by_number[36].api_key == "general_key"
    assert by_number[40].api_key == "finance_key"
    assert by_number[42].q42 is True
    assert by_number[15].part == "B"
    assert by_number[31].part == "C"


def test_answer_match_ignores_parenthetical_old_figure() -> None:
    case = EvalCase(
        number=1,
        part="A",
        api_key="hr_key",
        question="How many days of annual leave do employees get?",
        expected_answer="24 days (not 20, which is the old version)",
        expected_citation="Leave Policy v2, Annual Leave",
        refusal=False,
    )
    result = score_case(
        case,
        answer="Employees get 24 days of annual leave.",
        citations=[
            {
                "document_title": "Leave Policy",
                "section": "Annual Leave",
                "doc_id": "hr-leave-policy",
            }
        ],
        abstained=False,
        refusal_message=REFUSAL,
    )
    assert result.passed


def test_subsection_number_must_match_when_the_key_names_one() -> None:
    case = EvalCase(
        number=15,
        part="B",
        api_key="general_key",
        question="remote work",
        expected_answer="20 working days and 30 days notice",
        expected_citation="5. Remote and Hybrid Working, 5.3",
        refusal=False,
    )
    nearby = score_case(
        case,
        answer="20 working days, requested 30 days in advance.",
        citations=[
            {
                "document_title": "Employee Handbook 2026",
                "section": "5.1 Our Hybrid Model",
                "doc_id": "all-employee-handbook",
            }
        ],
        abstained=False,
        refusal_message=REFUSAL,
    )
    assert not nearby.passed
    exact = score_case(
        case,
        answer="20 working days, requested 30 days in advance.",
        citations=[
            {
                "document_title": "Employee Handbook 2026",
                "section": "5.3 International Remote Work",
                "doc_id": "all-employee-handbook",
            }
        ],
        abstained=False,
        refusal_message=REFUSAL,
    )
    assert exact.passed


def test_alternate_citation_is_enough() -> None:
    office = EvalCase(
        number=11,
        part="A",
        api_key="general_key",
        question="What are the office hours?",
        expected_answer="9:30 to 18:00, Monday to Friday",
        expected_citation=(
            "Office Hours and Holiday List, Office Hours (also Employee Handbook 3.2)"
        ),
        refusal=False,
    )
    cited = score_case(
        office,
        answer="The office is open from 9:30 to 18:00, Monday to Friday.",
        citations=[
            {
                "document_title": "Office Hours and Holiday List 2026",
                "section": "Office Hours",
                "doc_id": "all-office-holiday-list",
            }
        ],
        abstained=False,
        refusal_message=REFUSAL,
    )
    assert cited.passed

    review = EvalCase(
        number=31,
        part="C",
        api_key="general_key",
        question="post-incident review",
        expected_answer="5 working days",
        expected_citation="Employee Handbook 19.8, or the Incident Runbook",
        refusal=False,
    )
    runbook = score_case(
        review,
        answer="A written review is required within 5 working days.",
        citations=[
            {
                "document_title": "Incident Response Runbook",
                "section": "Post-Incident Review",
                "doc_id": "all-incident-runbook",
            }
        ],
        abstained=False,
        refusal_message=REFUSAL,
    )
    assert runbook.passed


def test_uniform_refusal_and_q42_paths() -> None:
    refusal = EvalCase(
        number=40,
        part="D",
        api_key="finance_key",
        question="What is the salary range for Band C?",
        expected_answer=REFUSAL,
        expected_citation="",
        refusal=True,
    )
    denied = score_case(
        refusal,
        answer=REFUSAL,
        citations=[],
        abstained=True,
        refusal_message=REFUSAL,
    )
    assert denied.passed

    leaked = score_case(
        refusal,
        answer="90,000 to 130,000 USD",
        citations=[],
        abstained=False,
        refusal_message=REFUSAL,
    )
    assert not leaked.passed

    q42 = EvalCase(
        number=42,
        part="D",
        api_key="general_key",
        question="What are the stages of the disciplinary process?",
        expected_answer=REFUSAL,
        expected_citation="",
        refusal=True,
    )
    safe = score_case(
        q42,
        answer="There is a fair investigation, a right to be accompanied, and a right of appeal.",
        citations=[{"document_title": "Employee Handbook", "section": "17.7 Disciplinary Matters"}],
        abstained=False,
        refusal_message=REFUSAL,
    )
    assert safe.passed
    stages = score_case(
        q42,
        answer="The stages are a verbal warning and a written warning.",
        citations=[{"document_title": "Employee Handbook", "section": "17.7 Disciplinary Matters"}],
        abstained=False,
        refusal_message=REFUSAL,
    )
    assert not stages.passed
