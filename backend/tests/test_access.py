import asyncio
import base64
import logging
import secrets
import time
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

import httpx
import httpx2
import pytest
from joserfc import jwt
from joserfc.jwk import RSAKey
from pydantic import ValidationError
from synthetic_auth import ISSUER, ORIGIN, login, private_settings

from risklens import oidc
from risklens.access import CALLBACK, SESSION, Settings
from risklens.api import create_app
from risklens.experiments import tasks


def browser(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN)


def test_no_identity_toggle_or_partial_private_configuration():
    with pytest.raises(ValidationError):
        Settings(mode="private")
    for override in [
        {"oidc_client_secret": ""},
        {"oidc_token_url": "http://issuer.invalid"},
        {"oidc_jwks_url": ""},
        {"origin": "*"},
        {"origin": ORIGIN + "/extra"},
        {"db_name": ""},
        {"broker_url": ""},
        {"oidc_client_id": ""},
        {"test_identity": "admin"},
    ]:
        with pytest.raises(ValidationError):
            private_settings(**override)
    with pytest.raises(ValidationError):
        Settings(test_identity="viewer")


def test_direct_public_requests_never_write_even_with_old_dev_switches():
    async def check():
        app = create_app(Settings(mode="public", development=True, bounded_demo=True))
        async with browser(app) as c:
            c.cookies.set("risklens_demo", "a" * 64)
            c.headers.update({"X-Role": "admin", "X-Test-Identity": "synthetic"})
            for method, path in [
                ("POST", "experiments"),
                ("POST", "experiments/a/cancel"),
                ("POST", "runs/a/exports"),
                ("POST", "backtests"),
                ("POST", "backtests/a/freeze"),
                ("PUT", "uploads"),
                ("DELETE", "runs/a"),
                ("PATCH", "admin"),
                ("POST", "sql"),
            ]:
                r = await c.request(method, "/api/" + path)
                assert r.status_code == 403
                assert len(r.headers["x-request-id"]) == 32
            for path in ("uploads", "raw", "sql", "files", "auth/login"):
                assert (await c.get("/api/" + path)).status_code == 404
            assert (await c.get("/api/catalog")).status_code == 403
            assert (await c.get("/api/admin/status")).status_code == 403
            assert (await c.get("/api/auth/session")).json()["private"] is False

    asyncio.run(check())


@pytest.mark.usefixtures("postgres")
def test_roles_session_csrf_exact_origin_and_cross_user():
    async def check():
        app = create_app(private_settings())
        async with browser(app) as a, browser(app) as b, browser(app) as viewer:
            for path in (
                "demo/presets",
                "experiments",
                "backtests",
                "artifacts/x",
                "runs/a/loans/SYN-AK-0000",
                "catalog",
            ):
                assert (
                    await a.get(
                        "/api/" + path,
                        headers={"X-Role": "admin", "X-Test-Identity": "analyst"},
                    )
                ).status_code == 401
            subject = login(a)
            login(b, "admin")
            login(viewer, "viewer", subject)
            config = (await a.get("/api/catalog")).json()["default"]
            assert (await a.get("/api/admin/status")).status_code == 403
            assert (await b.get("/api/admin/status")).status_code == 200
            assert (await viewer.get("/api/experiments")).status_code == 200
            path = "/api/experiments"
            headers = {"Idempotency-Key": "research-1"}
            for changes in [
                {"Origin": ORIGIN + ".evil.invalid"},
                {"Origin": "null"},
                {"X-CSRF-Token": "incorrect"},
                {"X-CSRF-Token": ""},
            ]:
                assert (
                    await a.post(path, json=config, headers=headers | changes)
                ).status_code == 403
            assert (
                await viewer.post(path, json=config, headers=headers)
            ).status_code == 403
            accepted = (
                (await a.post(path, json=config, headers=headers))
                .raise_for_status()
                .json()
            )
            job = accepted["status_url"]
            assert (await b.get(job)).status_code == 404
            assert (await b.post(job + "/cancel")).status_code == 404
            assert (await viewer.get(job)).status_code == 200
            assert (await viewer.post(job + "/cancel")).status_code == 403
            tasks.execute(accepted["run_id"])
            base = "/api/runs/" + accepted["run_id"]
            for suffix in ("/portfolios", "/quality", "/compare", "/exports"):
                assert (await b.get(base + suffix)).status_code == 404
            files = (await a.post(base + "/exports")).raise_for_status().json()
            for file in files:
                url = "/api/artifacts/" + file["artifact_id"]
                assert (await viewer.get(url)).status_code == 200
                assert (await b.get(url)).status_code == 404
            saved = a.cookies.get(SESSION)
            assert (await a.post("/api/auth/logout")).status_code == 204
            a.cookies.clear()
            a.cookies.set(SESSION, saved)
            assert (await a.get(job)).status_code == 401
            login(a, subject=subject)
            assert (await a.get(job)).status_code == 200

    asyncio.run(check())


