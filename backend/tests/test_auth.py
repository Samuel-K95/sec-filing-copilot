from fastapi.testclient import TestClient


def csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.get("/v1/auth/csrf").json()["csrf_token"]
    return {"X-CSRF-Token": token}


def register(
    client: TestClient,
    email: str,
    password: str = "password123",
    display_name: str = "Analyst",
) -> dict:
    response = client.post(
        "/v1/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
        headers=csrf_headers(client),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_landing_page_is_factual(api_client: TestClient) -> None:
    response = api_client.get("/")
    assert response.status_code == 200
    text = response.text
    assert "Cited" in text
    assert "10-K" in text and "10-Q" in text
    assert "XBRL" in text
    assert "accession" in text
    assert "abstention" in text
    assert "not investment advice" in text
    assert "AAPL" in text and "NVDA" in text and "MSFT" in text and "JPM" in text
    assert "Sign in to open the chat workspace" in text
    assert "Evals & Telemetry" not in text


def test_login_and_register_pages(api_client: TestClient) -> None:
    assert api_client.get("/login").status_code == 200
    assert api_client.get("/register").status_code == 200
    redirected = api_client.get("/app", follow_redirects=False)
    assert redirected.status_code == 302
    assert redirected.headers["location"] == "/login"


def test_oauth_buttons_hidden_without_credentials(api_client: TestClient) -> None:
    payload = api_client.get("/v1/auth/providers").json()
    assert payload == {"google": False, "github": False}
    missing = api_client.get("/v1/auth/oauth/google", follow_redirects=False)
    assert missing.status_code == 404


def test_google_oauth_start_redirects_when_configured(api_client: TestClient) -> None:
    settings = api_client.app.state.settings
    settings.google_client_id = "google-client"
    settings.google_client_secret = "google-secret"
    payload = api_client.get("/v1/auth/providers").json()
    assert payload["google"] is True
    start = api_client.get("/v1/auth/oauth/google", follow_redirects=False)
    assert start.status_code == 302
    assert "accounts.google.com" in start.headers["location"]
    assert "google-client" in start.headers["location"]
    assert "http%3A%2F%2Flocalhost%3A3000%2Fv1%2Fauth%2Foauth%2Fgoogle%2Fcallback" in start.headers[
        "location"
    ]
    assert start.cookies.get("copilot_oauth_state")


def test_google_oauth_callback_creates_session(api_client: TestClient, monkeypatch) -> None:
    settings = api_client.app.state.settings
    settings.google_client_id = "google-client"
    settings.google_client_secret = "google-secret"
    settings.frontend_base_url = "http://localhost:3000"

    async def fake_profile(*_args, **_kwargs) -> dict[str, str]:
        return {
            "provider_user_id": "google-user-1",
            "email": "google.user@example.com",
            "display_name": "Google User",
        }

    monkeypatch.setattr("app.api.auth_routes.fetch_oauth_profile", fake_profile)
    start = api_client.get("/v1/auth/oauth/google", follow_redirects=False)
    state = start.cookies.get("copilot_oauth_state")
    callback = api_client.get(
        f"/v1/auth/oauth/google/callback?code=test-code&state={state}",
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == "http://localhost:3000/app"
    me = api_client.get("/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "google.user@example.com"
    assert me.json()["is_admin"] is True


def test_register_login_and_me(api_client: TestClient) -> None:
    user = register(api_client, "first@example.com")
    assert user["email"] == "first@example.com"
    assert user["is_admin"] is True
    me = api_client.get("/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "first@example.com"
    api_client.post("/v1/auth/logout", headers=csrf_headers(api_client), json={})
    assert api_client.get("/v1/auth/me").status_code == 401
    login = api_client.post(
        "/v1/auth/login",
        json={"email": "first@example.com", "password": "password123"},
        headers=csrf_headers(api_client),
    )
    assert login.status_code == 200
    workspace = api_client.get("/app")
    assert workspace.status_code == 200
    assert "New filing chat" in workspace.text
    assert '<select id="ticker"' in workspace.text
    assert "AAPL · Apple" in workspace.text


def test_second_user_is_not_admin(api_client: TestClient) -> None:
    register(api_client, "admin@example.com")
    api_client.post("/v1/auth/logout", headers=csrf_headers(api_client), json={})
    user = register(api_client, "user@example.com", display_name="User")
    assert user["is_admin"] is False


def test_unauthenticated_apis_return_401(api_client: TestClient) -> None:
    assert api_client.get("/v1/telemetry").status_code == 401
    assert api_client.get("/v1/evals/latest").status_code == 401
    assert api_client.get("/v1/threads").status_code == 401
    query = api_client.post(
        "/v1/query",
        json={"ticker": "AAPL", "question": "What supply chain risks does Apple disclose?"},
        headers=csrf_headers(api_client),
    )
    assert query.status_code == 401
    ingest = api_client.post("/v1/ingest", json={}, headers=csrf_headers(api_client))
    assert ingest.status_code == 401


def test_csrf_required_for_register(api_client: TestClient) -> None:
    response = api_client.post(
        "/v1/auth/register",
        json={"email": "csrf@example.com", "password": "password123", "display_name": "CSRF"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "invalid csrf token"


def test_thread_isolation(api_client: TestClient) -> None:
    register(api_client, "owner@example.com")
    created = api_client.post(
        "/v1/threads",
        json={"title": "Apple risks", "ticker": "AAPL"},
        headers=csrf_headers(api_client),
    )
    assert created.status_code == 200
    thread_id = created.json()["id"]
    listed = api_client.get("/v1/threads")
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == thread_id

    other = TestClient(api_client.app)
    register(other, "other@example.com", display_name="Other")
    stolen = other.get(f"/v1/threads/{thread_id}")
    assert stolen.status_code == 404
    own = api_client.get(f"/v1/threads/{thread_id}")
    assert own.status_code == 200
    assert own.json()["title"] == "Apple risks"
    other.close()


def test_non_admin_cannot_ingest(api_client: TestClient) -> None:
    register(api_client, "admin2@example.com")
    api_client.post("/v1/auth/logout", headers=csrf_headers(api_client), json={})
    register(api_client, "member@example.com", display_name="Member")
    response = api_client.post("/v1/ingest", json={}, headers=csrf_headers(api_client))
    assert response.status_code == 403
