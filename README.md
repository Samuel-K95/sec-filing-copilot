# Live US Filing & Risk Intelligence Copilot

Production-oriented agentic RAG over live US SEC EDGAR filings and XBRL company facts. Answers are grounded in cited filing spans or explicitly abstain when evidence is insufficient.

## Current status

Day 1: repository, Docker Compose, async SEC EDGAR client, rate limiting, and disk cache.

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Docker Desktop

## Setup

```powershell
copy .env.example .env
```

Edit `.env` and set `SEC_USER_AGENT` to a real contact string. The SEC rejects anonymous or placeholder clients.

```powershell
cd backend
uv sync --group dev
uv run pytest
uv run python -m app ingest
```

API:

```powershell
uv run uvicorn app.main:app --reload --port 8080
```

- Liveness: `GET http://localhost:8080/healthz`
- Readiness: `GET http://localhost:8080/readyz`
- Ingest: `POST http://localhost:8080/v1/ingest`

## Docker

```powershell
copy .env.example .env
docker compose up --build
```

## SEC constraints

- Declared `User-Agent` with contact information
- Token-bucket limit of 8 requests/second
- Cached submissions, company facts, and filing documents on disk
