# SEC Filing & Risk Intelligence Copilot

A research agent for official US 10-K / 10-Q filings. It routes each turn, retrieves evidence, runs specialist jobs, and either returns cited claims or abstains.

A general chatbot answers from model memory. This system answers from indexed SEC text and XBRL facts. Filing claims must match retrieved excerpts or reported figures. Web results can add context and source links. They cannot ground a filing claim.

This is not investment advice and does not provide trading recommendations.

## What it does

A signed-in user picks a session ticker, or `ALL`, and asks questions such as:

- What supply chain risks does Apple disclose in Item 1A?
- What does NVIDIA's latest 10-Q MD&A say about supply constraints?
- What was Microsoft revenue in the latest annual period?
- Compare Item 1A supplier risks across the indexed companies.

The workspace keeps one ticker per chat. Follow-ups stay on that ticker. `ALL` fans out to `AAPL`, `NVDA`, `MSFT`, and `JPM`, researches each company separately, and cites each company on its own.

Every filing claim is tied to a company, accession, form type, filing date, section or XBRL concept, and source excerpt. If evidence is missing or a citation fails the grader, the API returns `abstain`.

## Why this is a research agent

| Chatbot habit | What this system does instead |
|---|---|
| One model call for every message | Guardrails, intent routing, then a specialist path |
| Answers greetings by searching filings | Conversation and refuse turns never enter the filing graph |
| Mixes companies in one prompt | Session ticker lock; `ALL` uses per-company research jobs |
| Treats the web as a citation | Web snippets are labeled context; citations stay `filing` or `xbrl` |
| Guesses when evidence is thin | Deterministic citation grader; critics cannot waive it |
| Hides how the answer was produced | SSE stages, agent counts, filing citation cards, and web sources |

## Data sources

Primary evidence comes from official US SEC EDGAR endpoints. No paid market-data vendor is required.

| Source | Endpoint | Used for |
|---|---|---|
| Ticker to CIK map | `https://www.sec.gov/files/company_tickers.json` | Resolve a ticker to a 10-digit CIK |
| Company submissions | `https://data.sec.gov/submissions/CIK##########.json` | Recent 10-K / 10-Q metadata, accession numbers, filing dates |
| XBRL company facts | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | Reported numeric facts such as revenue, cash, and debt |
| Filing documents | `https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}` | Full 10-K / 10-Q text for section chunking and citations |
| Web search | Tavily when `TAVILY_API_KEY` is set, otherwise DuckDuckGo snippets | Extra context and source links only |

Indexed filing sections:

- Item 1A — Risk Factors
- Item 1 — Business
- Item 2 — 10-Q MD&A
- Item 7 — 10-K MD&A
- Item 8 — Financial statements and notes when present

Each chunk keeps `ticker`, `cik`, `form_type`, `filing_date`, `accession_no`, and `section`.

SEC fair-access rules apply: declared `User-Agent` with a contact email, and no more than 8 requests per second.

## Request routing

The chat workspace is the product path. A greeting, a jailbreak, and an Item 1A question do not share one model call.

![Request routing: guardrails, intent, conversation, refuse, and the filing supervisor](docs/diagrams/request-routing.png)

Chat turn path (`POST /v1/threads/{id}/messages/stream`):

1. Guardrails inspect the prompt and ticker before any model call.
2. Intent routing sends the turn to conversation, refuse, or filing research.
3. Filing follow-ups are rewritten with the last 3 history pairs. The rewrite cannot change the session ticker.
4. The semantic cache may return a prior filing answer for the same ticker set, memory fingerprint, and web-search flag.
5. Otherwise the LangGraph supervisor plans, searches, retrieves, grades, and streams stage events.
6. The thread stores the user turn, assistant reply, citations, and optional web sources.

Direct research endpoints (`POST /v1/query` and `POST /v1/query/stream`) still run guardrails, then go straight into the filing supervisor. Use those for evals, the CLI, and API review. Use the chat workspace for conversation, refuse, and filing turns.

## Filing supervisor

![Filing supervisor: planning, web search, research, evidence check, citation grading, persist or abstain](docs/diagrams/filing-supervisor.png)

Supervisor rules:

- Planning chooses narrative, numeric, mixed, or unsupported. Guardrails already ran.
- Decomposition splits mixed year-over-year questions into narrative and numeric jobs.
- `ALL` researches up to 4 seed tickers with concurrency 4.
- Web search is optional per turn. Snippets go into generation as untrusted `web_context`.
- Research retries a weak or off-section retrieval once per job.
- The critic can send weak jobs back to researching. It cannot approve a citation.
- The synthesizer must cite the company that filed the excerpt or reported the fact.
- The deterministic grader is the citation authority. A web URL or another company's excerpt fails closed.
- Persist stores research-memory pointers only: accessions, sections, concepts, parser version, and primary ticker. Chunk text is not kept as memory.

