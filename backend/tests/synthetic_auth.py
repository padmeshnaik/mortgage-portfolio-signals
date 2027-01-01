"""Only packaged with the isolated tests. There is no test login HTTP route."""

import os
import secrets
from dataclasses import asdict
from uuid import uuid4

import httpx

from risklens.access import (
    SESSION,
    Principal,
    Role,
    Settings,
    fingerprint,
    save_session,
)

ORIGIN = "https://research.invalid"
ISSUER = "https://identity.invalid"


def private_settings(**overrides) -> Settings:
    return Settings(
        **(
            {
                "mode": "private",
                "origin": ORIGIN,
                "oidc_issuer": ISSUER,
                "oidc_client_id": "synthetic-test",
                "oidc_client_secret": secrets.token_urlsafe(32),
                "oidc_authorization_url": ISSUER + "/authorize",
                "oidc_token_url": ISSUER + "/token",
                "oidc_jwks_url": ISSUER + "/keys",
                "broker_url": "redis://broker.invalid/0",
            }
            | overrides
        )
    )


def login(
    client: httpx.AsyncClient, role: Role = "analyst", subject: str | None = None
) -> str:
    if (
        os.getenv("RISKLENS_DB_HOST") != "db-test"
        or os.getenv("RISKLENS_DB_NAME") != "risklens_test"
        or client.base_url.host not in ("test", "research.invalid")
    ):
        raise RuntimeError("Synthetic identities require the isolated test database")
    subject = subject or uuid4().hex
    user = Principal(
        fingerprint(ISSUER + "\0" + subject), role, secrets.token_urlsafe(32)
    )
    key = save_session(private_settings(), "researcher", asdict(user), 3600)
    client.cookies.set(SESSION, key)
    client.headers.update({"Origin": ORIGIN, "X-CSRF-Token": user.csrf})
    return subject
