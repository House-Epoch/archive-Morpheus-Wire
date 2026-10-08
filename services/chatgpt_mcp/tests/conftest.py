from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"
for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_ANON_KEY", "XAI_API_KEY", "REPLICATE_API_TOKEN", "STRIPE_SECRET_KEY"):
    os.environ.pop(name, None)

from morpheus_chatgpt.auth import OAuthConfiguration

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
CLIENT = "registered-chatgpt"
CONFIG = OAuthConfiguration("https://identity.example/auth/v1", "https://mcp.example/mcp",
                            "https://identity.example/auth/v1/.well-known/jwks.json", frozenset({CLIENT}))


@pytest.fixture(autouse=True)
def no_external_http(monkeypatch):
    async def blocked(*_args, **_kwargs):
        raise AssertionError("External HTTP is disabled in the MCP contract suite")
    def blocked_sync(*_args, **_kwargs):
        raise AssertionError("External HTTP is disabled in the MCP contract suite")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked_sync)
    import httpx2
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", blocked)
    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", blocked_sync)


@pytest.fixture(scope="session")
def signing():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public.update(kid="test-key", use="sig", alg="RS256")
    def token(*, remove=(), **changes):
        now = int(time.time())
        claims = {"iss": CONFIG.issuer, "aud": CONFIG.resource, "sub": OWNER,
                  "client_id": CLIENT, "role": "authenticated", "scope": "morpheus:read",
                  "iat": now - 1, "exp": now + 600}
        claims.update(changes)
        for name in remove:
            claims.pop(name, None)
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})
    return SimpleNamespace(key=key, public=public, token=token)
