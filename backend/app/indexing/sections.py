import re

from app.indexing.models import ParsedSection

ITEM_HEADER_RE = re.compile(
    r"(?im)^(?:part\s+[ivx]+\s+)?item\s+(\d+[a-z]?)\b\s*[\.\:\-\—–]?\s*(.*)$"
)
CROSS_REF_RE = re.compile(r"(?i)\bitem\s+\d+[a-z]?\s+of\b")
PAGE_LINE_RE = re.compile(r"^\d{1,3}(?:\s*[-–—]\s*\d{1,3})?$")
INCORPORATED_RE = re.compile(
    r"incorporated by reference|appears on pages|set forth in|"
    r"included in this annual report|refer to part i,\s*item 1a",
    re.I,
)
MIN_SECTION_CHARS = 200
FALLBACK_MIN_CHARS = 1500

TEN_K_SECTIONS = {
    "1a": "item_1a",
    "7": "item_7",
    "8": "item_8",
}
TEN_Q_SECTIONS = {
    "1a": "item_1a",
    "2": "item_2",
    "1": "item_1",
}

MDA_HEADING_RE = re.compile(
    r"(?im)^(?:the following is )?management['’]s discussion and analysis\b.*$"
)
MDA_BODY_RE = re.compile(
    r"(?im)^the following is management['’]s discussion and analysis\b.*$"
)
FINANCIALS_HEADING_RE = re.compile(
    r"(?im)^(?:notes to (?:the )?consolidated financial statements\b(?!\s*:)|"
    r"consolidated balance sheets\b(?!\s+and cash flows)(?![^\n]*analysis)|"
    r"consolidated statements of (?:income|operations|financial condition)\b)"
)
RISK_HEADING_RE = re.compile(r"(?im)^(?:item\s+1a[\.\:]?\s*)?risk factors\.?\s*$")
FINANCIALS_END_RE = re.compile(
    r"(?im)^(?:item\s+9[\.\:]?\s*changes in and disagreements|"
    r"signatures)\b.*$"
)
MDA_END_RE = re.compile(
    r"(?im)^(?:report of independent registered public accounting firm\b|"
    r"consolidated balance sheets\b(?!\s+and cash flows)(?![^\n]*analysis)|"
    r"consolidated statements of (?:income|operations|financial condition)\b|"
    r"notes to (?:the )?consolidated financial statements\b(?!\s*:)|"
    r"item\s+8[\.\:]?\s*financial statements\b)"
)
TITLE_TOKENS = (
    "riskfactors",
    "managementsdiscussionandanalysis",
    "financialstatements",
    "unresolvedstaffcomments",
    "quantitativeandqualitative",
    "legalproceedings",
    "minesafety",
    "controlsandprocedures",
    "unregisteredsales",
    "otherinformation",
    "cybersecurity",
)


def parse_sections(text: str, form_type: str) -> tuple[list[ParsedSection], list[str]]:
    is_quarterly = form_type.upper().startswith("10-Q")
    mapping = TEN_Q_SECTIONS if is_quarterly else TEN_K_SECTIONS
    warnings: list[str] = []
    header_sections = _sections_from_headers(text, mapping, is_quarterly)
    sections: list[ParsedSection] = []

    for _item_key, section_name in mapping.items():
        chosen = header_sections.get(section_name)
        fallback = None
        if chosen is None or _needs_fallback(chosen, section_name, is_quarterly):
            fallback = _fallback_section(text, section_name, is_quarterly)
            if fallback is not None and (
                chosen is None
                or len(fallback.text) > max(len(chosen.text) * 2, FALLBACK_MIN_CHARS)
            ):
                chosen = fallback
        elif (
            section_name in {"item_1", "item_2", "item_7", "item_8"}
            and chosen is not None
            and len(chosen.text) < 20_000
        ):
            fallback = _fallback_section(text, section_name, is_quarterly)
            if fallback is not None and len(fallback.text) > len(chosen.text) * 3:
                chosen = fallback
        if chosen is None or len(chosen.text) < MIN_SECTION_CHARS:
            warnings.append(f"missing or short section {section_name}")
            continue
        if not _section_matches_intent(chosen.text, section_name, is_quarterly):
            fallback = _fallback_section(text, section_name, is_quarterly)
            if fallback is not None and len(fallback.text) >= MIN_SECTION_CHARS:
                chosen = fallback
            else:
                warnings.append(f"missing or short section {section_name}")
                continue
        sections.append(chosen)

    if not sections:
        warnings.append("target sections missing; indexing unparsed filing")
        return [ParsedSection(section="unparsed", text=text, start=0, end=len(text))], warnings
    return sections, warnings


def _sections_from_headers(
    text: str, mapping: dict[str, str], is_quarterly: bool
) -> dict[str, ParsedSection]:
    matches = list(ITEM_HEADER_RE.finditer(text))
    headers: list[re.Match[str]] = []
    for index, match in enumerate(matches):
        next_start = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        if not _is_section_header(text, match, next_start):
            continue
        if headers and headers[-1].group(1).lower() == match.group(1).lower():
            continue
        headers.append(match)

    spans: dict[str, list[tuple[int, int, str]]] = {}
    for index, match in enumerate(headers):
        item_key = match.group(1).lower()
        start = match.start()
        end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
        body = text[start:end].strip()
        spans.setdefault(item_key, []).append((start, end, body))

    sections: dict[str, ParsedSection] = {}
    for item_key, section_name in mapping.items():
        candidates = spans.get(item_key) or []
        if not candidates:
            continue
        ranked = sorted(
            candidates,
            key=lambda item: (
                _section_matches_intent(item[2], section_name, is_quarterly),
                len(item[2]),
            ),
            reverse=True,
        )
        start, end, body = ranked[0]
        sections[section_name] = ParsedSection(
            section=section_name, text=body, start=start, end=end
        )
    return sections


