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
    redis_url: str = "redis://127.0.0.1:6379/0"
    chat_cache_ttl_seconds: int = Field(default=3600, ge=30)

    gemini_api_keys: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    embedding_model: str = "gemini-embedding-2"
    embedding_dim: int = Field(default=768, ge=8, le=3072)
    chat_model: str = "gemini-2.5-flash"
    gemini_chat_fallback_model: str = "gemini-3.5-flash-lite"
    gemini_chat_fallback_models: str = (
        "gemini-3.5-flash-lite,gemini-3.1-flash-lite,"
        "gemini-flash-lite-latest,gemini-3-flash-preview"
    )
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_timeout_seconds: float = Field(default=45.0, gt=0)
    llm_max_retries: int = Field(default=10, ge=1, le=20)

    retrieval_top_k: int = Field(default=8, ge=1, le=30)
    rrf_k: int = Field(default=60, ge=1)
    min_rrf_score: float = Field(default=0.01, ge=0)
    chunk_size_tokens: int = Field(default=800, ge=100)
    chunk_overlap_tokens: int = Field(default=120, ge=0)
    parser_version: str = "2"

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    semantic_cache_enabled: bool = True
    semantic_cache_threshold: float = Field(default=0.97, ge=0, le=1)
    semantic_cache_ttl_seconds: int = Field(default=3600, ge=30)
    semantic_cache_max_entries: int = Field(default=200, ge=10, le=2000)
    eval_faithfulness_min: float = Field(default=0.88, ge=0, le=1)
    eval_relevancy_min: float = Field(default=0.85, ge=0, le=1)
    eval_abstention_min: float = Field(default=0.90, ge=0, le=1)
    eval_results_dir: Path = Path("./data/evals")

    session_secret: str = "dev-session-secret-change-me"
    key_encryption_secret: str = ""
    session_ttl_seconds: int = Field(default=1_209_600, ge=300)
    admin_email: str = ""
    public_base_url: str = "http://localhost:8080"
    frontend_base_url: str = "http://localhost:3000"
    google_client_id: str = ""
    google_client_secret: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""
    user_query_limit_per_minute: int = Field(default=30, ge=1, le=300)
    web_search_enabled: bool = True
    tavily_api_key: str = ""

    @field_validator("cache_dir", "eval_results_dir", mode="after")
    @classmethod
    def resolve_repo_path(cls, value: Path) -> Path:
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

    @property
    def chat_fallback_model_list(self) -> list[str]:
        raw = self.gemini_chat_fallback_models.strip()
        models = [item.strip() for item in raw.split(",") if item.strip()]
        if models:
            return models
        single = self.gemini_chat_fallback_model.strip()
        return [single] if single else []

    def require_sec_user_agent(self) -> str:
        user_agent = self.sec_user_agent
        if not user_agent or "@" not in user_agent:
            raise ValueError(
                "SEC_USER_AGENT must include a contact email, e.g. "
                "'RiskIntelligenceCopilot/0.1 (you@example.com)'"
            )
        return user_agent

    def require_gemini_api_keys(self) -> list[str]:
        keys = [k.strip() for k in self.gemini_api_keys.split(",") if k.strip()]
        if not keys:
            raise ValueError("GEMINI_API_KEYS is required for indexing and query")
        return keys

    @property
    def cookie_secure(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def google_oauth_enabled(self) -> bool:
        return bool(self.google_client_id.strip() and self.google_client_secret.strip())

    @property
    def github_oauth_enabled(self) -> bool:
        return bool(self.github_client_id.strip() and self.github_client_secret.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
