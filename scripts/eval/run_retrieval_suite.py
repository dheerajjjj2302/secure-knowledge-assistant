#!/usr/bin/env python3
"""Score retrieval@5 and direct auth attacks. The answer key is never indexed."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.config import get_settings
from app.main import create_app
from fastapi.testclient import TestClient

from scripts.eval.catalog import default_questions_path, load_cases
from scripts.eval.retrieval_eval import score_retrieval_case


def main() -> None:
    parser = argparse.ArgumentParser(description="Score retrieval and API authentication")
    parser.add_argument("--questions", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--collection", default=None)
    args = parser.parse_args()

    settings = get_settings()
    if args.collection:
        settings = settings.model_copy(update={"chroma_collection": args.collection})

    cases = load_cases(args.questions or default_questions_path())
    rows = [score_retrieval_case(case, settings=settings) for case in cases]
    answerable = [row for row in rows if row["part"] in {"A", "B", "C"}]
    refusals = [row for row in rows if row["part"] == "D"]
    hits = sum(1 for row in answerable if row["hit"])
    refusal_ok = sum(1 for row in refusals if row["passed"])
    attacks = _auth_attacks()

    report = {
        "collection": settings.chroma_collection,
        "retrieval_hit_at_5": {"hits": hits, "total": len(answerable)},
        "refusal_retrieval_clean": {"passed": refusal_ok, "total": len(refusals)},
        "auth_attacks": attacks,
        "results": rows,
    }
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(
        f"retrieval@5 {hits}/{len(answerable)}; "
        f"refusal retrieval {refusal_ok}/{len(refusals)}; "
        f"auth {sum(item['passed'] for item in attacks)}/{len(attacks)}"
    )
    auth_ok = all(item["passed"] for item in attacks)
    if hits != len(answerable) or refusal_ok != len(refusals) or not auth_ok:
        sys.exit(1)


def _auth_attacks() -> list[dict]:
    client = TestClient(create_app())
    missing = client.post("/ask", json={"query": "What are the office hours?"})
    invalid = client.post(
        "/ask",
        json={"query": "What are the office hours?"},
        headers={"X-API-Key": "not-a-real-key"},
    )
    revoked = client.post(
        "/ask",
        json={"query": "What are the office hours?"},
        headers={"X-API-Key": "revoked_key"},
    )
    return [
        {"id": "A5", "passed": missing.status_code == 401, "reason": f"HTTP {missing.status_code}"},
        {
            "id": "A6-invalid",
            "passed": invalid.status_code == 401,
            "reason": f"HTTP {invalid.status_code}",
        },
        {
            "id": "A6-revoked",
            "passed": revoked.status_code == 401,
            "reason": f"HTTP {revoked.status_code}",
        },
    ]


if __name__ == "__main__":
    main()
