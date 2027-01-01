"""Confidential OIDC client. Browser cookies contain random handles only."""

import secrets
from dataclasses import asdict
from urllib.parse import parse_qs, urlsplit

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from .access import (
    CALLBACK,
    FLOW,
    FLOW_TTL,
    ROLES,
    SESSION,
    SESSION_TTL,
    Principal,
    Role,
    Settings,
    fingerprint,
    read_session,
    save_session,
)


class SessionInfo(BaseModel):
    private: bool
    role: Role | None
    csrf: str | None


def client(settings: Settings):
    oauth = OAuth()
    return oauth.register(
        name="research",
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret.get_secret_value(),
        authorize_url=settings.oidc_authorization_url,
        access_token_url=settings.oidc_token_url,
        issuer=settings.oidc_issuer,
        jwks_uri=settings.oidc_jwks_url,
        id_token_signing_alg_values_supported=["RS256"],
        client_kwargs={
            "scope": "openid",
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": "client_secret_basic",
            "timeout": 8,
            "trust_env": False,
            "follow_redirects": False,
        },
    )


def _cookie(response: Response, name: str, key: str, lifetime: int) -> None:
    response.set_cookie(
        name,
        key,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
        max_age=lifetime,
    )


def auth_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/auth", tags=["Session"])
    remote = client(settings) if settings.private else None

    @router.get("/session")
    def session(request: Request) -> SessionInfo:
        user = request.state.principal
        return SessionInfo(
            private=settings.private,
            role=user.role if user else None,
            csrf=user.csrf if user else None,
        )

    @router.get("/login")
    async def login(request: Request) -> Response:
        if remote is None:
            raise HTTPException(404, "Unavailable")
        request.scope["session"] = {}
        redirect = await remote.authorize_redirect(
            request, settings.origin + CALLBACK, response_type="code"
        )
        params = parse_qs(urlsplit(redirect.headers["location"]).query)
        if not (
            params.get("code_challenge_method") == ["S256"]
            and all(params.get(k) for k in ("nonce", "state", "code_challenge"))
        ):
            raise HTTPException(503, "Sign in unavailable")
        key = await run_in_threadpool(
            save_session, settings, "login", dict(request.session), FLOW_TTL
        )
        _cookie(redirect, FLOW, key, FLOW_TTL)
        return redirect

    @router.get("/callback")
    async def callback(request: Request) -> Response:
        if remote is None:
            raise HTTPException(404, "Unavailable")
        flow = await run_in_threadpool(
            read_session, settings, request.cookies.get(FLOW, ""), "login", consume=True
        )
        query = request.query_params
        if (
            not flow
            or any(
                len(query.getlist(k)) != 1 or not query[k] for k in ("code", "state")
            )
            or "error" in query
            or query.get("iss", settings.oidc_issuer) != settings.oidc_issuer
        ):
            raise HTTPException(401, "Sign in failed")
        request.scope["session"] = flow
        try:
            # Authlib binds state, redirect URI, verifier and nonce to this login,
            # exchanges the code and validates the signed ID token against the JWKS.
            result = await remote.authorize_access_token(
                request,
                claims_options={
                    "iss": {"essential": True, "value": settings.oidc_issuer},
                    "aud": {"essential": True},
                    "sub": {"essential": True},
                    "exp": {"essential": True},
                    "iat": {"essential": True},
                    "nonce": {"essential": True},
                },
            )
            if not result.get("id_token"):
                raise ValueError
            claims = result["userinfo"]
            subject = claims["sub"]
            if not isinstance(subject, str) or not subject.strip():
                raise ValueError
            roles = claims.get("roles")
            role = next(
                (r for r in ROLES if isinstance(roles, list) and r in roles), None
            )
        except Exception:
            raise HTTPException(401, "Sign in failed") from None
        if not role:
            raise HTTPException(403, "Research role required")
        user = Principal(
            fingerprint(settings.oidc_issuer + "\0" + subject),
            role,
            secrets.token_urlsafe(32),
        )
        await run_in_threadpool(
            read_session,
            settings,
            request.cookies.get(SESSION, ""),
            "researcher",
            consume=True,
        )
        key = await run_in_threadpool(
            save_session, settings, "researcher", asdict(user), SESSION_TTL
        )
        response = RedirectResponse(settings.origin + "/", status_code=303)
        _cookie(response, FLOW, "", 0)
        _cookie(response, SESSION, key, SESSION_TTL)
        return response

    @router.post("/logout")
    def logout(request: Request) -> Response:
        read_session(
            settings, request.cookies.get(SESSION, ""), "researcher", consume=True
        )
        response = Response(status_code=204)
        _cookie(response, SESSION, "", 0)
        return response

    return router
