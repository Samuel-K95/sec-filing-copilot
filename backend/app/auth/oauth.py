from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import Settings

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_USER = "https://openidconnect.googleapis.com/v1/userinfo"
GITHUB_AUTH = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN = "https://github.com/login/oauth/access_token"
GITHUB_USER = "https://api.github.com/user"
GITHUB_EMAILS = "https://api.github.com/user/emails"


def oauth_redirect_uri(settings: Settings, provider: str) -> str:
    base = (settings.frontend_base_url or settings.public_base_url).rstrip("/")
    return f"{base}/v1/auth/oauth/{provider}/callback"


def authorize_url(settings: Settings, provider: str, state: str) -> str:
    redirect_uri = oauth_redirect_uri(settings, provider)
    if provider == "google":
        query = urlencode(
            {
                "client_id": settings.google_client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": "openid email profile",
                "state": state,
                "access_type": "online",
                "prompt": "select_account",
            }
        )
        return f"{GOOGLE_AUTH}?{query}"
    query = urlencode(
        {
            "client_id": settings.github_client_id,
            "redirect_uri": redirect_uri,
            "scope": "read:user user:email",
            "state": state,
        }
    )
    return f"{GITHUB_AUTH}?{query}"


async def fetch_oauth_profile(
    settings: Settings, http: httpx.AsyncClient, provider: str, code: str
) -> dict[str, str]:
    redirect_uri = oauth_redirect_uri(settings, provider)
    if provider == "google":
        token = await _post_token(
            http,
            GOOGLE_TOKEN,
            {
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
        )
        profile = await _get_json(
            http,
            GOOGLE_USER,
            headers={"Authorization": f"Bearer {token}"},
        )
        email = str(profile.get("email") or "").lower()
        if not email:
            raise ValueError("Google account did not return an email")
        if profile.get("email_verified") is False:
            raise ValueError("Google email is not verified")
        return {
            "provider_user_id": str(profile.get("sub") or email),
            "email": email,
            "display_name": str(profile.get("name") or email.split("@")[0]),
        }

    token = await _post_token(
        http,
        GITHUB_TOKEN,
        {
            "client_id": settings.github_client_id,
            "client_secret": settings.github_client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        },
        accept_json=True,
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "RiskIntelligenceCopilot",
    }
    profile = await _get_json(http, GITHUB_USER, headers=headers)
    email = str(profile.get("email") or "").lower()
    if not email:
        emails = await _get_json(http, GITHUB_EMAILS, headers=headers)
        if isinstance(emails, list):
            primary = next(
                (
                    item
                    for item in emails
                    if isinstance(item, dict) and item.get("primary")
                ),
                None,
            )
            email = str((primary or {}).get("email") or "").lower()
    if not email:
        raise ValueError("GitHub account did not return an email")
    return {
        "provider_user_id": str(profile.get("id") or email),
        "email": email,
        "display_name": str(profile.get("name") or profile.get("login") or email.split("@")[0]),
    }


async def _post_token(
    http: httpx.AsyncClient,
    url: str,
    data: dict[str, str],
    accept_json: bool = False,
) -> str:
    headers = {"Accept": "application/json"} if accept_json else None
    response = await http.post(url, data=data, headers=headers)
    response.raise_for_status()
    payload = response.json()
    token = payload.get("access_token")
    if not token:
        raise ValueError("OAuth token exchange failed")
    return str(token)


async def _get_json(
    http: httpx.AsyncClient, url: str, headers: dict[str, str]
) -> Any:
    response = await http.get(url, headers=headers)
    response.raise_for_status()
    return response.json()
