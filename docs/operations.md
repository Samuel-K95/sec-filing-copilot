# Operations

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Node.js 20+
- Docker Desktop
- Redis, or Docker Compose Redis on port 6379

## Local setup

```powershell
copy .env.example .env
```

Set `SEC_USER_AGENT` to a real contact string, `GEMINI_API_KEYS` before indexing or querying, and `SESSION_SECRET` to a long random string. `TAVILY_API_KEY` is optional. Langfuse keys are optional.

OAuth callback URLs:

- Google: `{FRONTEND_BASE_URL}/v1/auth/oauth/google/callback`
- GitHub: `{FRONTEND_BASE_URL}/v1/auth/oauth/github/callback`

Local Google callback: `http://localhost:3000/v1/auth/oauth/google/callback`. Production Google callback: `https://cited-sec-copilot.vercel.app/v1/auth/oauth/google/callback`. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` to enable **Continue with Google**. After Google returns, the API redirects to `{FRONTEND_BASE_URL}/app`. On Render set `APP_ENV=production`, `PUBLIC_BASE_URL=https://sec-filing-copilot.onrender.com`, and `FRONTEND_BASE_URL=https://cited-sec-copilot.vercel.app`.

Backend:

```powershell
cd backend
uv sync --group dev
uv run pytest
uv run python -m app sync
uv run python -m app serve --host 127.0.0.1 --port 8080
```

Next.js client:

```powershell
cd client
copy .env.example .env.local
npm install
npm run dev
```

Set `BACKEND_URL` in `client/.env.local` to the API origin. Local default is `http://127.0.0.1:8080`. Production uses the Render URL. The Next.js app reads that value for server fetches and `/v1/*` rewrites.

Open [http://localhost:3000](http://localhost:3000). The FastAPI HTML workspace is at [http://localhost:8080/app](http://localhost:8080/app).

## Docker

```powershell
copy .env.example .env
docker compose up --build
```

The API is published on port 8080. Postgres with pgvector is published on port 5433. Run the Next.js client separately for the main chat workspace.

## Sync filings and add tickers

The searchable index is a snapshot. Sync force-refreshes EDGAR cache, downloads current 10-K / 10-Q filings, and reindexes changed documents.

```powershell
cd backend
uv run python -m app sync
uv run python -m app sync --tickers TSLA
```

With no `--tickers`, sync updates the seed list plus any ticker already in the index. After a new ticker is indexed, it appears in the chat dropdown.

Admins can also call `POST /v1/sync` or use **Sync** on the admin page.

Signed-in users can store an OpenRouter key and chat model at [http://localhost:3000/app/settings](http://localhost:3000/app/settings), or on the FastAPI page at [http://localhost:8080/app/settings](http://localhost:8080/app/settings). The key is encrypted. Embeddings stay on the operator Gemini model.

## Evaluation

```powershell
cd backend
uv run python -m app eval
uv run python -m app eval --live
```

Live golden scoring needs a populated index and working Gemini keys. Promptfoo, if installed:

```powershell
npx promptfoo eval -c evals/promptfoo.yaml
```

CI runs lint, tests, and deterministic eval gates.

## Failure modes

| Symptom | Likely cause | What the system does |
|---|---|---|
| Startup exits immediately | `SEC_USER_AGENT` missing a contact email | Process refuses to start |
| Query returns 401 | No session cookie | Sign in first |
| Query returns 403 | Missing CSRF token or non-admin ingest | Retry from the signed-in UI |
| Query returns 409 | Ticker has no indexed chunks | Admin ingest and index first |
| Query returns 404 | Unknown ticker | No EDGAR lookup beyond the ticker map |
| Query returns 429 | Per-user rate limit | Wait for the one-minute window |
| Query returns 502 | Chat or embedding provider error after rotation and fallback | No partial uncited answer |
| Abstain `citation_failed` | Excerpt missing from evidence, or wrong company | Grader drops the draft |
| Abstain `insufficient_evidence` | Retrieval stayed below threshold after retry | No guessed filing answer |
| Abstain `out_of_scope` / `unsupported_question` | Trading advice, forecast, or injection | Deterministic block |
| Web sources missing | Search disabled, timed out, or returned no usable URLs | Filing answer still proceeds |

## Rollback

1. Stop the API, the Next.js client, or `docker compose down`.
2. Check out the previous known-good commit on `main`.
3. Restore `.env` from a local copy. Do not commit secrets.
4. If the index schema changed, recreate Postgres with `docker compose down -v` only when you intend to drop local vectors, then re-run ingest and index.
5. Confirm `/readyz`, one cited query, one conversation turn, and one abstention trap.
