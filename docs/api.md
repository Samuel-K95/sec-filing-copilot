# API

Base URL for local review: `http://localhost:8080`.

Cookie-authenticated writes require `X-CSRF-Token`. Fetch the token from `GET /v1/auth/csrf`.

## Public

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/healthz` | Liveness |
| `GET` | `/readyz` | Readiness |
| `GET` | `/v1/auth/csrf` | CSRF token |
| `GET` | `/v1/auth/providers` | Enabled OAuth providers |
| `POST` | `/v1/auth/register` | Create an account |
| `POST` | `/v1/auth/login` | Start a session |
| `POST` | `/v1/auth/logout` | End a session |
| `GET` | `/v1/auth/oauth/{provider}` | Start Google or GitHub OAuth |
| `GET` | `/v1/auth/oauth/{provider}/callback` | Finish OAuth |

## Authenticated

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/v1/auth/me` | Current user |
| `GET` | `/v1/tickers` | Indexed tickers |
| `GET` | `/v1/companies/{ticker}` | Company filing metadata |
| `POST` | `/v1/retrieve` | Hybrid retrieval hits |
| `POST` | `/v1/query` | Filing supervisor answer |
| `POST` | `/v1/query/stream` | Filing supervisor SSE |
| `GET` | `/v1/threads` | List private threads |
| `POST` | `/v1/threads` | Create a thread |
| `GET` | `/v1/threads/{id}` | Thread detail |
| `PATCH` | `/v1/threads/{id}` | Rename or reticker a thread |
| `DELETE` | `/v1/threads/{id}` | Delete a thread |
| `POST` | `/v1/threads/{id}/messages` | Chat turn |
| `POST` | `/v1/threads/{id}/messages/stream` | Chat turn SSE |
| `POST` | `/v1/threads/{id}/regenerate/stream` | Regenerate the last answer |
| `GET` | `/v1/llm/models` | Available chat models |
| `GET` | `/v1/llm/settings` | Current user model settings |
| `PUT` | `/v1/llm/settings` | Save an OpenRouter key and model |
| `DELETE` | `/v1/llm/settings` | Clear user model settings |

Chat and query bodies accept `web_search` (`true` by default). Set it to `false` to skip web context for that turn.

## Admin

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/ingest` | Fetch SEC filings |
| `POST` | `/v1/index` | Chunk, embed, and store filings |
| `POST` | `/v1/sync` | Refresh EDGAR sources, then ingest and index |
| `GET` | `/v1/telemetry` | Local traces and usage |
| `GET` | `/v1/evals/latest` | Latest eval report |
| `POST` | `/v1/evals/run` | Run the eval suite |

The first registered user becomes admin. `ADMIN_EMAIL` can also grant admin on that address.
