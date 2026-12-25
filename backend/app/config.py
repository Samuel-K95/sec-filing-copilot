from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8080

    sec_user_agent: str = Field(default="", min_length=0)
    sec_max_requests_per_second: float = Field(default=8.0, gt=0, le=8.0)
    sec_request_timeout_seconds: float = Field(default=30.0, gt=0)
    sec_max_retries: int = Field(default=4, ge=1, le=8)

    cache_dir: Path = Path("./data/cache")
    ticker_map_ttl_seconds: int = Field(default=86_400, ge=60)
    submissions_ttl_seconds: int = Field(default=21_600, ge=60)
    company_facts_ttl_seconds: int = Field(default=86_400, ge=60)
    filing_document_ttl_seconds: int = Field(default=2_592_000, ge=60)

    seed_tickers: str = "AAPL,NVDA,MSFT,JPM"
    max_10k_filings: int = Field(default=2, ge=1, le=10)
    max_10q_filings: int = Field(default=4, ge=1, le=12)

    database_url: str = "postgresql+psycopg://copilot:copilot@localhost:5433/copilot"
    index_backend: str = "postgres"

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = Field(default=1536, ge=8, le=3072)
    chat_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = Field(default=45.0, gt=0)
    llm_max_retries: int = Field(default=3, ge=1, le=6)

    retrieval_top_k: int = Field(default=8, ge=1, le=30)
    rrf_k: int = Field(default=60, ge=1)
    min_rrf_score: float = Field(default=0.01, ge=0)
    chunk_size_tokens: int = Field(default=800, ge=100)
    chunk_overlap_tokens: int = Field(default=120, ge=0)
    parser_version: str = "2"

    @field_validator("cache_dir", mode="after")
    @classmethod
    def resolve_cache_dir(cls, value: Path) -> Path:
        if value.is_absolute():
            return value
        return (_REPO_ROOT / value).resolve()

    @field_validator("sec_user_agent")
    @classmethod
    def strip_user_agent(cls, value: str) -> str:
        return value.strip()

    @property
    def seed_ticker_list(self) -> list[str]:
        return [ticker.strip().upper() for ticker in self.seed_tickers.split(",") if ticker.strip()]

    def require_sec_user_agent(self) -> str:
        user_agent = self.sec_user_agent
        if not user_agent or "@" not in user_agent:
            raise ValueError(
                "SEC_USER_AGENT must include a contact email, e.g. "
                "'RiskIntelligenceCopilot/0.1 (you@example.com)'"
            )
        return user_agent

    def require_openai_api_key(self) -> str:
        key = self.openai_api_key.strip()
        if not key:
            raise ValueError("OPENAI_API_KEY is required for indexing and query")
        return key


@lru_cache
def get_settings() -> Settings:
    return Settings()
