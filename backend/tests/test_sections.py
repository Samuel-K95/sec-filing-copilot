from app.indexing.chunking import chunk_sections
from app.indexing.html import normalize_filing_html
from app.indexing.sections import parse_sections

TEN_K_HTML = """
<html><body>
<p>Table of Contents</p>
<p>Item 1A. Risk Factors</p>
<p>Item 7. Management's Discussion and Analysis</p>
<p>Item 1. Business</p>
<p>{business}</p>
<p>Item 1A. Risk Factors</p>
<p>{risk}</p>
<p>Item 1B. Unresolved Staff Comments</p>
<p>None.</p>
<p>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations</p>
<p>{mda}</p>
<p>Item 7A. Quantitative and Qualitative Disclosures About Market Risk</p>
<p>Market risk text.</p>
<p>Item 8. Financial Statements and Supplementary Data</p>
<p>{notes}</p>
<p>Item 9. Changes in and Disagreements With Accountants</p>
<p>None.</p>
</body></html>
""".format(
    business="Business description. " * 40,
    risk="Supply chain disruption and component shortages could harm operations. " * 40,
    mda="Liquidity remained strong and revenue grew due to services. " * 40,
    notes="The accompanying notes are an integral part of these financial statements. " * 40,
)

TEN_Q_HTML = """
<html><body>
<p>Part I Item 1. Financial Statements</p>
<p>{financials}</p>
<p>Item 2. Management's Discussion and Analysis of Financial Condition and Results of Operations</p>
<p>{mda}</p>
<p>Item 3. Quantitative and Qualitative Disclosures About Market Risk</p>
<p>Market risk.</p>
<p>Part II Item 1. Legal Proceedings</p>
<p>The company is subject to legal proceedings. {legal}</p>
<p>Item 1A. Risk Factors</p>
<p>{risk}</p>
<p>Item 2. Unregistered Sales of Equity Securities</p>
<p>None.</p>
</body></html>
""".format(
    financials="Condensed consolidated financial statements. " * 40,
    mda="Quarterly MD&A discusses demand and gross margin. " * 40,
    legal="routine matters. " * 30,
    risk="Risk factor update: export controls may limit sales. " * 40,
)


def test_normalize_strips_html() -> None:
    text = normalize_filing_html(b"<html><script>x</script><p>Hello&nbsp;world</p></html>")
    assert "Hello world" in text
    assert "script" not in text


def test_10k_parser_skips_toc_and_extracts_target_sections() -> None:
    text = normalize_filing_html(TEN_K_HTML.encode())
    sections, warnings = parse_sections(text, "10-K")
    names = {section.section for section in sections}
    assert names == {"item_1a", "item_7", "item_8"}
    risk = next(section for section in sections if section.section == "item_1a")
    assert "Supply chain disruption" in risk.text
    assert "Table of Contents" not in risk.text
    assert warnings == []


def test_10q_maps_mda_to_item_2() -> None:
    text = normalize_filing_html(TEN_Q_HTML.encode())
    sections, _ = parse_sections(text, "10-Q")
    names = {section.section for section in sections}
    assert "item_2" in names
    assert "item_1a" in names
    mda = next(section for section in sections if section.section == "item_2")
    assert "Quarterly MD&A" in mda.text


PAGE_HEADER_10K = """
<html><body>
<p>Table of Contents</p>
<p>Item 1A.</p>
<p>Risk Factors</p>
<p>14</p>
<p>Item 7.</p>
<p>Management's Discussion and Analysis</p>
<p>34</p>
<p>Item 8.</p>
<p>Financial Statements and Supplementary Data</p>
<p>50</p>
<p>PART I</p>
<p>Item 1</p>
<p>BUSINESS</p>
<p>{business}</p>
<p>PART I</p>
<p>Item 1A</p>
<p>ITEM 1A. RIS</p>
<p>K FACTORS</p>
<p>{risk}</p>
<p>PART I</p>
<p>Item 1A</p>
<p>{risk_more}</p>
<p>PART I</p>
<p>Item 1B</p>
<p>UNRESOLVED STAFF COMMENTS</p>
<p>None.</p>
<p>PART II</p>
<p>Item 7</p>
<p>ITEM 7. MANAGEMENT'S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION AND RESULTS OF OPERATIONS</p>
<p>{mda}</p>
<p>PART II</p>
<p>Item 7</p>
<p>{mda_more}</p>
<p>Item 7A. Quantitative and Qualitative Disclosures About Market Risk</p>
<p>Market risk text.</p>
<p>PART II</p>
<p>Item 8</p>
<p>ITEM 8. FINANCIAL STATEMENTS AND SUPPLEMENTARY DATA</p>
<p>{notes}</p>
<p>Item 9. Changes in and Disagreements With Accountants</p>
<p>None.</p>
</body></html>
""".format(
    business="Business description. " * 40,
    risk="Supply chain disruption and component shortages could harm operations. " * 30,
    risk_more="Cyber incidents and export controls remain material risk factors. " * 30,
    mda="Liquidity remained strong and revenue grew due to services. " * 30,
    mda_more="Operating cash flow funded capital expenditures and buybacks. " * 30,
    notes="The accompanying notes are an integral part of these financial statements. " * 40,
)

