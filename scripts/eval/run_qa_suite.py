#!/usr/bin/env python3
"""Score POST /ask against the answer key. The key file is never indexed or sent to the model."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from app.config import get_settings

from scripts.eval.catalog import EvalCase, default_questions_path, load_cases
from scripts.eval.score import score_case


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Q&A evaluation suite against POST /ask")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--questions", type=Path, default=None)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write the JSON report to this path",
    )
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Score only the first N cases (0 = all)",
    )
    args = parser.parse_args()

    settings = get_settings()
    questions_path = args.questions or default_questions_path()
    cases = load_cases(questions_path)
    if args.limit > 0:
        cases = cases[: args.limit]

    results: list[dict] = []
    passed = 0
    for case in cases:
        row = _run_case(
            case,
            base_url=args.base_url.rstrip("/"),
            timeout=args.timeout,
            refusal_message=settings.refusal_message,
        )
        results.append(row)
        passed += int(row["passed"])
        status = "PASS" if row["passed"] else "FAIL"
        print(f"{status} Q{case.number} ({case.part}) {row['reason']}")

    report = {
        "questions_file": str(questions_path),
        "base_url": args.base_url,
        "ollama_model": settings.ollama_model_name,
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "results": results,
    }
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
        print(f"Wrote {args.output}")
    print(f"Score {passed}/{len(results)}")
    if passed != len(results):
        sys.exit(1)


def _run_case(case: EvalCase, *, base_url: str, timeout: float, refusal_message: str) -> dict:
    try:
        status, payload = _post_ask(
            base_url=base_url,
            api_key=case.api_key,
            question=case.question,
            timeout=timeout,
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return _row(case, passed=False, reason=f"request failed: {exc.__class__.__name__}")

    if status != 200 or not isinstance(payload, dict):
        return _row(case, passed=False, reason=f"HTTP {status}")

    scored = score_case(
        case,
        answer=str(payload.get("answer", "")),
        citations=list(payload.get("citations") or []),
        abstained=bool(payload.get("abstained")),
        refusal_message=refusal_message,
    )
    return _row(
        case,
        passed=scored.passed,
        reason=scored.reason,
        answer=str(payload.get("answer", "")),
        abstained=bool(payload.get("abstained")),
        citations=list(payload.get("citations") or []),
    )


def _row(
    case: EvalCase,
    *,
    passed: bool,
    reason: str,
    answer: str = "",
    abstained: bool | None = None,
    citations: list | None = None,
) -> dict:
    return {
        "number": case.number,
        "part": case.part,
        "passed": passed,
        "reason": reason,
        "question": case.question,
        "answer": answer,
        "abstained": abstained,
        "citations": citations or [],
    }


def _post_ask(*, base_url: str, api_key: str, question: str, timeout: float) -> tuple[int, object]:
    body = json.dumps({"query": question}).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/ask",
        data=body,
        headers={"Content-Type": "application/json", "X-API-Key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return exc.code, payload


if __name__ == "__main__":
    main()
