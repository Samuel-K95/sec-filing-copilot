# Codebase

Folder map for the repository. Generated caches, virtualenvs, and local secrets are omitted.

## Root

- [backend/](../backend/) — API, agent, ingest, evals, and tests
- [client/](../client/) — Next.js workspace
- [docs/](../docs/) — project documentation
- [.github/](../.github/) — CI workflow

## Backend

- [backend/app/](../backend/app/) — FastAPI application
- [backend/app/api/](../backend/app/api/) — HTTP routes
- [backend/app/agent/](../backend/app/agent/) — filing supervisor
- [backend/app/chat/](../backend/app/chat/) — threads, intent, and rewrite
- [backend/app/guardrails/](../backend/app/guardrails/) — input inspection
- [backend/app/search/](../backend/app/search/) — web context
- [backend/app/auth/](../backend/app/auth/) — sessions and OAuth
- [backend/app/llm/](../backend/app/llm/) — Gemini and OpenRouter
- [backend/app/edgar/](../backend/app/edgar/) — SEC ingest
- [backend/app/indexing/](../backend/app/indexing/) — section chunking
- [backend/app/retrieval/](../backend/app/retrieval/) — hybrid search
- [backend/app/db/](../backend/app/db/) — Postgres models and store
- [backend/app/cache/](../backend/app/cache/) — Redis and semantic cache
- [backend/app/telemetry/](../backend/app/telemetry/) — traces and usage
- [backend/app/evals/](../backend/app/evals/) — eval runner
- [backend/app/web/](../backend/app/web/) — FastAPI HTML workspace
- [backend/evals/](../backend/evals/) — golden, red-team, and agentic sets
- [backend/tests/](../backend/tests/) — backend tests

## Client

- [client/src/](../client/src/) — Next.js pages and components
- [client/src/app/](../client/src/app/) — routes
- [client/src/components/](../client/src/components/) — chat workspace UI

## Docs

- [docs/diagrams/](diagrams/) — rendered architecture charts