INCORPORATED_10K = """
<html><body>
<p>Item 1A. Risk Factors</p>
<p>{risk}</p>
<p>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations</p>
<p>Management's discussion and analysis appears on pages 46-160.</p>
<p>Item 7A. Quantitative and Qualitative Disclosures About Market Risk</p>
<p>See MD&A.</p>
<p>Item 8. Financial Statements and Supplementary Data</p>
<p>The information required by this Item is set forth in our Consolidated Financial Statements.</p>
<p>Item 9. Changes in and Disagreements With Accountants</p>
<p>None.</p>
<p>The following is Management's discussion and analysis of financial condition.</p>
<p>{mda}</p>
<p>Consolidated Balance Sheets</p>
<p>December 31, 2025</p>
<p>{notes}</p>
<p>Notes to Consolidated Financial Statements</p>
<p>Note 1 Basis of presentation. {notes}</p>
</body></html>
""".format(
    risk="Credit, market, and operational risks could adversely affect results. " * 40,
    mda="Net interest income increased and credit costs remained manageable. " * 50,
    notes="The accompanying notes are an integral part of these financial statements. " * 40,
)


def test_page_headers_do_not_split_sections() -> None:
    text = normalize_filing_html(PAGE_HEADER_10K.encode())
    sections, warnings = parse_sections(text, "10-K")
    names = {section.section for section in sections}
    assert names == {"item_1a", "item_7", "item_8"}
    risk = next(section for section in sections if section.section == "item_1a")
    mda = next(section for section in sections if section.section == "item_7")
    assert "Supply chain disruption" in risk.text
    assert "Cyber incidents" in risk.text
    assert "Liquidity remained strong" in mda.text
    assert "Operating cash flow" in mda.text
    assert warnings == []


def test_incorporated_mda_and_notes_use_body_headings() -> None:
    text = normalize_filing_html(INCORPORATED_10K.encode())
    sections, warnings = parse_sections(text, "10-K")
    mda = next(section for section in sections if section.section == "item_7")
    notes = next(section for section in sections if section.section == "item_8")
    assert "Net interest income increased" in mda.text
    assert "Note 1 Basis of presentation" in notes.text
    assert "appears on pages" not in mda.text
    assert warnings == []


def test_10q_part_ii_item_2_does_not_replace_mda() -> None:
    html = """
    <html><body>
    <p>Item 1. Financial Statements</p>
    <p>{financials}</p>
    <p>Item 2. Management's Discussion and Analysis of Financial Condition</p>
    <p>{mda}</p>
    <p>Item 3. Quantitative and Qualitative Disclosures About Market Risk</p>
    <p>Market risk.</p>
    <p>Part II Item 1. Legal Proceedings</p>
    <p>The company is subject to legal proceedings. {legal}</p>
    <p>Item 1A. Risk Factors</p>
    <p>{risk}</p>
    <p>Item 2. Unregistered Sales of Equity Securities</p>
    <p>None. {sales}</p>
    </body></html>
    """.format(
        financials="Condensed consolidated financial statements. " * 40,
        mda="Quarterly MD&A discusses demand and gross margin. " * 40,
        legal="routine matters. " * 30,
        risk="Risk factor update: export controls may limit sales. " * 40,
        sales="Issuer purchases of equity securities. " * 80,
    )
    text = normalize_filing_html(html.encode())
    sections, _ = parse_sections(text, "10-Q")
    mda = next(section for section in sections if section.section == "item_2")
    financials = next(section for section in sections if section.section == "item_1")
    assert "Quarterly MD&A" in mda.text
    assert "Unregistered Sales" not in mda.text
    assert "Condensed consolidated financial statements" in financials.text
    assert "Legal Proceedings" not in financials.text


def test_chunks_stay_inside_section_and_offsets_round_trip() -> None:
    text = normalize_filing_html(TEN_K_HTML.encode())
    sections, _ = parse_sections(text, "10-K")
    chunks = chunk_sections(
        sections,
        ticker="AAPL",
        cik="0000320193",
        form_type="10-K",
        filing_date="2024-11-01",
        accession_no="0000320193-24-000123",
        chunk_size=40,
        overlap=8,
    )
    assert chunks
    by_section = {section.section: section.text for section in sections}
    for chunk in chunks:
        assert chunk.section in by_section
        sliced = by_section[chunk.section][chunk.char_start : chunk.char_end]
        assert sliced == chunk.text
        assert chunk.token_count <= 40
