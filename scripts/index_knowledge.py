#!/usr/bin/env python3
"""Index Phase 4 chunks into ChromaDB (Phase 5)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config import get_settings
from app.indexing import index_knowledge_base
from app.ingestion import ChunkingConfig
from app.vectorstore import create_chroma_client
from app.vectorstore.repository import VectorStoreRepository


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Embed and index knowledge-base chunks")
    parser.add_argument("--source", type=Path, default=settings.docs_path)
    parser.add_argument(
        "--collection",
        default=None,
        help="Chroma collection (default: CHROMA_COLLECTION, usually knowledge_prod)",
    )
    parser.add_argument(
        "--granularity",
        choices=("subsection", "section"),
        default="subsection",
        help="subsection = production ### chunks; section = one chunk per ## chapter",
    )
    parser.add_argument(
        "--stats-only",
        action="store_true",
        help="Print collection statistics and exit",
    )
    args = parser.parse_args()

    if args.collection:
        settings = settings.model_copy(update={"chroma_collection": args.collection})

    if args.stats_only:
        repo = VectorStoreRepository(create_chroma_client(settings), settings.chroma_collection)
        stats = repo.statistics()
        print(json.dumps({"collection": stats.name, "count": stats.count}, indent=2))
        return

    chunking = ChunkingConfig(
        target_tokens=settings.ingest_target_tokens,
        overlap_tokens=settings.ingest_overlap_tokens,
        tokens_per_word=settings.ingest_tokens_per_word,
        granularity=args.granularity,
    )
    result = index_knowledge_base(args.source, settings=settings, chunking_config=chunking)
    print(
        json.dumps(
            {
                "documents_processed": result.documents_processed,
                "documents_skipped": result.documents_skipped,
                "chunks_generated": result.chunks_generated,
                "chunks_indexed": result.chunks_indexed,
                "embedding_model": result.embedding_model,
                "collection_name": result.collection_name,
                "team_counts": result.team_counts.model_dump(),
                "stale_chunks_removed": result.stale_chunks_removed,
                "failures": [f.model_dump() for f in result.failures],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()