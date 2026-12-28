import re
import unicodedata

from app.agent.schemas import Citation, Claim, QueryResponse
from app.agent.xbrl import CONCEPT_ALIASES, XbrlFact
from app.indexing.models import RetrievedChunk

WHITESPACE_RE = re.compile(r"\s+")
ELLIPSIS_RE = re.compile(r"\.\.\.|…")
NUMBER_RE = re.compile(
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(?P<scale>trillion|billion|million|bn|mm)?",
    re.I,
)
NUMERIC_EXCERPT_RE = re.compile(
    r"^[$€]?\s*\d[\d,]*(?:\.\d+)?\s*(?:trillion|billion|million|bn|mm|usd)?$",
    re.I,
)
SCALE = {
    "trillion": 1_000_000_000_000,
    "billion": 1_000_000_000,
    "bn": 1_000_000_000,
    "million": 1_000_000,
    "mm": 1_000_000,
}
CANONICAL_SECTIONS = {"item_1a", "item_1", "item_2", "item_7", "item_8"}
ITEM_SECTION_PATTERNS = (
    (re.compile(r"\bitem[\s_]*1a\b", re.I), "item_1a"),
    (re.compile(r"\bitem[\s_]*2\b", re.I), "item_2"),
    (re.compile(r"\bitem[\s_]*7\b", re.I), "item_7"),
    (re.compile(r"\bitem[\s_]*8\b", re.I), "item_8"),
    (re.compile(r"\bitem[\s_]*1\b", re.I), "item_1"),
)
QUOTE_MAP = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
        "\u2022": " ",
        "\u2023": " ",
        "\u25e6": " ",
        "\u2043": " ",
        "\u2219": " ",
    }
)


def normalize_text(value: str) -> str:
    folded = unicodedata.normalize("NFKC", value).translate(QUOTE_MAP)
    return WHITESPACE_RE.sub(" ", folded).strip().lower()


def excerpt_in_text(excerpt: str, haystack: str) -> bool:
    needle = normalize_text(excerpt)
    text = normalize_text(haystack)
    if not needle:
        return False
    if needle in text:
        return True
    parts = [normalize_text(part) for part in ELLIPSIS_RE.split(excerpt) if normalize_text(part)]
    if len(parts) < 2:
        return False
    position = 0
    for part in parts:
        found = text.find(part, position)
        if found < 0:
            return False
        position = found + len(part)
    return True


def looks_like_numeric_excerpt(excerpt: str) -> bool:
    return bool(NUMERIC_EXCERPT_RE.fullmatch(excerpt.strip()))


def canonical_section(section: str | None) -> str | None:
    if not section:
        return None
    raw = section.strip()
    if not raw or "xbrl" in raw.lower():
        return None
    value = raw.lower().replace("-", "_").replace(" ", "_")
    if value in CANONICAL_SECTIONS:
        return value
    for pattern, mapped in ITEM_SECTION_PATTERNS:
        if pattern.search(raw):
            return mapped
    if re.search(r"\brisk factors?\b", raw, re.I):
        return "item_1a"
    if re.search(r"\b(md\s*&\s*a|mda|management'?s discussion)\b", raw, re.I):
        return None
    return None


def parse_numbers(text: str) -> list[float]:
    values: list[float] = []
    for match in NUMBER_RE.finditer(text.replace("$", "").replace("€", "")):
        number = float(match.group("num").replace(",", ""))
        scale = (match.group("scale") or "").lower()
        if scale:
            number *= SCALE[scale]
        values.append(number)
    return values


def numbers_close(left: float, right: float) -> bool:
    if left == right or abs(left - right) < 1:
        return True
    denom = max(abs(left), abs(right), 1.0)
    return abs(left - right) / denom <= 0.005


def plain_number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return str(value)


def excerpt_matches_fact(excerpt: str, fact: XbrlFact) -> bool:
    excerpt_norm = normalize_text(excerpt)
    value_plain = plain_number(fact.value)
    fact_text = normalize_text(
        f"{fact.label} {fact.concept} {value_plain} {fact.value} {fact.unit} {fact.period_end}"
    )
    if excerpt_norm and (excerpt_norm in fact_text or value_plain in excerpt_norm):
        return True
    return any(numbers_close(number, fact.value) for number in parse_numbers(excerpt))


def concept_compatible(concept: str | None, fact: XbrlFact) -> bool:
    if not concept:
        return True
    needle = concept.strip()
    lowered = needle.lower().replace(" ", "_")
    if needle in {fact.concept, fact.label} or lowered in {
        fact.concept.lower(),
        fact.label.lower(),
    }:
        return True
    aliases = CONCEPT_ALIASES.get(lowered) or CONCEPT_ALIASES.get(needle.lower()) or []
    if fact.concept in aliases or fact.label in {lowered, needle.lower()}:
        return True
    for label, names in CONCEPT_ALIASES.items():
        canonical = label.replace(" ", "_")
        if needle in names or lowered == canonical or needle.lower() == label:
            if fact.concept in names or fact.label == canonical:
                return True
    return False


