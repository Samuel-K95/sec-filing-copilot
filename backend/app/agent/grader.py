import re

from app.agent.schemas import Citation, Claim, QueryResponse
from app.agent.xbrl import XbrlFact
from app.indexing.models import RetrievedChunk

WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    return WHITESPACE_RE.sub(" ", value).strip().lower()


def grade_response(
    response: QueryResponse,
    chunks: list[RetrievedChunk],
    facts: list[XbrlFact],
    min_rrf_score: float,
) -> QueryResponse:
    if response.status == "abstain":
        return QueryResponse(
            status="abstain",
            ticker=response.ticker,
            answer=None,
            claims=[],
            abstain_reason=response.abstain_reason or "insufficient_evidence",
            citations=[],
        )
    if not response.claims:
        return _abstain(response.ticker, "citation_failed")
    if chunks and max(chunk.rrf_score for chunk in chunks) < min_rrf_score and not facts:
        return _abstain(response.ticker, "insufficient_evidence")

    verified_claims: list[Claim] = []
    citations: list[Citation] = []
    for claim in response.claims:
        verified: list[Citation] = []
        for citation in claim.citations:
            checked = _verify_citation(citation, chunks, facts)
            if checked is None:
                return _abstain(response.ticker, "citation_failed")
            verified.append(checked)
            citations.append(checked)
        verified_claims.append(Claim(text=claim.text, citations=verified))
    return QueryResponse(
        status="answered",
        ticker=response.ticker,
        answer=response.answer,
        claims=verified_claims,
        citations=citations,
    )


def _verify_citation(
    citation: Citation,
    chunks: list[RetrievedChunk],
    facts: list[XbrlFact],
) -> Citation | None:
    excerpt = normalize_text(citation.excerpt)
    if not excerpt:
        return None
    if citation.source == "xbrl":
        for fact in facts:
            value_text = normalize_text(str(fact.value))
            concept_mismatch = (
                citation.concept
                and citation.concept != fact.concept
                and citation.concept != fact.label
            )
            if concept_mismatch:
                continue
            fact_text = normalize_text(f"{fact.label} {fact.value} {fact.unit} {fact.period_end}")
            if excerpt in fact_text or value_text in excerpt or excerpt in value_text:
                return citation.model_copy(
                    update={
                        "concept": fact.concept,
                        "unit": fact.unit,
                        "period_end": fact.period_end,
                        "value": fact.value,
                        "accession_no": fact.accession_no,
                        "form_type": fact.form_type or citation.form_type,
                    }
                )
        return None

    for chunk in chunks:
        if citation.accession_no and citation.accession_no != chunk.accession_no:
            continue
        if citation.section and citation.section != chunk.section:
            continue
        haystack = normalize_text(chunk.text)
        if excerpt in haystack:
            start = chunk.text.lower().find(citation.excerpt.lower())
            char_start = chunk.char_start + max(start, 0)
            char_end = char_start + len(citation.excerpt)
            return citation.model_copy(
                update={
                    "ticker": chunk.ticker,
                    "cik": chunk.cik,
                    "form_type": chunk.form_type,
                    "filing_date": chunk.filing_date,
                    "accession_no": chunk.accession_no,
                    "section": chunk.section,
                    "char_start": char_start if start >= 0 else chunk.char_start,
                    "char_end": char_end if start >= 0 else chunk.char_end,
                    "source": "filing",
                }
            )
    return None


def _abstain(ticker: str, reason: str) -> QueryResponse:
    return QueryResponse(status="abstain", ticker=ticker, abstain_reason=reason)  # type: ignore[arg-type]
