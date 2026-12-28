import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from app.api.deps import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    get_auth_store,
    get_current_user,
    get_optional_user,
    require_csrf,
)
from app.auth.oauth import authorize_url, fetch_oauth_profile
from app.auth.passwords import hash_password, verify_password
from app.auth.schemas import AuthProviders, LoginRequest, RegisterRequest, UserPublic
from app.auth.store import AuthStore, UserRecord, new_token
from app.config import Settings

router = APIRouter(prefix="/v1/auth", tags=["auth"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _set_cookie(
    response: Response, settings: Settings, name: str, value: str, httponly: bool
) -> None:
    response.set_cookie(
        name,
        value,
        httponly=httponly,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_seconds,
        path="/",
    )


def _clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/")


async def _issue_session(
    response: Response, store: AuthStore, settings: Settings, user: UserRecord
) -> UserPublic:
    session = await store.create_session(user.id, settings.session_ttl_seconds)
    _set_cookie(response, settings, SESSION_COOKIE, session.id, httponly=True)
    _set_cookie(response, settings, CSRF_COOKIE, session.csrf_token, httponly=False)
    return user.public()


def _frontend_redirect(settings: Settings, path: str) -> str:
    base = (settings.frontend_base_url or settings.public_base_url).rstrip("/")
    return f"{base}{path}"


def _normalize_email(email: str) -> str:
    value = email.strip().lower()
    if not EMAIL_RE.match(value):
        raise HTTPException(status_code=422, detail="invalid email")
    return value


async def _admin_flag(store: AuthStore, settings: Settings, email: str) -> bool:
    if await store.count_users() == 0:
        return True
    return bool(settings.admin_email) and email == settings.admin_email.strip().lower()


@router.get("/csrf")
async def csrf(request: Request, response: Response) -> dict[str, str]:
    settings = _settings(request)
    user = await get_optional_user(request)
    token = request.cookies.get(CSRF_COOKIE) or new_token()
    if user is not None:
        session = getattr(request.state, "session", None)
        if session is not None:
            token = session.csrf_token
    _set_cookie(response, settings, CSRF_COOKIE, token, httponly=False)
    return {"csrf_token": token}


@router.get("/providers", response_model=AuthProviders)
async def providers(request: Request) -> AuthProviders:
    settings = _settings(request)
    return AuthProviders(google=settings.google_oauth_enabled, github=settings.github_oauth_enabled)


@router.post("/register", response_model=UserPublic)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    store: Annotated[AuthStore, Depends(get_auth_store)],
) -> UserPublic:
    require_csrf(request)
    email = _normalize_email(body.email)
    if await store.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="email already registered")
    settings = _settings(request)
    user = await store.create_user(
        email=email,
        display_name=body.display_name.strip(),
        password_hash=hash_password(body.password),
        is_admin=await _admin_flag(store, settings, email),
    )
    return await _issue_session(response, store, settings, user)


@router.post("/login", response_model=UserPublic)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    store: Annotated[AuthStore, Depends(get_auth_store)],
) -> UserPublic:
    require_csrf(request)
    email = _normalize_email(body.email)
    user = await store.get_user_by_email(email)
    if (
        user is None
        or not user.password_hash
        or not verify_password(body.password, user.password_hash)
    ):
        raise HTTPException(status_code=401, detail="invalid email or password")
    return await _issue_session(response, store, _settings(request), user)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    store: Annotated[AuthStore, Depends(get_auth_store)],
) -> dict[str, str]:
    require_csrf(request)
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await store.delete_session(token)
    _clear_cookie(response, SESSION_COOKIE)
    _clear_cookie(response, CSRF_COOKIE)
    return {"status": "ok"}


@router.get("/me", response_model=UserPublic)
async def me(user: Annotated[UserRecord, Depends(get_current_user)]) -> UserPublic:
    return user.public()


@router.get("/oauth/{provider}")
async def oauth_start(provider: str, request: Request) -> RedirectResponse:
    settings = _settings(request)
    if provider == "google" and not settings.google_oauth_enabled:
        raise HTTPException(status_code=404, detail="google oauth is not configured")
    if provider == "github" and not settings.github_oauth_enabled:
        raise HTTPException(status_code=404, detail="github oauth is not configured")
    if provider not in {"google", "github"}:
        raise HTTPException(status_code=404, detail="unknown oauth provider")
    state = new_token()
    redirect = RedirectResponse(authorize_url(settings, provider, state), status_code=302)
    _set_cookie(redirect, settings, "copilot_oauth_state", state, httponly=True)
    return redirect


@router.get("/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    request: Request,
    store: Annotated[AuthStore, Depends(get_auth_store)],
    code: str | None = None,
    state: str | None = None,
) -> RedirectResponse:
    settings = _settings(request)
    expected = request.cookies.get("copilot_oauth_state")
    if not code or not state or not expected or state != expected:
        return RedirectResponse(_frontend_redirect(settings, "/login?error=oauth"), status_code=302)
    if provider not in {"google", "github"}:
        raise HTTPException(status_code=404, detail="unknown oauth provider")
    try:
        profile = await fetch_oauth_profile(settings, request.app.state.llm_http, provider, code)
    except Exception:
        return RedirectResponse(_frontend_redirect(settings, "/login?error=oauth"), status_code=302)
    user = await store.get_oauth_user(provider, profile["provider_user_id"])
    if user is None:
        user = await store.get_user_by_email(profile["email"])
        if user is None:
            user = await store.create_user(
                email=profile["email"],
                display_name=profile["display_name"],
                password_hash=None,
                is_admin=await _admin_flag(store, settings, profile["email"]),
            )
        await store.link_oauth(user.id, provider, profile["provider_user_id"])
    redirect = RedirectResponse(_frontend_redirect(settings, "/app"), status_code=302)
    await _issue_session(redirect, store, settings, user)
    _clear_cookie(redirect, "copilot_oauth_state")
    return redirect
