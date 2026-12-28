# Overview

SEC Filing & Risk Intelligence Copilot answers questions about official US 10-K and 10-Q filings. It retrieves indexed SEC text and XBRL facts, then either returns cited claims or abstains.

This is a research agent. A greeting, a jailbreak, and an Item 1A question do not share one model call. Filing claims must match retrieved excerpts or reported figures. Web results can add context and source links. They cannot ground a filing claim.

This is not investment advice and does not provide trading recommendations.

## Who it is for

A signed-in analyst picks a session ticker, or `ALL`, and asks questions such as:

- What supply chain risks does Apple disclose in Item 1A?
- What does NVIDIA's latest 10-Q MD&A say about supply constraints?
- What was Microsoft revenue in the latest annual period?
- Compare Item 1A supplier risks across the indexed companies.

Indexed companies are `AAPL`, `NVDA`, `MSFT`, and `JPM`. The workspace keeps one ticker per chat. Follow-ups stay on that ticker. `ALL` researches each company separately and cites each company on its own.

## What a filing answer contains

Every filing claim is tied to a company, accession, form type, filing date, section or XBRL concept, and source excerpt. If evidence is missing or a citation fails the grader, the API returns `abstain`.

## Data sources

Primary evidence comes from official US SEC EDGAR endpoints.

| Source | Endpoint | Used for |
|---|---|---|
| Ticker to CIK map | [company_tickers.json](https://www.sec.gov/files/company_tickers.json) | Resolve a ticker to a 10-digit CIK |
| Company submissions | [data.sec.gov/submissions](https://data.sec.gov/submissions/) | Recent 10-K / 10-Q metadata |
| XBRL company facts | [companyfacts](https://data.sec.gov/api/xbrl/companyfacts/) | Reported numeric facts |
| Filing documents | [EDGAR archives](https://www.sec.gov/Archives/edgar/data/) | Full filing text for chunking and citations |
| EDGAR search | [edgar/search](https://www.sec.gov/edgar/search/) | Browse filings on the SEC site |
| Web search | Tavily when `TAVILY_API_KEY` is set, otherwise DuckDuckGo snippets | Extra context and source links only |

Indexed sections:

- Item 1A — Risk Factors
- Item 1 — Business
- Item 2 — 10-Q MD&A
- Item 7 — 10-K MD&A
- Item 8 — Financial statements and notes when present

Each chunk keeps `ticker`, `cik`, `form_type`, `filing_date`, `accession_no`, and `section`.

Queries read the local index. They do not fetch EDGAR on every question. Use sync to refresh filings or add another SEC ticker. See [operations](operations.md).

SEC fair-access rules apply: declared `User-Agent` with a contact email, and no more than 8 requests per second.

## Out of scope

- Real-time trading or price-target advice
- Billing
- Upload of arbitrary private PDFs
- Fine-tuning a custom LLM from scratch
- Using web pages as filing citations
- General chatbot features such as image generation or voice
