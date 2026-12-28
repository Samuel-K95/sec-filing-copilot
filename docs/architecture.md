# Architecture

The product path is the signed-in chat workspace. Direct query endpoints exist for evals, the CLI, and API review.

## Runtime

| Layer | Choice |
|---|---|
| API | Python 3.12, FastAPI, SSE |
| Agent | LangGraph supervisor |
| Contracts | Pydantic v2 |
| Retrieval | PostgreSQL + pgvector, BM25, Reciprocal Rank Fusion |
| Cache | Disk cache for EDGAR payloads; Redis for queries, threads, and semantic hits |
| UI | Next.js on port 3000; FastAPI HTML workspace on port 8080 |
| Models | Gemini operator keys; optional per-user OpenRouter |
| Local runtime | Docker Compose for API, pgvector, and Redis; Next.js runs separately |

## Request routing

![Request routing](diagrams/request-routing.png)

Chat turn path (`POST /v1/threads/{id}/messages/stream`):

1. Guardrails inspect the prompt and ticker before any model call.
2. Intent routing sends the turn to conversation, refuse, or filing research.
3. Filing follow-ups are rewritten with the last 3 history pairs. The rewrite cannot change the session ticker.
4. The semantic cache may return a prior filing answer for the same ticker set, memory fingerprint, and web-search flag.
5. Otherwise the LangGraph supervisor plans, searches, retrieves, grades, and streams stage events.
6. The thread stores the user turn, assistant reply, citations, and optional web sources.

`POST /v1/query` and `POST /v1/query/stream` still run guardrails, then go straight into the filing supervisor.

## Filing supervisor

![Filing supervisor](diagrams/filing-supervisor.png)

- Planning chooses narrative, numeric, mixed, or unsupported.
- Decomposition splits mixed year-over-year questions into narrative and numeric jobs.
- `ALL` researches up to 4 seed tickers with concurrency 4.
- Web search is optional per turn. Snippets enter generation as untrusted `web_context`.
- Research retries a weak or off-section retrieval once per job.
- The critic can send weak jobs back to researching. It cannot approve a citation.
- The synthesizer must cite the company that filed the excerpt or reported the fact.
- The deterministic grader is the citation authority. A web URL or another company's excerpt fails closed.
- Persist stores research-memory pointers only: accessions, sections, concepts, parser version, and primary ticker.

Streamed stages include `planning`, `decomposing`, `searching_web`, `researching`, `checking_evidence`, `synthesizing`, `verifying`, and `persist`.

## Ingest and retrieval

1. Resolve tickers through the SEC ticker map.
2. Fetch submissions, company facts, and filing documents under the fair-access rate limit.
3. Cache EDGAR payloads on disk with TTL and checksums.
4. Parse filing HTML into section-aware chunks.
5. Embed chunks and store them in Postgres with pgvector.
6. Retrieve with hybrid BM25 + vector search, then fuse ranks with RRF.

Queries use this local index. `sync` force-refreshes the EDGAR cache, then repeats ingest and index for the seed tickers, already indexed tickers, or any tickers you pass in.

## Models

Operator chat defaults to Gemini through the OpenAI-compatible endpoint. Embeddings stay on `gemini-embedding-2`.

- Chat starts on `gemini-2.5-flash`.
- API keys round-robin. A key that 404s for a model is skipped for that model.
- On 429 or 503, the client rotates to the next healthy key immediately.
- If the primary chat model fails, Gemini chat falls through `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-flash-lite-latest`, and `gemini-3-flash-preview`.
- A user OpenRouter key and model skip the Gemini fallback chain.
