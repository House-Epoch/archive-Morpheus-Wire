"""Morpheus OAuth authority, separate from account sessions and project state."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Any, Protocol
from urllib.parse import urlencode, urlsplit
from uuid import UUID, uuid4

import httpx
import jwt
from mcp.server.auth.middleware.client_auth import AuthenticationError
from mcp.server.auth.provider import (
    AccessToken, AuthorizationCode, AuthorizationParams, AuthorizeError,
    RefreshToken, RegistrationError, TokenError, construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from core.project_recall import READ_SCOPE
from core.project_commands import WRITE_SCOPE
from morpheus_chatgpt.auth import AuthenticationUnavailable, _https_url, metadata_writes_from_env
from morpheus_chatgpt.oauth_store import AuthRecord, AuthStore, record_key

TOKEN_TTL = 600
REQUEST_TTL = 600
CODE_TTL = 120
GRANT_TTL = 30 * 24 * 3600
_AUTH_METHODS = {"none", "client_secret_post"}


@dataclass(frozen=True, slots=True)
class HostedOAuthConfiguration:
    resource: str
    redirect_uris: frozenset[str]
    required_scopes: tuple[str, ...] = (READ_SCOPE,)
    # None means the durable registered-client policy is enforced by this
    # issuer's verifier. It is not a caller-selectable wildcard.
    client_ids: None = None
    metadata_writes_enabled: bool = False

    def __post_init__(self):
        if type(self.metadata_writes_enabled) is not bool:
            raise ValueError("MCP metadata write configuration must be a boolean")
        _https_url(self.resource)
        if urlsplit(self.resource).path != "/mcp":
            raise ValueError("The hosted MCP resource must use /mcp")
        if not self.redirect_uris or len(self.redirect_uris) > 4:
            raise ValueError("Exact ChatGPT OAuth callback registration is required")
        for uri in self.redirect_uris:
            parsed = urlsplit(uri)
            if (parsed.scheme != "https" or parsed.netloc != "chatgpt.com"
                    or parsed.query or parsed.fragment
                    or not (parsed.path == "/connector_platform_oauth_redirect"
                            or re.fullmatch(r"/connector/oauth/[A-Za-z0-9_-]{1,200}", parsed.path))):
                raise ValueError("Only exact documented ChatGPT callback URIs are allowed")

    @property
    def issuer(self) -> str:
        parsed = urlsplit(self.resource)
        return f"{parsed.scheme}://{parsed.netloc}"

    @property
    def supported_scopes(self) -> tuple[str, ...]:
        return (READ_SCOPE, WRITE_SCOPE) if self.metadata_writes_enabled else (READ_SCOPE,)

    @classmethod
    def from_env(cls):
        resource = os.environ.get("MORPHEUSWIRE_MCP_RESOURCE", "")
        redirects = os.environ.get("MORPHEUSWIRE_MCP_REDIRECT_URIS", "")
        if not resource or not redirects:
            raise RuntimeError("Hosted MCP resource and callback configuration is incomplete")
        return cls(resource, frozenset(v.strip() for v in redirects.split(",") if v.strip()),
                   metadata_writes_enabled=metadata_writes_from_env())


class AccountAuthority(Protocol):
    async def verify_session(self, bearer: str) -> str | None: ...
    async def is_active(self, subject: str) -> bool: ...


class SupabaseAccountAuthority:
    """Verify a consent session and current account using existing Auth APIs."""

    def __init__(self, url: str, publishable_key: str, service_key: str, http: httpx.AsyncClient):
        _https_url(url)
        self.url = url.rstrip("/")
        if not isinstance(publishable_key, str) or not 20 <= len(publishable_key) <= 4096:
            raise ValueError("A public Supabase browser key is required")
        if not publishable_key.startswith("sb_publishable_"):
            try:
                public_claims = jwt.decode(publishable_key, options={"verify_signature": False})
                if public_claims.get("role") != "anon":
                    raise ValueError("Not a public key")
            except (jwt.PyJWTError, ValueError):
                raise ValueError("Only a publishable or legacy anon key can enter the consent page") from None
        self.publishable_key = publishable_key
        self._service_key = service_key
        self.http = http

    async def _user(self, path: str, bearer: str, key: str) -> dict | None:
        try:
            async with self.http.stream(
                "GET", f"{self.url}/auth/v1/{path}",
                headers=({"apikey": key} if bearer.startswith("sb_secret_")
                         else {"apikey": key, "Authorization": f"Bearer {bearer}"}),
                timeout=10, follow_redirects=False,
            ) as response:
                if response.status_code == 404 or (path == "user" and response.status_code in (401, 403)):
                    return None
                if response.status_code != 200:
                    raise AuthenticationUnavailable("authentication_backend_unavailable")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > 256 * 1024:
                        raise AuthenticationUnavailable("authentication_backend_unavailable")
                    body.extend(chunk)
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise AuthenticationUnavailable("authentication_backend_unavailable")
            return payload
        except (httpx.HTTPError, ValueError) as exc:
            raise AuthenticationUnavailable("authentication_backend_unavailable") from exc

    @staticmethod
    def _active(user: dict | None) -> bool:
        if (not user or user.get("is_anonymous") is True or user.get("deleted_at")
                or not (user.get("email_confirmed_at") or user.get("phone_confirmed_at")
                        or user.get("confirmed_at"))):
            return False
        try:
            if str(UUID(user["id"])) != user["id"]:
                return False
            banned = user.get("banned_until")
            if banned and datetime.fromisoformat(banned.replace("Z", "+00:00")) > datetime.now(timezone.utc):
                return False
        except (KeyError, ValueError, TypeError, AttributeError):
            return False
        return True

    async def verify_session(self, bearer: str) -> str | None:
        if not isinstance(bearer, str) or not 20 <= len(bearer) <= 16384:
            return None
        user = await self._user("user", bearer, self.publishable_key)
        if not self._active(user) or user.get("role") != "authenticated":
            return None
        # Inspect assurance only after Auth has validated this exact bearer.
        try:
            claims = jwt.decode(bearer, options={"verify_signature": False})
            if (claims.get("sub") != user["id"] or claims.get("role") != "authenticated"
                    or claims.get("iss") != f"{self.url}/auth/v1" or claims.get("client_id")):
                return None
            if (any(f.get("status") == "verified" for f in user.get("factors", []))
                    and claims.get("aal") != "aal2"):
                return None
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
            return None
        # The Auth server validates the session. A service credential does not
        # name a user and cannot pass this account/session API.
        return user["id"]

    async def is_active(self, subject: str) -> bool:
        try:
            if str(UUID(subject)) != subject:
                return False
        except (ValueError, TypeError, AttributeError):
            return False
        user = await self._user(f"admin/users/{subject}", self._service_key, self._service_key)
        return self._active(user) and user.get("id") == subject and user.get("role") == "authenticated"


def _payload(**values: Any) -> dict[str, Any]:
    return {"schema_version": 1, **values}


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _fresh(record: AuthRecord | None) -> bool:
    return bool(record and type(record.payload.get("expires_at")) is int
                and record.payload["expires_at"] > int(time.time()))


class MorpheusOAuthProvider:
    """SDK provider with durable, atomic code/refresh consumption and revocation."""

    def __init__(self, config: HostedOAuthConfiguration, store: AuthStore,
                 accounts: AccountAuthority):
        self.config = config
        self.store = store
        self.accounts = accounts

    def _valid_client(self, client: OAuthClientInformationFull) -> bool:
        scopes = (client.scope or "").split()
        return bool(
            client.client_id and len(client.client_id) <= 512
            and client.redirect_uris and len(client.redirect_uris) <= 4
            and {str(v) for v in client.redirect_uris}.issubset(self.config.redirect_uris)
            and client.token_endpoint_auth_method in _AUTH_METHODS
            and set(client.grant_types).issubset({"authorization_code", "refresh_token"})
            and "authorization_code" in client.grant_types
            and client.response_types == ["code"]
            and READ_SCOPE in scopes and len(scopes) == len(set(scopes))
            and set(scopes).issubset({READ_SCOPE, WRITE_SCOPE})
        )

    def _consent_scopes(self, scopes: Any, client: OAuthClientInformationFull) -> list[str]:
        if (type(scopes) is not list or any(type(s) is not str for s in scopes)
                or READ_SCOPE not in scopes or len(scopes) != len(set(scopes))
                or not set(scopes).issubset(self.config.supported_scopes)
                or not set(scopes).issubset((client.scope or "").split())):
            raise AuthorizeError("invalid_scope", "Requested scopes are not enabled and registered")
        # Stable order is part of the private grant record; never infer a scope
        # from client capabilities, feature activation, token refresh, or recall.
        return [READ_SCOPE, WRITE_SCOPE] if WRITE_SCOPE in scopes else [READ_SCOPE]

    async def _client_record(self, client_id: str) -> AuthRecord | None:
        if not isinstance(client_id, str) or not 1 <= len(client_id) <= 512:
            return None
        record = await self.store.get(record_key("client", client_id))
        if record is None or record.payload.get("revoked_at") is not None:
            return None
        try:
            client = OAuthClientInformationFull.model_validate(record.payload["metadata"])
        except (ValueError, KeyError):
            return None
        return record if client.client_id == client_id and self._valid_client(client) else None

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        record = await self._client_record(client_id)
        return OAuthClientInformationFull.model_validate(record.payload["metadata"]) if record else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        if (not self._valid_client(client_info)
                or not set((client_info.scope or "").split()).issubset(self.config.supported_scopes)):
            raise RegistrationError("invalid_client_metadata", "Unsupported callback, scope or authentication method")
        metadata = client_info.model_dump(mode="json", exclude_none=True)
        secret = metadata.pop("client_secret", None)
        if client_info.token_endpoint_auth_method != "none" and not secret:
            raise RegistrationError("invalid_client_metadata", "A client secret is required")
        data = _payload(metadata=metadata, secret_hash=_digest(secret) if secret else None,
                        created_at=int(time.time()), revoked_at=None)
        if len(json.dumps(data)) > 16000:
            raise RegistrationError("invalid_client_metadata", "Client metadata is too large")
        key = record_key("client", client_info.client_id)
        if not await self.store.commit({key: None}, {key: data}):
            raise RegistrationError("invalid_client_metadata", "Client already registered")

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if params.scopes is None:
            params = params.model_copy(update={"scopes": [READ_SCOPE]})
        if not self._valid_client(client):
            raise AuthorizeError("unauthorized_client", "Client is not registered for this resource")
        if params.resource != self.config.resource:
            raise AuthorizeError("invalid_target", "The exact MCP resource is required")
        params = params.model_copy(update={"scopes": self._consent_scopes(params.scopes, client)})
        if (str(params.redirect_uri) not in self.config.redirect_uris
                or not params.state or len(params.state) > 2048
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", params.code_challenge)):
            raise AuthorizeError("invalid_request", "Registered callback, state and S256 PKCE are required")
        request_id = secrets.token_urlsafe(32)
        key = record_key("request", request_id)
        data = _payload(client_id=client.client_id, issuer=self.config.issuer,
                        resource=self.config.resource, params=params.model_dump(mode="json"),
                        expires_at=int(time.time()) + REQUEST_TTL,
                        browser_hash=None, decided_at=None)
        if not await self.store.commit({key: None}, {key: data}):
            raise AuthorizeError("temporarily_unavailable", "Authorization request could not be saved")
        return f"{self.config.issuer}/oauth/consent?{urlencode({'request': request_id})}"

    async def bind_request(self, request_id: str, browser_secret: str) -> AuthRecord:
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", request_id):
            raise AuthorizeError("invalid_request", "Authorization request is unavailable")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", browser_secret):
            raise AuthorizeError("invalid_request", "Browser binding is unavailable")
        key = record_key("request", request_id)
        record = await self.store.get(key)
        if (not _fresh(record) or record.payload.get("decided_at") is not None
                or record.payload.get("issuer") != self.config.issuer
                or record.payload.get("resource") != self.config.resource
                or type(record.payload.get("params")) is not dict):
            raise AuthorizeError("invalid_request", "Authorization request is unavailable")
        client = await self.get_client(record.payload.get("client_id", ""))
        if client is None:
            raise AuthorizeError("unauthorized_client", "Client is no longer authorized")
        self._consent_scopes(record.payload["params"].get("scopes"), client)
        digest = _digest(browser_secret)
        if record.payload.get("browser_hash") is None:
            changed = {**record.payload, "browser_hash": digest}
            if not await self.store.commit({key: record.revision}, {key: changed}, require_unexpired=frozenset({key})):
                raise AuthorizeError("invalid_request", "Authorization request changed; restart linking")
            return AuthRecord(record.revision + 1, changed)
        if not hmac.compare_digest(record.payload["browser_hash"], digest):
            raise AuthorizeError("access_denied", "Authorization request belongs to another browser")
        return record

    async def decide(self, request_id: str, browser_secret: str, session: str,
                     approved: bool) -> str:
        if type(approved) is not bool:
            raise AuthorizeError("invalid_request", "Explicit consent is required")
        request = await self.bind_request(request_id, browser_secret)
        subject = await self.accounts.verify_session(session) if approved else None
        if approved and subject is None:
            raise AuthorizeError("access_denied", "Sign in to an active Morpheus account")
        request_key = record_key("request", request_id)
        client_key = record_key("client", request.payload["client_id"])
        client_record = await self._client_record(request.payload["client_id"])
        if client_record is None:
            raise AuthorizeError("unauthorized_client", "Client is no longer authorized")
        now = int(time.time())
        expected = {request_key: request.revision, client_key: client_record.revision}
        writes = {request_key: {**request.payload, "decided_at": now, "approved": approved}}
        params = request.payload["params"]
        client = OAuthClientInformationFull.model_validate(client_record.payload["metadata"])
        scopes = self._consent_scopes(params.get("scopes"), client)
        result = {"state": params["state"], "iss": self.config.issuer}
        if approved:
            grant_id = str(uuid4())
            code = "mw_code_" + secrets.token_urlsafe(48)
            grant_key, code_key = record_key("grant", grant_id), record_key("code", code)
            expected.update({grant_key: None, code_key: None})
            writes[grant_key] = _payload(grant_id=grant_id, subject=subject,
                client_id=request.payload["client_id"], issuer=self.config.issuer,
                resource=self.config.resource, scopes=scopes, created_at=now,
                expires_at=now + GRANT_TTL, revoked_at=None)
            writes[code_key] = _payload(grant_id=grant_id, params=params,
                                        expires_at=now + CODE_TTL, consumed_at=None)
            result["code"] = code
        else:
            result["error"] = "access_denied"
        if not await self.store.commit(expected, writes, require_unexpired=frozenset({request_key})):
            raise AuthorizeError("invalid_request", "Consent was already decided or changed")
        return construct_redirect_uri(params["redirect_uri"], **result)

    async def _grant(self, grant_id: str, *, check_account=True) -> AuthRecord | None:
        grant = await self.store.get(record_key("grant", grant_id))
        if (not _fresh(grant) or grant.payload.get("revoked_at") is not None
                or grant.payload.get("issuer") != self.config.issuer
                or grant.payload.get("resource") != self.config.resource
                or grant.payload.get("scopes") not in ([READ_SCOPE], [READ_SCOPE, WRITE_SCOPE])):
            return None
        client = await self.get_client(grant.payload.get("client_id", ""))
        if client is None or not set(grant.payload["scopes"]).issubset((client.scope or "").split()):
            return None
        # Existing grants retain exactly their consented scopes when the write
        # feature is disabled. Write tools are gated separately; read access and
        # revocation keep working. Re-enabling the feature never upgrades a grant.
        if check_account and not await self.accounts.is_active(grant.payload["subject"]):
            return None
        return grant if _fresh(grant) else None

    async def load_authorization_code(self, client, authorization_code):
        if not isinstance(authorization_code, str) or not re.fullmatch(r"mw_code_[A-Za-z0-9_-]{64}", authorization_code):
            return None
        record = await self.store.get(record_key("code", authorization_code))
        if not _fresh(record):
            return None
        grant = await self._grant(record.payload["grant_id"])
        if grant is None or grant.payload["client_id"] != client.client_id:
            return None
        params = record.payload["params"]
        return AuthorizationCode(code=authorization_code, scopes=grant.payload["scopes"],
            expires_at=record.payload["expires_at"], client_id=client.client_id,
            code_challenge=params["code_challenge"], redirect_uri=params["redirect_uri"],
            redirect_uri_provided_explicitly=params["redirect_uri_provided_explicitly"],
            resource=grant.payload["resource"], subject=grant.payload["subject"])

    async def _issue(self, client, prior_kind: str, prior_secret: str, scopes: list[str]) -> OAuthToken:
        prior_key = record_key(prior_kind, prior_secret)
        prior = await self.store.get(prior_key)
        if not _fresh(prior):
            raise TokenError("invalid_grant", "Credential is expired or unavailable")
        grant_id = prior.payload["grant_id"]
        grant_key = record_key("grant", grant_id)
        grant = await self._grant(grant_id)
        if grant is None or grant.payload["client_id"] != client.client_id:
            raise TokenError("invalid_grant", "Grant is unavailable")
        if set(scopes) != set(grant.payload["scopes"]):
            raise TokenError("invalid_scope", "Scope changes require a new consent")
        if prior.payload.get("consumed_at") is not None:
            await self._revoke_grant(grant_id, prior_kind + "_reuse")
            raise TokenError("invalid_grant", "Credential was already consumed; reconnect")
        now = int(time.time())
        access, refresh = "mw_at_" + secrets.token_urlsafe(48), "mw_rt_" + secrets.token_urlsafe(48)
        access_key, refresh_key = record_key("access", access), record_key("refresh", refresh)
        expected = {prior_key: prior.revision, grant_key: grant.revision,
                    access_key: None, refresh_key: None}
        writes = {
            prior_key: {**prior.payload, "consumed_at": now},
            access_key: _payload(grant_id=grant_id, issued_at=now, expires_at=min(now + TOKEN_TTL, grant.payload["expires_at"])),
            refresh_key: _payload(grant_id=grant_id, issued_at=now, expires_at=grant.payload["expires_at"], consumed_at=None),
        }
        if not await self.store.commit(expected, writes, require_unexpired=frozenset({prior_key, grant_key})):
            await self._revoke_grant(grant_id, "concurrent_" + prior_kind + "_reuse")
            raise TokenError("invalid_grant", "Credential changed or was consumed; reconnect")
        return OAuthToken(access_token=access, token_type="Bearer", expires_in=min(TOKEN_TTL, grant.payload["expires_at"]-now),
                          refresh_token=refresh, scope=" ".join(grant.payload["scopes"]))

    async def exchange_authorization_code(self, client, authorization_code):
        if authorization_code.resource != self.config.resource:
            raise TokenError("invalid_target", "Incorrect resource")
        return await self._issue(client, "code", authorization_code.code, authorization_code.scopes)

    async def load_refresh_token(self, client, refresh_token):
        if not isinstance(refresh_token, str) or not re.fullmatch(r"mw_rt_[A-Za-z0-9_-]{64}", refresh_token):
            return None
        record = await self.store.get(record_key("refresh", refresh_token))
        if not _fresh(record):
            return None
        grant = await self._grant(record.payload["grant_id"])
        if grant is None or grant.payload["client_id"] != client.client_id:
            return None
        # Retain consumed credentials so exchange can detect reuse and revoke
        # the family after client authentication, rather than silently ignore it.
        return RefreshToken(token=refresh_token, client_id=client.client_id,
            scopes=grant.payload["scopes"], expires_at=record.payload["expires_at"],
            resource=grant.payload["resource"], subject=grant.payload["subject"])

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        if refresh_token.resource != self.config.resource:
            raise TokenError("invalid_target", "Incorrect resource")
        return await self._issue(client, "refresh", refresh_token.token, scopes)

    async def load_access_token(self, token: str) -> AccessToken | None:
        if not isinstance(token, str) or not re.fullmatch(r"mw_at_[A-Za-z0-9_-]{64}", token):
            return None
        record = await self.store.get(record_key("access", token))
        if not _fresh(record):
            return None
        grant = await self._grant(record.payload["grant_id"])
        if grant is None or not _fresh(record):
            return None
        return AccessToken(token=token, client_id=grant.payload["client_id"],
            subject=grant.payload["subject"], resource=grant.payload["resource"],
            scopes=grant.payload["scopes"], expires_at=record.payload["expires_at"],
            claims={"iss": grant.payload["issuer"], "registered_client": True})

    async def verify_token(self, token: str) -> AccessToken | None:
        return await self.load_access_token(token)

    async def _revoke_grant(self, grant_id: str, reason: str):
        key = record_key("grant", grant_id)
        for _ in range(3):
            grant = await self.store.get(key)
            if grant is None or grant.payload.get("revoked_at") is not None:
                return
            if await self.store.commit({key: grant.revision}, {key: {
                    **grant.payload, "revoked_at": int(time.time()), "revocation_reason": reason}}):
                return
        raise AuthenticationUnavailable("authentication_backend_unavailable")

    async def revoke_token(self, token):
        kind = "access" if isinstance(token, AccessToken) else "refresh"
        record = await self.store.get(record_key(kind, token.token))
        if record:
            await self._revoke_grant(record.payload["grant_id"], "client_revocation")


class HashedClientAuthenticator:
    """SDK handler-compatible client auth without retrievable stored secrets."""

    def __init__(self, provider: MorpheusOAuthProvider):
        self.provider = provider

    async def authenticate_request(self, request):
        form = await request.form()
        client_id = form.get("client_id")
        secret = form.get("client_secret")
        header = request.headers.get("authorization", "")
        method = "client_secret_post" if isinstance(secret, str) and secret else "none"
        if header:
            raise AuthenticationError("Only registered post or public client authentication is supported")
        if not isinstance(client_id, str):
            raise AuthenticationError("Client ID is required")
        record = await self.provider._client_record(client_id)
        if record is None:
            raise AuthenticationError("Unknown client")
        client = OAuthClientInformationFull.model_validate(record.payload["metadata"])
        if client.token_endpoint_auth_method != method:
            raise AuthenticationError("Incorrect registered authentication method")
        if method != "none":
            expected = record.payload.get("secret_hash")
            if (not isinstance(secret, str) or len(secret) > 4096 or not expected
                    or not hmac.compare_digest(expected, _digest(secret))
                    or (client.client_secret_expires_at and client.client_secret_expires_at <= int(time.time()))):
                raise AuthenticationError("Invalid client credential")
        return client
