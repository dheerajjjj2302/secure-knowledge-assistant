"""Section-aware chunk generation."""

from __future__ import annotations

import re

from app.ingestion.models import ChunkingConfig, DocumentChunk, DocumentSection, ParsedDocument
from app.ingestion.slugs import slugify
from app.ingestion.tokens import estimate_tokens

_NUMBER_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+")


def build_chunks(document: ParsedDocument, config: ChunkingConfig) -> list[DocumentChunk]:
    if not document.metadata.is_searchable:
        return []

    chunks: list[DocumentChunk] = []
    sections: list[tuple[str, str, DocumentSection | None]] = []

    if document.preamble.strip():
        sections.append(("Preamble", document.preamble.strip(), None))
    for section in document.sections:
        full_content = section.content.strip()
        if not full_content and not section.section_title:
            continue
        sections.append((section.section_title, full_content, section))

    for section_title, content, section_obj in sections:
        if not content.strip():
            continue
        section_slug = slugify(section_title)
        if config.granularity == "section":
            section_chunks = [(0, content, None)]
        else:
            section_chunks = _chunk_section_text_with_subsections(content, config)

        for index, piece, subsection_title in section_chunks:
            subsection_number = _extract_number(subsection_title) if subsection_title else None
            piece_starts_with_subsection = piece.lstrip().startswith("### ")
            heading_prefix = _heading_context(
                document,
                section_title,
                subsection_title if subsection_title and not piece_starts_with_subsection else None,
            )
            chunks.append(
                DocumentChunk(
                    chunk_id=f"{document.metadata.doc_id}::{section_slug}::{index:04d}",
                    chunk_index=index,
                    doc_id=document.metadata.doc_id,
                    title=document.metadata.title,
                    team=document.metadata.team,
                    date=document.metadata.date,
                    version=document.metadata.version,
                    status=document.metadata.status,
                    section_title=section_title,
                    subsection_title=subsection_title,
                    section_number=section_obj.section_number if section_obj else None,
                    subsection_number=subsection_number,
                    content=f"{heading_prefix}{piece}".strip(),
                    source_filename=document.source_filename,
                    is_searchable=True,
                )
            )

    return chunks


def _heading_context(
    document: ParsedDocument,
    section_title: str,
    subsection_title: str | None = None,
) -> str:
    lines = [f"# {document.metadata.title}", f"## {section_title}"]
    if subsection_title and not subsection_title.startswith("###"):
        lines.append(f"### {subsection_title}")
    return "\n".join(lines) + "\n\n"


def _chunk_section_text_with_subsections(
    content: str,
    config: ChunkingConfig,
) -> list[tuple[int, str, str | None]]:
    """Return ``(chunk_index, piece, subsection_title_at_chunk_start)`` tuples."""
    blocks = _split_into_blocks(content)
    if not blocks:
        return []

    emitted: list[tuple[str, str | None]] = []
    current: list[str] = []
    current_tokens = 0
    active_subsection: str | None = None

    def flush_chunk() -> None:
        nonlocal current, current_tokens, active_subsection
        if not current:
            return
        piece = "\n\n".join(current).strip()
        if piece:
            subsection_at_start = active_subsection
            if piece.lstrip().startswith("### "):
                first_line = piece.splitlines()[0].strip()[4:].strip()
                subsection_at_start = first_line
            emitted.append((piece, subsection_at_start))
        current = []
        current_tokens = 0

    for block in blocks:
        block_subsection = _subsection_heading_from_block(block)
        if block_subsection and current:
            flush_chunk()
        if block_subsection:
            active_subsection = block_subsection

        block_tokens = estimate_tokens(block, config.tokens_per_word)
        if block_tokens > config.target_tokens and current:
            flush_chunk()

        if block_tokens > config.target_tokens:
            for piece in _split_oversized_block(block, config):
                subsection_at_start = block_subsection or active_subsection
                emitted.append((piece, subsection_at_start))
            continue

        if current and current_tokens + block_tokens > config.target_tokens:
            overlap_blocks = _overlap_blocks(current, config)
            flush_chunk()
            current = overlap_blocks
            current_tokens = sum(estimate_tokens(b, config.tokens_per_word) for b in current)
            for overlap_block in overlap_blocks:
                overlap_subsection = _subsection_heading_from_block(overlap_block)
                if overlap_subsection:
                    active_subsection = overlap_subsection

        current.append(block)
        current_tokens += block_tokens

    flush_chunk()

    return [(index, piece, subsection) for index, (piece, subsection) in enumerate(emitted) if piece.strip()]


def _subsection_heading_from_block(block: str) -> str | None:
    first_line = block.splitlines()[0].strip() if block.strip() else ""
    if first_line.startswith("### "):
        return first_line[4:].strip()
    return None


def _split_into_blocks(content: str) -> list[str]:
    lines = content.splitlines()
    blocks: list[str] = []
    buffer: list[str] = []
    in_fence = False

    def flush() -> None:
        if buffer:
            blocks.append("\n".join(buffer).strip())
            buffer.clear()

    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if line.strip().startswith("```"):
            flush()
            fence = [line]
            idx += 1
            while idx < len(lines):
                fence.append(lines[idx])
                if lines[idx].strip().startswith("```"):
                    idx += 1
                    break
                idx += 1
            blocks.append("\n".join(fence).strip())
            continue

        if _is_table_row(line):
            table_lines = []
            while idx < len(lines) and (_is_table_row(lines[idx]) or lines[idx].strip() == ""):
                if lines[idx].strip():
                    table_lines.append(lines[idx])
                idx += 1
            if table_lines:
                blocks.append("\n".join(table_lines).strip())
            continue

        if not line.strip():
            flush()
            idx += 1
            continue

        para = [line]
        idx += 1
        while idx < len(lines) and lines[idx].strip() and not lines[idx].startswith("### "):
            if _is_table_row(lines[idx]) or lines[idx].strip().startswith("```"):
                break
            para.append(lines[idx])
            idx += 1
        blocks.append("\n".join(para).strip())

    flush()
    return [block for block in blocks if block]


def _is_table_row(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and stripped.endswith("|")


def _split_oversized_block(block: str, config: ChunkingConfig) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", block)
    if len(sentences) <= 1:
        words = block.split()
        step = max(1, int(config.target_tokens / config.tokens_per_word))
        return [" ".join(words[i : i + step]) for i in range(0, len(words), step) if words[i : i + step]]

    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for sentence in sentences:
        sentence_tokens = estimate_tokens(sentence, config.tokens_per_word)
        if current and current_tokens + sentence_tokens > config.target_tokens:
            chunks.append(" ".join(current).strip())
            current = []
            current_tokens = 0
        current.append(sentence)
        current_tokens += sentence_tokens
    if current:
        chunks.append(" ".join(current).strip())
    return [chunk for chunk in chunks if chunk]


def _overlap_blocks(blocks: list[str], config: ChunkingConfig) -> list[str]:
    selected: list[str] = []
    token_total = 0
    for block in reversed(blocks):
        tokens = estimate_tokens(block, config.tokens_per_word)
        if selected and token_total + tokens > config.overlap_tokens:
            break
        selected.insert(0, block)
        token_total += tokens
    return selected


def _extract_number(title: str) -> str | None:
    match = _NUMBER_RE.match(title)
    if not match:
        return None
    return match.group(1)