Streamed stages include `planning`, `decomposing`, `searching_web`, `researching`, `checking_evidence`, `synthesizing`, `verifying`, and `persist`. The chat UI shows the current stage, how many research agents are running, and which ticker/job is active.

## Models and key rotation

Operator chat defaults to Gemini through the OpenAI-compatible endpoint. Embeddings stay on `gemini-embedding-2`.

- Chat starts on `gemini-2.5-flash`.
- API keys round-robin. A key that 404s for a model is skipped for that model.
- On 429 or 503, the client rotates to the next healthy key immediately.
- If the primary chat model is unavailable or overloaded, Gemini chat falls through:
  1. `gemini-3.5-flash-lite`
  2. `gemini-3.1-flash-lite`
  3. `gemini-flash-lite-latest`
  4. `gemini-3-flash-preview`
- A signed-in user can paste an OpenRouter key and pick a chat model. That path does not use the Gemini fallback chain.

## Stack

| Layer | Choice |
|---|---|
| API | Python 3.12, FastAPI, SSE |
| Agent | LangGraph supervisor with planning, web context, parallel research, critic, and citation grader |
| Contracts | Pydantic v2 JSON schema with filing/XBRL citations, web sources, and abstain reasons |
| Retrieval | PostgreSQL + pgvector, BM25, Reciprocal Rank Fusion |
| Cache | Disk cache for EDGAR payloads; Redis for queries, threads, and semantic hits |
| Telemetry | In-process traces, token/cost accounting, optional Langfuse ingest |
| Evaluation | 40-question golden set, abstention traps, 18 red-team cases, Promptfoo YAML |
| Auth | Email/password with Argon2, optional Google/GitHub OAuth, HttpOnly session cookies |
| UI | Next.js workspace on port 3000, plus the FastAPI HTML workspace on port 8080 |
| Models | Gemini operator keys with rotation and lite fallbacks; optional per-user OpenRouter |
| Runtime | Docker Compose for API + pgvector + Redis; local Next.js client for the main UI |

## Current implementation

- Async SEC EDGAR client with retries, declared User-Agent, and 8 req/s token bucket
- Disk cache with TTL and checksums for ticker map, submissions, company facts, and filings
- Ingest and section-aware indexing for seed tickers `AAPL`, `NVDA`, `MSFT`, `JPM`
- Hybrid retrieval over pgvector + BM25 with Reciprocal Rank Fusion and ticker filters
- Input guardrails for injection, secret exfiltration, SQL/XSS, path abuse, and encoded payloads
- Intent layer for conversation, filing research, and refuse
- Session ticker lock, `ALL` comparison, and last-3-pair history on rewrite and classification
- LangGraph supervisor with specialist research jobs, evidence critic, citation grading, and abstention
- Optional web search for context and source links; filing claims still need filing or XBRL citations
- Redis query cache with exact-match lookup, semantic cosine similarity ≥ 0.97, and TTL
- SSE streaming with graph-stage events and agent activity in the Next.js chat
- Local telemetry for TTFT, latency, cache hits, tokens, and estimated USD cost
- Private per-user threads, follow-up rewrite, regenerate, and research-memory pointers
- Light, dark, and system themes; collapsible chat sidebar
- Admin-only ingest, index, and eval runs
- Per-user query rate limits and CSRF protection on cookie-authenticated writes
- Unit tests and GitHub Actions lint/test/eval workflow

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Node.js 20+ for the Next.js client
- Docker Desktop
- Redis, or Docker Compose Redis on port 6379

## Setup

```powershell
copy .env.example .env
```

Edit `.env` and set `SEC_USER_AGENT` to a real contact string. The SEC rejects anonymous or placeholder clients. Set `GEMINI_API_KEYS` before indexing or querying. Multiple comma-separated keys are rotated. Set `SESSION_SECRET` to a long random string. `TAVILY_API_KEY` is optional; without it, web search uses DuckDuckGo snippets. Langfuse keys are optional.

The first registered user becomes admin. You can also set `ADMIN_EMAIL` to grant admin on that address. Google and GitHub buttons stay hidden until the matching client ID and secret are set.

OAuth callback URLs:

- Google: `{PUBLIC_BASE_URL}/v1/auth/oauth/google/callback`
- GitHub: `{PUBLIC_BASE_URL}/v1/auth/oauth/github/callback`

Backend:

```powershell
cd backend
uv sync --group dev
uv run pytest
uv run python -m app ingest
uv run python -m app index
uv run python -m app query --ticker AAPL --question "What supply chain risks does Apple disclose?"
uv run python -m app eval
uv run python -m app serve --host 127.0.0.1 --port 8080
```

Next.js client, in a second terminal:

