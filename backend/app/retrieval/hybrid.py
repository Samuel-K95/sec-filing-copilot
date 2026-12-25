from app.config import Settings
from app.db.store import IndexStore
from app.indexing.models import RetrievedChunk
from app.llm.client import SupportsEmbed


class EmptyIndexError(RuntimeError):
    pass


class HybridRetriever:
    def __init__(self, settings: Settings, store: IndexStore, embeddings: SupportsEmbed) -> None:
        self.settings = settings
        self.store = store
        self.embeddings = embeddings

    async def retrieve(
        self,
        query: str,
        ticker: str,
        *,
        top_k: int | None = None,
        sections: list[str] | None = None,
        form_types: list[str] | None = None,
        accession_nos: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        ticker = ticker.upper()
        if await self.store.count_chunks(ticker) == 0:
            raise EmptyIndexError(f"no indexed chunks for {ticker}")
        vectors = await self.embeddings.embed([query])
        return await self.store.search(
            query=query,
            query_embedding=vectors[0],
            ticker=ticker,
            top_k=top_k or self.settings.retrieval_top_k,
            sections=sections,
            form_types=form_types,
            accession_nos=accession_nos,
            rrf_k=self.settings.rrf_k,
        )
