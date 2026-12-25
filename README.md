# SEC Filing Copilot

Live US filing and risk intelligence copilot. Ask analytical questions about a public company ticker and get answers grounded in official SEC 10-K / 10-Q disclosures and XBRL company facts.

The system is an agentic RAG service: a LangGraph router chooses filing retrieval, numeric XBRL lookup, or both, then a citation grader either returns source-backed claims or an explicit abstention. Unsupported questions do not get a guessed answer.

This is not investment advice and does not provide trading recommendations.

## What it does

A reviewer can enter a ticker such as `AAPL`, `NVDA`, `MSFT`, or `JPM` and ask questions like:

- How did Item 1A risk factors change between the latest 10-K and the prior year?
- What does Item 7 MD&A say about liquidity, supply chain, or regulation?
- Which reported XBRL figures support a numeric claim?

Every factual claim is tied to a filing accession, form type, filing date, and source excerpt. If the retrieved evidence is below threshold, the API returns `ABSTAIN`.

## Data sources

All primary data comes from official US SEC EDGAR endpoints. No paid market-data vendor is required.

| Source | Endpoint | Used for |
|---|---|---|
| Ticker to CIK map | `https://www.sec.gov/files/company_tickers.json` | Resolve a ticker to a 10-digit CIK |
| Company submissions | `https://data.sec.gov/submissions/CIK##########.json` | Recent 10-K / 10-Q metadata, accession numbers, filing dates |
| XBRL company facts | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | Reported numeric facts such as revenue, cash, and debt |
| Filing documents | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}` | Full 10-K / 10-Q text for section chunking and citations |

Indexed filing sections:

- Item 1A — Risk Factors
- Item 7 — Management's Discussion and Analysis
- Financial statement notes when present in the filing

Each chunk keeps `ticker`, `cik`, `form_type`, `filing_date`, `accession_no`, and `section`.

SEC fair-access rules apply: declared `User-Agent` with a contact email, and no more than 8 requests per second.

## Architecture

```text
Ticker + question
        |
        v
 FastAPI  --->  LangGraph agent
                    |
        +-----------+-----------+
        |                       |
        v                       v
 Filing retrieval tool    XBRL numeric fact tool
 hybrid pgvector + BM25   company facts lookup
        |                       |
        +-----------+-----------+
                    |
                    v
     Citation verification and abstention grader
                    |
                    v
     Grounded answer with citations, or ABSTAIN
```

Request path:

1. Ingest live EDGAR submissions, filing documents, and XBRL facts, with disk cache and rate limiting.
2. Parse filings into section-aware chunks and index them for hybrid retrieval.
3. Route the question through LangGraph tools.
4. Grade citations against retrieved spans.
5. Return a cited answer or an explicit abstention.

## Stack

| Layer | Choice |
|---|---|
| API | Python 3.12, FastAPI |
| Agent | LangGraph tool-routing state machine |
| Contracts | Pydantic v2 JSON schema with citation fields and `ABSTAIN` |
| Retrieval | PostgreSQL + pgvector, BM25, Reciprocal Rank Fusion |
| Cache | Disk cache for EDGAR payloads |
| Models | OpenAI-compatible hosted API |
| Runtime | Docker Compose: API + pgvector |

## Current implementation

Available now:

- Async SEC EDGAR client with retries, declared User-Agent, and 8 req/s token bucket
- Disk cache with TTL and checksums for ticker map, submissions, company facts, and filings
- Ingest of recent 10-K and 10-Q documents for seed tickers
- Section-aware parsing and overlapping chunks for Item 1A, MD&A, and financial notes
- Hybrid retrieval over pgvector + BM25 with Reciprocal Rank Fusion and ticker filters
- LangGraph agent with filing retrieval, XBRL fact lookup, citation grading, and abstention
- FastAPI health, ingest, index, retrieve, query, and company lookup endpoints
- Docker Compose with Postgres/pgvector
- Unit tests and GitHub Actions lint/test workflow

Still landing:

- Langfuse telemetry, semantic cache, and SSE answers
- Ragas / DeepEval / Promptfoo CI gates
- Web UI with clickable citations and an evals/telemetry view

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Docker Desktop

## Setup

```powershell
copy .env.example .env
```

Edit `.env` and set `SEC_USER_AGENT` to a real contact string. The SEC rejects anonymous or placeholder clients. Set `OPENAI_API_KEY` before indexing or querying.

```powershell
cd backend
uv sync --group dev
uv run pytest
uv run python -m app ingest
uv run python -m app index
uv run python -m app query --ticker AAPL --question "What supply chain risks does Apple disclose?"
```

Default seed tickers: `AAPL`, `NVDA`, `MSFT`, `JPM`.

API:

```powershell
uv run python -m app serve --host 127.0.0.1 --port 8080
```

- Liveness: `GET http://localhost:8080/healthz`
- Readiness: `GET http://localhost:8080/readyz`
- Ingest: `POST http://localhost:8080/v1/ingest`
- Index: `POST http://localhost:8080/v1/index`
- Retrieve: `POST http://localhost:8080/v1/retrieve`
- Query: `POST http://localhost:8080/v1/query`
- Company filings: `GET http://localhost:8080/v1/companies/{ticker}`

## Docker

```powershell
copy .env.example .env
docker compose up --build
```

The API is published on [http://localhost:8080](http://localhost:8080). Postgres with pgvector is published on port `5433`.

## Out of scope

- Real-time trading or price-target advice
- Multi-tenant billing and authentication
- Upload of arbitrary private PDFs
- Fine-tuning a custom LLM from scratch