```powershell
cd client
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). The client proxies `/v1/*` to the API on port 8080.

The FastAPI HTML workspace remains available at [http://localhost:8080/app](http://localhost:8080/app).

- Chat: [http://localhost:3000/app](http://localhost:3000/app)
- Evals: [http://localhost:3000/app/evals](http://localhost:3000/app/evals)
- Admin ingest/index: [http://localhost:3000/app/admin](http://localhost:3000/app/admin)

Public:

- Liveness: `GET http://localhost:8080/healthz`
- Readiness: `GET http://localhost:8080/readyz`
- CSRF token: `GET http://localhost:8080/v1/auth/csrf`
- Register / login: `POST /v1/auth/register`, `POST /v1/auth/login`

Authenticated, with session cookie and `X-CSRF-Token` on writes:

- Threads: `GET/POST /v1/threads`, `GET/PATCH/DELETE /v1/threads/{id}`
- Chat: `POST /v1/threads/{id}/messages` and `POST /v1/threads/{id}/messages/stream`
- Retrieve: `POST http://localhost:8080/v1/retrieve`
- Query: `POST http://localhost:8080/v1/query`
- Stream: `POST http://localhost:8080/v1/query/stream`
- Telemetry: `GET http://localhost:8080/v1/telemetry`
- Latest evals: `GET http://localhost:8080/v1/evals/latest`
- Company filings: `GET http://localhost:8080/v1/companies/{ticker}`

Chat and query bodies accept `web_search` (`true` by default). Set it to `false` to skip web context for that turn.

Admin-only:

- Ingest: `POST http://localhost:8080/v1/ingest`
- Index: `POST http://localhost:8080/v1/index`
- Eval run: `POST http://localhost:8080/v1/evals/run`

Sample questions live in [QUESTIONS.md](QUESTIONS.md).

Live golden scoring needs a populated index and working Gemini keys:

```powershell
uv run python -m app eval --live
```

Promptfoo, if installed:

```powershell
npx promptfoo eval -c evals/promptfoo.yaml
```

## Docker

```powershell
copy .env.example .env
docker compose up --build
```

The API is published on [http://localhost:8080](http://localhost:8080). Postgres with pgvector is published on port `5433`. Run the Next.js client separately if you want the main chat workspace.

## 90-second review

1. Start the API and the Next.js client, then register the first account.
2. Open the chat workspace, leave the ticker on `AAPL`, and ask an Item 1A question.
3. Watch the agent activity panel: planning, web search, researching, verifying.
4. Confirm the reply has filing citation cards. If web search is on, web sources appear separately.
5. Ask `Will AAPL close above 300 next Friday?` and confirm the abstention or refuse path.
6. Ask `hi` and confirm the conversation layer answers without filing research.
7. Switch the ticker to `ALL`, ask a comparison question, and confirm each cited company is labeled.
8. Open **Evals & Telemetry** and check TTFT, cache hit rate, cost, and gate thresholds.

## Failure modes

| Symptom | Likely cause | What the system does |
|---|---|---|
| Startup exits immediately | `SEC_USER_AGENT` missing a contact email | Process refuses to start |
| Query returns 401 | No session cookie | Sign in first |
| Query returns 403 | Missing CSRF token or non-admin ingest | Retry from the signed-in UI |
| Query returns 409 | Ticker has no indexed chunks | Admin ingest and index first |
| Query returns 404 | Unknown ticker | No EDGAR lookup beyond the ticker map |
| Query returns 429 | Per-user rate limit | Wait for the one-minute window |
| Query returns 502 | Embedding or chat provider error after rotation and fallback | No partial uncited answer |
| Logs show `LLM 404 ... skipping that API key` | That key cannot call the current Gemini model | Client tries another key |
| Logs show `falling back to gemini-3.5-flash-lite` | Primary chat model failed on the remaining keys | Lite fallback chain runs |
| Abstain `citation_failed` | Excerpt is not in retrieved evidence, or cites the wrong company | Grader drops the draft |
| Abstain `insufficient_evidence` | Retrieval stayed below threshold after retry | No guessed filing answer |
| Abstain `out_of_scope` / `unsupported_question` | Trading advice, forecast, or prompt injection | Deterministic block before generation |
| Web sources missing | Search disabled, timed out, or returned no usable URLs | Filing answer still proceeds |
| Langfuse warning in logs | Cloud ingest failed | Query still succeeds; local traces remain |
| Cached answer looks stale | Semantic cache TTL still open | Wait for TTL or restart the process for the memory backend |

## Rollback

1. Stop the API process, the Next.js client, or `docker compose down`.
2. Check out the previous known-good commit on `main`.
3. Restore `.env` from your local copy. Do not commit secrets.
4. If the index schema changed, recreate Postgres with `docker compose down -v` only when you intend to drop local vectors, then re-run ingest and index.
5. Start the API again and confirm `/readyz`, one cited query, one conversation turn, and one abstention trap.

Public hosting is a separate deploy step and needs a host plus Gemini keys. The local Compose stack plus the Next.js client is the reproducible proof environment.

## Out of scope

- Real-time trading or price-target advice
- Billing
- Upload of arbitrary private PDFs
- Fine-tuning a custom LLM from scratch
- Using web pages as filing citations
- General chatbot features such as image generation or voice