def grade_response(
    response: QueryResponse,
    chunks: list[RetrievedChunk],
    facts: list[XbrlFact],
    min_rrf_score: float,
    allowed_tickers: list[str] | None = None,
) -> QueryResponse:
    tickers = [item.upper() for item in (allowed_tickers or response.tickers or [response.ticker])]
    if response.status == "chat":
        return QueryResponse(
            status="chat",
            ticker=response.ticker,
            tickers=tickers,
            answer=response.answer,
            claims=[],
            citations=[],
        )
    if response.status == "abstain":
        return QueryResponse(
            status="abstain",
            ticker=response.ticker,
            tickers=tickers,
            answer=None,
            claims=[],
            abstain_reason=response.abstain_reason or "insufficient_evidence",
            citations=[],
        )
    if not response.claims:
        return _abstain(response.ticker, "citation_failed", tickers)
    if chunks and max(chunk.rrf_score for chunk in chunks) < min_rrf_score and not facts:
        return _abstain(response.ticker, "insufficient_evidence", tickers)

    verified_claims: list[Claim] = []
    citations: list[Citation] = []
    allowed = {item.upper() for item in tickers}
    for claim in response.claims:
        verified: list[Citation] = []
        for citation in claim.citations:
            checked = _verify_citation(citation, chunks, facts)
            if checked is None:
                continue
            if allowed and checked.ticker.upper() not in allowed:
                return _abstain(response.ticker, "citation_failed", tickers)
            verified.append(checked)
        if not verified:
            return _abstain(response.ticker, "citation_failed", tickers)
        verified_claims.append(Claim(text=claim.text, citations=verified))
        citations.extend(verified)
    return QueryResponse(
        status="answered",
        ticker=response.ticker,
        tickers=tickers,
        answer=response.answer,
        claims=verified_claims,
        citations=citations,
        partial=response.partial,
    )


def _verify_citation(
    citation: Citation,
    chunks: list[RetrievedChunk],
    facts: list[XbrlFact],
) -> Citation | None:
    excerpt = normalize_text(citation.excerpt)
    if not excerpt:
        return None
    prefer_xbrl = (
        citation.source == "xbrl"
        or bool(citation.concept)
        or looks_like_numeric_excerpt(citation.excerpt)
        or (citation.section or "").lower().find("xbrl") >= 0
    )
    if prefer_xbrl:
        checked = _verify_xbrl(citation, facts)
        if checked is not None:
            return checked
    checked = _verify_filing(citation, chunks)
    if checked is not None:
        return checked
    if not prefer_xbrl:
        return _verify_xbrl(citation, facts)
    return None


def _verify_xbrl(citation: Citation, facts: list[XbrlFact]) -> Citation | None:
    scoped = _facts_for_ticker(citation, facts)
    for fact in scoped:
        accession_mismatch = (
            citation.accession_no
            and fact.accession_no
            and citation.accession_no != fact.accession_no
        )
        if accession_mismatch:
            continue
        if not concept_compatible(citation.concept, fact):
            continue
        if excerpt_matches_fact(citation.excerpt, fact):
            return _fill_xbrl(citation, fact)
    if citation.accession_no:
        for fact in scoped:
            if not concept_compatible(citation.concept, fact):
                continue
            if excerpt_matches_fact(citation.excerpt, fact):
                return _fill_xbrl(citation, fact)
    return None


def _fill_xbrl(citation: Citation, fact: XbrlFact) -> Citation:
    return citation.model_copy(
        update={
            "ticker": fact.ticker or citation.ticker,
            "cik": fact.cik or citation.cik,
            "concept": fact.concept,
            "unit": fact.unit,
            "period_end": fact.period_end,
            "value": fact.value,
            "accession_no": fact.accession_no,
            "form_type": fact.form_type or citation.form_type,
            "section": None,
            "source": "xbrl",
        }
    )


def _facts_for_ticker(citation: Citation, facts: list[XbrlFact]) -> list[XbrlFact]:
    ticker = (citation.ticker or "").upper()
    if not ticker:
        return facts
    return [fact for fact in facts if not fact.ticker or fact.ticker.upper() == ticker]


def _verify_filing(citation: Citation, chunks: list[RetrievedChunk]) -> Citation | None:
    section = canonical_section(citation.section)
    matched = _match_chunk(citation, chunks, citation.accession_no, section)
    if matched is None and (citation.accession_no or section):
        matched = _match_chunk(citation, chunks, None, None)
    if matched is None:
        return None
    start = matched.text.lower().find(citation.excerpt.lower())
    if start < 0:
        first = ELLIPSIS_RE.split(citation.excerpt)[0].strip()
        start = matched.text.lower().find(first.lower()) if first else -1
    char_start = matched.char_start + max(start, 0)
    char_end = char_start + len(citation.excerpt)
    return citation.model_copy(
        update={
            "ticker": matched.ticker,
            "cik": matched.cik,
            "form_type": matched.form_type,
            "filing_date": matched.filing_date,
            "accession_no": matched.accession_no,
            "section": matched.section,
            "char_start": char_start if start >= 0 else matched.char_start,
            "char_end": char_end if start >= 0 else matched.char_end,
            "source": "filing",
        }
    )


def _match_chunk(
    citation: Citation,
    chunks: list[RetrievedChunk],
    accession_no: str | None,
    section: str | None,
) -> RetrievedChunk | None:
    ticker = (citation.ticker or "").upper()
    for chunk in chunks:
        if ticker and chunk.ticker.upper() != ticker:
            continue
        if accession_no and accession_no != chunk.accession_no:
            continue
        if section and section != chunk.section:
            continue
        if excerpt_in_text(citation.excerpt, chunk.text):
            return chunk
    return None


def _abstain(ticker: str, reason: str, tickers: list[str] | None = None) -> QueryResponse:
    return QueryResponse(
        status="abstain",
        ticker=ticker,
        tickers=tickers or [ticker],
        abstain_reason=reason,  # type: ignore[arg-type]
    )
