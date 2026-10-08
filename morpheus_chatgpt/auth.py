"""OAuth resource-server verification, separate from website/local sessions."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import os
import time
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import jwt
from mcp.server.auth.provider import AccessToken
from starlette.responses import JSONResponse

from core.project_recall import READ_SCOPE
from core.project_commands import WRITE_SCOPE

METADATA_WRITES_SETTING = "MORPHEUSWIRE_MCP_METADATA_WRITES_ENABLED"


def metadata_writes_from_env() -> bool:
    value = os.getenv(METADATA_WRITES_SETTING, "false").strip().lower()
    if value not in {"true", "false"}:
        raise RuntimeError("MCP metadata writes require explicit true or false configuration")
    return value == "true"


class AuthenticationUnavailable(RuntimeError):
    pass


def _https_url(value: str) -> None:
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("OAuth URLs must be explicit HTTPS URLs without credentials or query strings")


@dataclass(frozen=True, slots=True)
class OAuthConfiguration:
    issuer: str
    resource: str
    jwks_url: str
    client_ids: frozenset[str]
    required_scopes: tuple[str, ...] = (READ_SCOPE,)
    metadata_writes_enabled: bool = False

    def __post_init__(self) -> None:
        if type(self.metadata_writes_enabled) is not bool:
            raise ValueError("MCP metadata write configuration must be a boolean")
        for value in (self.issuer, self.resource, self.jwks_url):
            _https_url(value)
        if urlsplit(self.resource).path != "/mcp":
            raise ValueError("The hosted MCP resource must use the /mcp path")
        if not self.client_ids or any(not c or c == "*" or len(c) > 512 for c in self.client_ids):
            raise ValueError("Explicit OAuth client registration is required")
        if not self.required_scopes or any(not s or any(c.isspace() for c in s) for s in self.required_scopes):
            raise ValueError("Explicit OAuth scopes are required")

    @property
    def supported_scopes(self) -> tuple[str, ...]:
        return (READ_SCOPE, WRITE_SCOPE) if self.metadata_writes_enabled else (READ_SCOPE,)

    @classmethod
    def from_env(cls) -> "OAuthConfiguration":
        names = ("MORPHEUSWIRE_MCP_ISSUER", "MORPHEUSWIRE_MCP_RESOURCE",
                 "MORPHEUSWIRE_MCP_JWKS_URL", "MORPHEUSWIRE_MCP_CLIENT_IDS")
        if any(not os.getenv(name) for name in names):
            raise RuntimeError("MCP OAuth resource configuration is incomplete")
        # No session-token, service-key or localhost-development fallback.
        return cls(
            issuer=os.environ["MORPHEUSWIRE_MCP_ISSUER"],
            resource=os.environ["MORPHEUSWIRE_MCP_RESOURCE"],
            jwks_url=os.environ["MORPHEUSWIRE_MCP_JWKS_URL"],
            client_ids=frozenset(c.strip() for c in os.environ["MORPHEUSWIRE_MCP_CLIENT_IDS"].split(",") if c.strip()),
            metadata_writes_enabled=metadata_writes_from_env(),
        )


class OAuthTokenVerifier:
    def __init__(self, config: OAuthConfiguration, http_client: httpx.AsyncClient):
        self.config = config
        self.http = http_client
        self._keys: list[dict] = []
        self._loaded_at = 0.0
        self._lock = asyncio.Lock()

    async def _refresh_keys(self, kid: str) -> None:
        async with self._lock:
            age = time.monotonic() - self._loaded_at
            known = any(key.get("kid") == kid for key in self._keys)
            if self._keys and age < 300 and (known or age < 5):
                return
            try:
                async with self.http.stream("GET", self.config.jwks_url, follow_redirects=False, timeout=10) as response:
                    if response.status_code != 200:
                        raise AuthenticationUnavailable("authentication_backend_unavailable")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > 256 * 1024:
                            raise AuthenticationUnavailable("authentication_backend_unavailable")
                        body.extend(chunk)
                payload = json.loads(body)
                keys = payload.get("keys") if isinstance(payload, dict) else None
                if not isinstance(keys, list) or not 1 <= len(keys) <= 64 or any(not isinstance(k, dict) for k in keys):
                    raise AuthenticationUnavailable("authentication_backend_unavailable")
            except (httpx.HTTPError, ValueError) as exc:
                raise AuthenticationUnavailable("authentication_backend_unavailable") from exc
            self._keys = keys
            self._loaded_at = time.monotonic()

    async def verify_token(self, token: str) -> AccessToken | None:
        if not isinstance(token, str) or len(token) > 16384:
            return None
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            return None
        algorithm = header.get("alg")
        kid = header.get("kid")
        if not isinstance(algorithm, str) or algorithm not in {"RS256", "ES256"} or not isinstance(kid, str) or not 1 <= len(kid) <= 200:
            return None
        # jku/x5u and all other token-provided discovery URLs are deliberately ignored.
        await self._refresh_keys(kid)
        keys = [key for key in self._keys if key.get("kid") == kid
                and key.get("use", "sig") == "sig"
                and key.get("alg", algorithm) == algorithm
                and isinstance(key.get("key_ops", ["verify"]), list)
                and "verify" in key.get("key_ops", ["verify"])]
        if len(keys) != 1:
            return None
        try:
            key = jwt.PyJWK.from_dict(keys[0], algorithm=algorithm).key
            claims = jwt.decode(token, key, algorithms=[algorithm], issuer=self.config.issuer,
                                audience=self.config.resource, leeway=0,
                                options={"require": ["iss", "aud", "sub", "exp", "iat", "client_id"]})
            if (claims["aud"] != self.config.resource
                    or type(claims["exp"]) is not int or type(claims["iat"]) is not int
                    or not 0 < claims["exp"] - claims["iat"] <= 3600):
                return None
            subject = str(UUID(claims["sub"]))
            scopes = claims.get("scope")
            if (subject != claims["sub"] or claims["client_id"] not in self.config.client_ids
                    or claims.get("role") != "authenticated" or not isinstance(scopes, str)):
                return None
            granted = scopes.split()
            if not set(self.config.required_scopes).issubset(granted):
                return None
            return AccessToken(token=token, client_id=claims["client_id"], subject=subject,
                               scopes=granted, expires_at=int(claims["exp"]), resource=self.config.resource,
                               claims={"iss": self.config.issuer})
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError):
            return None


class AuthenticationAvailabilityMiddleware:
    """An issuer outage is retryable, not a request to relink the account."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        try:
            await self.app(scope, receive, send)
        except AuthenticationUnavailable:
            if scope["type"] != "http":
                raise
            response = JSONResponse({"error": "authentication_backend_unavailable"},
                                    status_code=503, headers={"Retry-After": "2"})
            await response(scope, receive, send)
