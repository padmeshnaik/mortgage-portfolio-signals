"""Deployment policy and server-owned, opaque browser sessions."""

import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlsplit

import sqlalchemy as sa
from fastapi import Depends, HTTPException, Request
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .storage.connection import database
from .storage.schema_current import sessions

Role = Literal["viewer", "analyst", "admin"]
ROLES = ("admin", "analyst", "viewer")
SESSION = "__Host-risklens"
FLOW = "__Host-risklens-login"
CALLBACK = "/api/auth/callback"
SESSION_TTL = 3600
FLOW_TTL = 300


def _https(url: str, *, origin: bool = False) -> bool:
    parsed = urlsplit(url)
    return (
        url.startswith("https://")
        and bool(parsed.hostname)
        and not parsed.username
        and not parsed.password
        and not any(c in url for c in ("?", "#", "\\", "@"))
        and not any(c.isspace() for c in url)
        and re.fullmatch(r"[A-Za-z0-9.-]+(:[0-9]+)?", parsed.netloc) is not None
        and (parsed.port is None or parsed.port > 0)
        and (not origin or not parsed.path)
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="RISKLENS_", hide_input_in_errors=True, frozen=True
    )
    mode: Literal["public", "private"] = "public"
    development: bool = False
    # Retired switch. It cannot grant access in either mode.
    bounded_demo: bool = False
    test_identity: SecretStr | None = None
    origin: str = ""
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: SecretStr | None = None
    oidc_authorization_url: str = ""
    oidc_token_url: str = ""
    oidc_jwks_url: str = ""
    db_host: str = ""
    db_name: str = ""
    app_password: SecretStr | None = None
    broker_url: SecretStr | None = None
    max_request_bytes: int = Field(default=16384, ge=1024, le=65536)
    expensive_per_minute: int = Field(default=60, ge=1, le=600)

    @property
    def private(self) -> bool:
        return self.mode == "private"

    @property
    def binding(self) -> str:
        return fingerprint(
            "\0".join((self.origin, self.oidc_issuer, self.oidc_client_id))
        )

    @model_validator(mode="after")
    def configured(self) -> "Settings":
        if self.test_identity is not None:
            raise ValueError("Test identity configuration is forbidden")
        if self.origin and not _https(self.origin, origin=True):
            raise ValueError("Expected one exact HTTPS origin")
        if not self.private:
            return self
        urls = [
            self.oidc_issuer,
            self.oidc_authorization_url,
            self.oidc_token_url,
            self.oidc_jwks_url,
        ]
        if (
            not self.origin
            or not self.oidc_client_id.strip()
            or not all(_https(u) for u in urls)
            or not self.db_host.strip()
            or not self.db_name.strip()
            or not all(
                secret
                and secret.get_secret_value().strip()
                and not secret.get_secret_value().startswith("replace-")
                for secret in (
                    self.oidc_client_secret,
                    self.app_password,
                    self.broker_url,
                )
            )
            or urlsplit(self.broker_url.get_secret_value()).scheme
            not in ("redis", "rediss")
            or not urlsplit(self.broker_url.get_secret_value()).hostname
        ):
            raise ValueError("Incomplete private service settings")
        return self


def fingerprint(text: str) -> str:
    return sha256(text.encode()).hexdigest()


@dataclass(frozen=True)
class Principal:
    owner_hash: str
    role: Role
    csrf: str


def token(request: Request) -> str | None:
    user = getattr(request.state, "principal", None)
    return user.owner_hash if user else None


def owner(request: Request) -> str:
    key = token(request)
    if not key:
        raise HTTPException(401, "Sign in required")
    return key


Owner = Annotated[str, Depends(owner)]


def save_session(settings: Settings, kind: str, data: dict, seconds: int) -> str:
    key = secrets.token_urlsafe(32)
    now = sa.func.now()
    with database().begin() as conn:
        conn.execute(sessions.delete().where(sessions.c.expires_at <= now))
        conn.execute(
            sessions.insert().values(
                digest=fingerprint(key),
                kind=kind,
                payload={"binding": settings.binding, "data": data},
                expires_at=now + timedelta(seconds=seconds),
            )
        )
    return key


def read_session(
    settings: Settings, key: str, kind: str, *, consume: bool = False
) -> dict | None:
    if not re.fullmatch("[A-Za-z0-9_-]{43}", key):
        return None
    c = sessions.c
    query = sessions.delete().returning(c.payload) if consume else sa.select(c.payload)
    with database().begin() as conn:
        value = conn.scalar(
            query.where(
                c.digest == fingerprint(key),
                c.kind == kind,
                c.expires_at > sa.func.now(),
            )
        )
    if value and value["binding"] == settings.binding:
        return value["data"]
    return None


def researcher(settings: Settings, key: str) -> Principal | None:
    data = read_session(settings, key, "researcher")
    if data and data.get("role") in ROLES:
        return Principal(**data)
    return None
