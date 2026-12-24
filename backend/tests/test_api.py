from fastapi.testclient import TestClient


def test_healthz(api_client: TestClient) -> None:
    response = api_client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "x-request-id" in response.headers


def test_readyz(api_client: TestClient) -> None:
    response = api_client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_settings_require_contact_email() -> None:
    from app.config import Settings

    settings = Settings(sec_user_agent="missing-contact")
    try:
        settings.require_sec_user_agent()
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "SEC_USER_AGENT" in str(exc)
