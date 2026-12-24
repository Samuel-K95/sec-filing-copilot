import argparse
import asyncio
import json

import httpx

from app.config import get_settings
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService
from app.edgar.rate_limiter import TokenBucketRateLimiter
from app.logging import configure_logging


async def run_ingest(tickers: list[str] | None) -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    user_agent = settings.require_sec_user_agent()
    cache = DiskCache(settings.cache_dir)
    limiter = TokenBucketRateLimiter(settings.sec_max_requests_per_second)
    headers = {
        "User-Agent": user_agent,
        "Accept-Encoding": "gzip, deflate",
        "Accept": "application/json, text/html, */*;q=0.8",
    }
    timeout = httpx.Timeout(settings.sec_request_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as http:
        client = EdgarClient(settings, cache, http, limiter)
        service = IngestService(settings, client, cache)
        result = await service.ingest_tickers(tickers)
    print(json.dumps(result.model_dump(mode="json"), indent=2))
    return 0 if result.status in {"ok", "partial"} else 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest", help="Fetch and cache SEC filings for tickers")
    ingest.add_argument("--tickers", nargs="*", help="Tickers to ingest; defaults to SEED_TICKERS")
    args = parser.parse_args()
    if args.command == "ingest":
        raise SystemExit(asyncio.run(run_ingest(args.tickers)))
    parser.error("unknown command")


if __name__ == "__main__":
    main()
