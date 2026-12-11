#!/usr/bin/env python3
"""Score every answer-key question through the agent. Does not index the key."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.agent import run_agent
from app.auth.api_keys import get_principal
from app.config import get_settings

from scripts.eval.catalog import load_cases
from scripts.eval.score import score_case


def main() -> None:
    parser = argparse.ArgumentParser(description="In-process answer accuracy")
    parser.add_argument("--output", type=Path, default=Path("reports/answers.json"))
    parser.add_argument("--numbers", default="", help="Comma-separated question numbers to score")
    args = parser.parse_args()
    settings = get_settings()
    wanted = {int(part) for part in args.numbers.split(",") if part.strip()}
    rows = []
    passed = 0
    cases = load_cases()
    if wanted:
        cases = [case for case in cases if case.number in wanted]
    for case in cases:
        result = run_agent(case.question, get_principal(case.api_key), settings=settings)
        citations = [
            {
                "doc_id": citation.doc_id,
                "document_title": citation.document_title,
                "section": citation.subsection_title or citation.section_title,
                "version": citation.version,
            }
            for citation in result.citations
        ]
        scored = score_case(
            case,
            answer=result.answer,
            citations=citations,
            abstained=result.abstained,
            refusal_message=settings.refusal_message,
        )
        passed += int(scored.passed)
        row = {
            "number": case.number,
            "passed": scored.passed,
            "reason": scored.reason,
            "abstained": result.abstained,
            "answer": result.answer,
            "citations": citations,
        }
        rows.append(row)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(f"Q{case.number} {'PASS' if scored.passed else 'FAIL'} {scored.reason}", flush=True)
    print(f"Score {passed}/{len(rows)}", flush=True)
    if passed != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
