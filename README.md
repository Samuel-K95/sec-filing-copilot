# Cited

Cited is a research agent for official US 10-K and 10-Q filings. It routes each turn, retrieves evidence, and either returns cited claims or abstains.

Filing claims must match indexed SEC excerpts or XBRL facts. Web results can add context and source links. They cannot ground a filing claim. This is not investment advice.

Live app: [https://cited-sec-copilot.vercel.app/](https://cited-sec-copilot.vercel.app/)

## Overview

A signed-in user picks a session ticker, or `ALL`, and asks Cited about indexed companies: `AAPL`, `NVDA`, `MSFT`, and `JPM`. Greetings stay on the conversation path. Filing questions go through retrieval, citation grading, and abstention when evidence is missing.

The workspace keeps one ticker per chat. Follow-ups stay on that ticker. `ALL` researches each company separately and cites each company on its own.

Answers come from the local index, not from a live EDGAR lookup on every question. Refresh that index with sync when filings change or when you add a ticker.

Official sources:

- [SEC company tickers](https://www.sec.gov/files/company_tickers.json)
- [SEC company submissions](https://data.sec.gov/submissions/)
- [SEC XBRL company facts](https://data.sec.gov/api/xbrl/companyfacts/)
- [SEC EDGAR archives](https://www.sec.gov/Archives/edgar/data/)
- [SEC EDGAR search](https://www.sec.gov/edgar/search/)

## Architecture

![Request routing](docs/diagrams/request-routing.png)

Chat turns pass through guardrails, then intent routing. Conversation and refuse replies skip filing research. Filing turns rewrite follow-ups against the session ticker, check the semantic cache, and run the LangGraph supervisor: plan, optional web search, retrieve, grade citations, then answer or abstain.

The Next.js app on port 3000 is the main UI. The FastAPI service on port 8080 owns auth, ingest, retrieval, and the agent. Details are in [docs/architecture.md](docs/architecture.md).

## How to run

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 20+, and Docker Desktop.

1. Copy the env file and set `SEC_USER_AGENT`, `GEMINI_API_KEYS`, and `SESSION_SECRET`.

```powershell
copy .env.example .env
```

2. Start Postgres and Redis.

```powershell
docker compose up -d postgres redis
```

3. Install, ingest, index, and serve the API.

```powershell
cd backend
uv sync --group dev
uv run python -m app sync
uv run python -m app serve --host 127.0.0.1 --port 8080
```

4. In a second terminal, start the Next.js client.

```powershell
cd client
copy .env.example .env.local
npm install
npm run dev
```

The client loads `BACKEND_URL` from `client/.env.local`. Keep the local default, or set it to the deployed API origin.

5. Open [http://localhost:3000](http://localhost:3000), register the first account, and sign in. That first user is admin. To use Google sign-in, set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, and add `{FRONTEND_BASE_URL}/v1/auth/oauth/google/callback` as an authorized redirect URI.

The FastAPI HTML workspace is at [http://localhost:8080/app](http://localhost:8080/app). Sample questions are in [QUESTIONS.md](QUESTIONS.md).

To run the API stack only:

```powershell
docker compose up --build
```

The API is then on [http://localhost:8080](http://localhost:8080). Start the Next.js client separately if you want the main chat UI. More setup detail is in [docs/operations.md](docs/operations.md).

To refresh existing companies, or to add a ticker such as `TSLA`:

```powershell
cd backend
uv run python -m app sync
uv run python -m app sync --tickers TSLA
```

Admins can add a ticker from [http://localhost:3000/app/admin](http://localhost:3000/app/admin). Enter `TSLA`, ingest it, then index it when the page asks. **Sync** refreshes companies that are already indexed.

Signed-in users can paste an OpenRouter key and pick a chat model at [http://localhost:3000/app/settings](http://localhost:3000/app/settings). Filing search still uses the app embedding model.

## Documentation

| Document | Contents |
|---|---|
| [docs/](docs/) | Documentation index |
| [docs/overview.md](docs/overview.md) | Product purpose and boundaries |
| [docs/architecture.md](docs/architecture.md) | Routing, supervisor, data flow |
| [docs/design.md](docs/design.md) | Design choices |
| [docs/api.md](docs/api.md) | HTTP endpoints |
| [docs/operations.md](docs/operations.md) | Setup, evals, failure modes |
| [docs/codebase.md](docs/codebase.md) | Folder map |

## Repository

- [backend/](backend/) — API, agent, ingest, and tests
- [backend/app/](backend/app/) — application code
- [backend/evals/](backend/evals/) — golden, red-team, and agentic sets
- [backend/tests/](backend/tests/) — backend tests
- [client/](client/) — Next.js workspace
- [docs/](docs/) — project documentation
- [.github/](.github/) — CI workflow

## License and use

Cited uses official SEC data under EDGAR fair-access rules. Do not treat answers as trading recommendations.