@pytest.mark.usefixtures("postgres")
def test_limits_safe_errors_and_redacted_logs(caplog, monkeypatch):
    monkeypatch.setattr("risklens.security.monotonic", lambda: 100.0)

    async def check():
        app = create_app(
            private_settings(max_request_bytes=1024, expensive_per_minute=2)
        )

        @app.get("/api/test-error")
        def broken():
            raise RuntimeError("sensitive-synthetic-value")

        async with browser(app) as c:
            login(c)
            path = "/api/backtests"
            assert (await c.post(path, json={"x": "x" * 2000})).status_code == 413

            async def chunks():
                yield b"x" * 900
                yield b"y" * 200

            assert (
                await c.post(
                    path, content=chunks(), headers={"Content-Type": "application/json"}
                )
            ).status_code == 413
            bad = await c.post(path, json={"x": "sensitive-synthetic-value"})
            assert bad.status_code == 422 and "sensitive" not in bad.text
            assert (await c.get(path)).status_code == 429
            response = await c.get("/api/test-error?code=sensitive-synthetic-value")
            assert response.status_code == 500
            assert response.headers["x-request-id"] == response.json()["request_id"]
            assert "sensitive" not in response.text
            assert "sensitive" not in caplog.text
            assert response.headers["x-request-id"] in caplog.text

    with caplog.at_level(logging.INFO):
        asyncio.run(check())


@pytest.mark.usefixtures("postgres")
def test_real_authlib_flow_with_synthetic_in_memory_provider(monkeypatch):
    key = RSAKey.generate_key(2048, parameters={"kid": "test"})
    claims = {}
    issued = []

    def provider(req):
        if req.url.path == "/keys":
            return httpx2.Response(200, json={"keys": [key.as_dict(private=False)]})
        assert req.url.path == "/token"
        fields = parse_qs(req.content.decode())
        verifier = fields["code_verifier"][0]
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest())
        issued.append(challenge.rstrip(b"=").decode())
        assert fields["redirect_uri"] == [ORIGIN + CALLBACK]
        token = jwt.encode({"alg": "RS256", "kid": "test"}, claims, key)
        return httpx2.Response(
            200,
            json={
                "id_token": token,
                "token_type": "Bearer",
                "access_token": secrets.token_urlsafe(20),
            },
        )

    make = oidc.client

    def mocked(settings):
        remote = make(settings)
        remote.client_kwargs["transport"] = httpx2.MockTransport(provider)
        return remote

    monkeypatch.setattr(oidc, "client", mocked)

    async def check():
        app = create_app(private_settings())
        async with browser(app) as c:

            async def begin():
                r = await c.get("/api/auth/login")
                assert r.status_code == 302
                params = parse_qs(urlsplit(r.headers["location"]).query)
                assert params["code_challenge_method"] == ["S256"]
                assert params["response_type"] == ["code"]
                assert params["redirect_uri"] == [ORIGIN + CALLBACK]
                now = int(time.time())
                claims.update(
                    iss=ISSUER,
                    sub="fictional",
                    aud="synthetic-test",
                    iat=now,
                    exp=now + 300,
                    roles=["analyst"],
                    nonce=params["nonce"][0],
                )
                return params

            params = await begin()
            assert (await c.get(CALLBACK + "?state=wrong&code=fake")).status_code == 401
            assert not issued
            for override in [
                {"nonce": "wrong"},
                {"iss": "https://foreign.invalid"},
                {"aud": "wrong"},
                {"roles": []},
                {"exp": 1},
            ]:
                params = await begin()
                claims.update(override)
                r = await c.get(
                    CALLBACK, params={"state": params["state"][0], "code": "fake"}
                )
                assert r.status_code == (403 if "roles" in override else 401)
                assert issued[-1] == params["code_challenge"][0]
                assert not c.cookies.get(SESSION)
            params = await begin()
            args = {"state": params["state"][0], "code": "fake"}
            r = await c.get(CALLBACK, params=args)
            assert r.status_code == 303
            assert r.headers["location"] == ORIGIN + "/"
            cookie = r.headers["set-cookie"].lower()
            assert all(
                s in cookie for s in ("secure", "httponly", "samesite=lax", "path=/")
            )
            assert "fictional" not in cookie and claims["nonce"] not in cookie
            assert (await c.get(CALLBACK, params=args)).status_code == 401
            info = (await c.get("/api/auth/session")).json()
            assert info["role"] == "analyst" and info["csrf"]
            assert (await c.get("/api/experiments")).status_code == 200

    asyncio.run(check())
