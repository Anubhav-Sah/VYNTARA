"""Document text chunking preserving PDF page boundaries and overlap."""

from dataclasses import dataclass
import re

_PAGE_SPLIT_RE = re.compile(r"\[Page (\d+)\]\n")


@dataclass(frozen=True)
class TextChunk:
    """Single overlapping text segment prepared for vector indexing."""

    chunk_index: int
    page_number: int | None
    content: str
    token_count: int


def _split_segment(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    clean = text.strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]

    chunks: list[str] = []
    start = 0
    step_back = max(0, min(chunk_overlap, chunk_size // 2))

    while start < len(clean):
        end = min(len(clean), start + chunk_size)
        if end < len(clean):
            # Prefer splitting on paragraph, sentence, or space boundaries.
            boundary = max(
                clean.rfind("\n\n", start, end),
                clean.rfind(". ", start, end),
                clean.rfind(" ", start, end),
            )
            if boundary > start + (chunk_size // 3):
                end = boundary + (1 if clean[boundary] == "." else 0)

        piece = clean[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= len(clean):
            break
        start = max(start + 1, end - step_back)

    return chunks


def chunk_document_text(
    text: str,
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[TextChunk]:
    """Split normalized document text into overlapping chunks with optional page metadata."""
    clean = text.strip()
    if not clean:
        return []

    sections: list[tuple[int | None, str]] = []
    matches = list(_PAGE_SPLIT_RE.finditer(clean))
    if matches:
        for idx, match in enumerate(matches):
            page_num = int(match.group(1))
            seg_start = match.end()
            seg_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(clean)
            sections.append((page_num, clean[seg_start:seg_end]))
    else:
        sections.append((None, clean))

    results: list[TextChunk] = []
    chunk_idx = 0
    for page_num, body in sections:
        for piece in _split_segment(body, chunk_size=chunk_size, chunk_overlap=chunk_overlap):
            results.append(
                TextChunk(
                    chunk_index=chunk_idx,
                    page_number=page_num,
                    content=piece,
                    token_count=len(piece.split()),
                )
            )
            chunk_idx += 1
    return results