def _is_section_header(text: str, match: re.Match[str], next_start: int) -> bool:
    line = _line_at(text, match.start())
    if CROSS_REF_RE.search(line):
        return False
    window = text[match.start() : min(len(text), match.start() + 500)]
    rest = (match.group(2) or "").strip()
    titled_same_line = len(re.sub(r"[^A-Za-z]", "", rest)) >= 8
    titled_following = _following_heading(text, match)
    if not (titled_same_line or titled_following):
        return False
    if _looks_like_toc(window) and next_start - match.start() < 4000:
        return False
    return True


def _following_heading(text: str, match: re.Match[str]) -> bool:
    after = text[match.end() : min(len(text), match.end() + 220)]
    heading_lines: list[str] = [(match.group(2) or "").strip()]
    for raw in after.splitlines():
        line = raw.strip()
        if not line:
            continue
        if PAGE_LINE_RE.match(line) or _is_prose_line(line):
            break
        heading_lines.append(line)
        if len(heading_lines) >= 5:
            break
    compact = re.sub(r"[^a-z]", "", " ".join(heading_lines).lower())
    return any(token in compact for token in TITLE_TOKENS)


def _is_prose_line(line: str) -> bool:
    if len(line) >= 70 or line[:1].islower():
        return True
    return ". " in line and len(line) > 40


def _looks_like_toc(window: str) -> bool:
    lines = [line.strip() for line in window.splitlines() if line.strip()]
    return any(PAGE_LINE_RE.match(line) for line in lines[:8])


def _line_at(text: str, start: int) -> str:
    end = text.find("\n", start)
    return text[start:] if end == -1 else text[start:end]


def _needs_fallback(section: ParsedSection, section_name: str, is_quarterly: bool) -> bool:
    if (
        section_name != "item_1a"
        and len(section.text) < FALLBACK_MIN_CHARS
        and INCORPORATED_RE.search(section.text[:1200])
    ):
        return True
    if len(section.text) < FALLBACK_MIN_CHARS and section_name in {
        "item_7",
        "item_8",
        "item_2",
        "item_1",
    }:
        return True
    return not _section_matches_intent(section.text, section_name, is_quarterly)


def _section_matches_intent(text: str, section_name: str, is_quarterly: bool) -> bool:
    head = text[:1800].lower()
    compact = re.sub(r"[^a-z]", "", head)
    if section_name == "item_1a":
        return "riskfactor" in compact or "risk" in head
    if section_name == "item_7" or (section_name == "item_2" and is_quarterly):
        return "discussionandanalysis" in compact or "md&a" in head or "mda" in compact
    if section_name == "item_8" or (section_name == "item_1" and is_quarterly):
        return any(
            token in compact
            for token in (
                "financialstatement",
                "consolidatedbalance",
                "consolidatedstatement",
                "notestoconsolidated",
                "notestotheconsolidated",
            )
        )
    return True


def _fallback_section(text: str, section_name: str, is_quarterly: bool) -> ParsedSection | None:
    if section_name == "item_1a":
        start = _first_body_heading(text, RISK_HEADING_RE, min_tail=200)
        end = _next_heading(text, start, ITEM_HEADER_RE) if start is not None else None
    elif section_name in {"item_7", "item_2"}:
        start = _first_body_heading(text, MDA_BODY_RE, min_tail=FALLBACK_MIN_CHARS)
        if start is None:
            start = _first_body_heading(text, MDA_HEADING_RE, min_tail=FALLBACK_MIN_CHARS)
        end = _next_heading(text, start, MDA_END_RE) if start is not None else None
    elif section_name in {"item_8", "item_1"}:
        start = _first_body_heading(text, FINANCIALS_HEADING_RE, min_tail=FALLBACK_MIN_CHARS)
        end = _financials_end(text, start) if start is not None else None
    else:
        return None
    if start is None:
        return None
    stop = end if end is not None and end > start else len(text)
    body = text[start:stop].strip()
    if len(body) < MIN_SECTION_CHARS:
        return None
    return ParsedSection(section=section_name, text=body, start=start, end=stop)


def _first_body_heading(text: str, pattern: re.Pattern[str], min_tail: int) -> int | None:
    candidates: list[int] = []
    for match in pattern.finditer(text):
        window = text[match.start() : min(len(text), match.start() + 280)]
        if _looks_like_toc(window) or INCORPORATED_RE.search(window):
            continue
        candidates.append(match.start())
    for start in candidates:
        if len(text) - start >= min_tail:
            return start
    return candidates[0] if candidates else None


def _next_heading(text: str, start: int | None, pattern: re.Pattern[str]) -> int | None:
    if start is None:
        return None
    match = pattern.search(text, start + 1)
    return match.start() if match else None


def _financials_end(text: str, start: int | None) -> int | None:
    if start is None:
        return None
    return _next_heading(text, start, FINANCIALS_END_RE)
