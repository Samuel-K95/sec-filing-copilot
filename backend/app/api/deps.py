from fastapi import Request

from app.agent.graph import FilingAgent
from app.db.store import IndexStore
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService
from app.indexing.indexer import IndexService
from app.retrieval.hybrid import HybridRetriever


def get_cache(request: Request) -> DiskCache:
    return request.app.state.cache


def get_client(request: Request) -> EdgarClient:
    return request.app.state.edgar_client


def get_ingest_service(request: Request) -> IngestService:
    return request.app.state.ingest_service


def get_store(request: Request) -> IndexStore:
    return request.app.state.store


def get_index_service(request: Request) -> IndexService:
    return request.app.state.index_service


def get_retriever(request: Request) -> HybridRetriever:
    return request.app.state.retriever


def get_agent(request: Request) -> FilingAgent:
    return request.app.state.agent
