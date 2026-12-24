from fastapi import Request

from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService


def get_cache(request: Request) -> DiskCache:
    return request.app.state.cache


def get_client(request: Request) -> EdgarClient:
    return request.app.state.edgar_client


def get_ingest_service(request: Request) -> IngestService:
    return request.app.state.ingest_service
