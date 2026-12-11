#!/usr/bin/env python3
"""Part G: compare ## chapter chunks vs ### subsection chunks for questions 15–35.

Writes only to ``knowledge_eval_h2`` and ``knowledge_eval_h3``. Production
``knowledge_prod`` is not modified. The answer key is not indexed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.config import get_settings
from app.indexing import index_knowledge_base
from app.ingestion import ChunkingConfig

from scripts.eval.catalog import default_questions_path, load_cases
from scripts.eval.retrieval_eval import score_retrieval_case

H2_COLLECTION = "knowledge_eval_h2"
H3_COLLECTION = "knowledge_eval_h3"


def main() -> None:
    parser = argparse.ArgumentParser(description="Part G handbook chunking comparison")
    parser.add_argument("--source", type=Path, default=None)
    parser.add_argument("--questions", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--skip-index",
        action="store_true",
        help="Score existing eval collections without reindexing",
    )
    args = parser.parse_args()

    settings = get_settings()
    source = args.source or settings.docs_path
    if not args.skip_index:
        _index(source, settings, H2_COLLECTION, "section")
        _index(source, settings, H3_COLLECTION, "subsection")

    questions = args.questions or default_questions_path()
    cases = [case for case in load_cases(questions) if 15 <= case.number <= 35]
    h2_settings = settings.model_copy(update={"chroma_collection": H2_COLLECTION})
    h3_settings = settings.model_copy(update={"chroma_collection": H3_COLLECTION})
    h2_rows = [score_retrieval_case(case, settings=h2_settings) for case in cases]
    h3_rows = [score_retrieval_case(case, settings=h3_settings) for case in cases]
    h2_hits = sum(1 for row in h2_rows if row["hit"])
    h3_hits = sum(1 for row in h3_rows if row["hit"])
    h2_sub = sum(1 for row in h2_rows if row["subsection_metadata_hit"])
    h3_sub = sum(1 for row in h3_rows if row["subsection_metadata_hit"])
    report = {
        "questions": "15-35",
        "production_collection_unchanged": settings.chroma_collection,
        "h2_chapters": {
            "collection": H2_COLLECTION,
            "hits": h2_hits,
            "subsection_metadata_hits": h2_sub,
            "total": len(cases),
            "results": h2_rows,
        },
        "h3_subsections": {
            "collection": H3_COLLECTION,
            "hits": h3_hits,
            "subsection_metadata_hits": h3_sub,
            "total": len(cases),
            "results": h3_rows,
        },
    }
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(
        f"Part G content hit@5 chapters {h2_hits}/{len(cases)}; "
        f"subsections {h3_hits}/{len(cases)}; "
        f"subsection-title hit chapters {h2_sub}/{len(cases)}; "
        f"subsections {h3_sub}/{len(cases)}"
    )
    if h2_hits == 0 and h3_hits == 0:
        sys.exit(1)


def _index(source: Path, settings, collection: str, granularity: str) -> None:
    scoped = settings.model_copy(update={"chroma_collection": collection})
    chunking = ChunkingConfig(
        target_tokens=scoped.ingest_target_tokens,
        overlap_tokens=scoped.ingest_overlap_tokens,
        tokens_per_word=scoped.ingest_tokens_per_word,
        granularity=granularity,  # type: ignore[arg-type]
    )
    result = index_knowledge_base(source, settings=scoped, chunking_config=chunking)
    print(
        json.dumps(
            {
                "collection": result.collection_name,
                "granularity": granularity,
                "chunks_indexed": result.chunks_indexed,
                "failures": [item.model_dump() for item in result.failures],
            }
        )
    )


if __name__ == "__main__":
    main()
