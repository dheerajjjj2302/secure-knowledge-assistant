#!/usr/bin/env python3
"""CLI helper to run document ingestion and inspect chunk output (Phase 4)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config import get_settings
from app.ingestion import ChunkingConfig, ingest_documents


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Ingest Markdown knowledge-base documents")
    parser.add_argument(
        "--source",
        type=Path,
        default=settings.docs_path,
        help="Knowledge-base directory containing Markdown files",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to write ingestion JSON output",
    )
    parser.add_argument("--target-tokens", type=int, default=450)
    parser.add_argument("--overlap-tokens", type=int, default=50)
    args = parser.parse_args()

    result = ingest_documents(
        args.source,
        chunking_config=ChunkingConfig(
            target_tokens=args.target_tokens,
            overlap_tokens=args.overlap_tokens,
        ),
    )

    payload = json.loads(result.to_json())
    print(json.dumps(payload["summary"], indent=2))

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result.to_json(), encoding="utf-8")
        print(f"Wrote ingestion output to {args.output}")


if __name__ == "__main__":
    main()