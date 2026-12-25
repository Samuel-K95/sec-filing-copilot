import re

from app.indexing.models import ParsedSection, TextChunk

TOKEN_RE = re.compile(r"\S+")


def chunk_sections(
    sections: list[ParsedSection],
    *,
    ticker: str,
    cik: str,
    form_type: str,
    filing_date,
    accession_no: str,
    chunk_size: int = 800,
    overlap: int = 120,
) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for section in sections:
        chunks.extend(
            _chunk_section(
                section,
                ticker=ticker,
                cik=cik,
                form_type=form_type,
                filing_date=filing_date,
                accession_no=accession_no,
                chunk_size=chunk_size,
                overlap=overlap,
                start_index=len(chunks),
            )
        )
    return chunks


def _chunk_section(
    section: ParsedSection,
    *,
    ticker: str,
    cik: str,
    form_type: str,
    filing_date,
    accession_no: str,
    chunk_size: int,
    overlap: int,
    start_index: int,
) -> list[TextChunk]:
    tokens = list(TOKEN_RE.finditer(section.text))
    if not tokens:
        return []
    step = max(chunk_size - overlap, 1)
    chunks: list[TextChunk] = []
    cursor = 0
    chunk_index = 0
    while cursor < len(tokens):
        window = tokens[cursor : cursor + chunk_size]
        char_start = window[0].start()
        char_end = window[-1].end()
        text = section.text[char_start:char_end]
        chunks.append(
            TextChunk(
                ticker=ticker,
                cik=cik,
                form_type=form_type,
                filing_date=filing_date,
                accession_no=accession_no,
                section=section.section,
                chunk_index=chunk_index,
                text=text,
                char_start=char_start,
                char_end=char_end,
                token_count=len(window),
            )
        )
        if cursor + chunk_size >= len(tokens):
            break
        cursor += step
        chunk_index += 1
    return chunks
