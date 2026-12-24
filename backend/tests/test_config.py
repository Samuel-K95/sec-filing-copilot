from app.config import Settings


def test_seed_ticker_list_normalizes() -> None:
    settings = Settings(seed_tickers=" aapl, nvda,msft ")
    assert settings.seed_ticker_list == ["AAPL", "NVDA", "MSFT"]


def test_user_agent_with_email_is_accepted() -> None:
    settings = Settings(sec_user_agent="RiskIntelligenceCopilot/0.1 (dev@example.com)")
    assert "dev@example.com" in settings.require_sec_user_agent()
