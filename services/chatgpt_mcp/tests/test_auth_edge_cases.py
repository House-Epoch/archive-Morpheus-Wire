"""Adversarial token shapes and signature-integrity regression checks."""
import base64
import json
import time
import httpx
import pytest
from conftest import CONFIG
from morpheus_chatgpt.auth import OAuthTokenVerifier


def encode(value):
    return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()


@pytest.mark.parametrize("algorithm", [["RS256"], {"value": "RS256"}, 7, True, None])
async def test_malformed_algorithm_is_denied_without_discovery(algorithm):
    calls = []
    def unexpected(request):
        calls.append(request)
        raise AssertionError("Invalid token must not trigger discovery")
    token = encode({"alg": algorithm, "kid": "fixture"}) + "." + encode({}) + ".AA"
    async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected)) as http:
        assert await OAuthTokenVerifier(CONFIG, http).verify_token(token) is None
    assert calls == []


async def test_changed_signed_payload_cannot_impersonate_another_account(signing):
    header, payload, signature = signing.token().split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    claims["sub"] = "00000000-0000-4000-8000-000000000002"
    changed = header + "." + encode(claims) + "." + signature
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [signing.public]}))) as http:
        assert await OAuthTokenVerifier(CONFIG, http).verify_token(changed) is None


async def test_ambiguous_signing_key_id_is_denied(signing):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [signing.public, signing.public]}))) as http:
        assert await OAuthTokenVerifier(CONFIG, http).verify_token(signing.token()) is None


@pytest.mark.parametrize("changes", [
    {"aud": [CONFIG.resource]}, {"client_id": ["not-a-string"]},
    {"exp": int(time.time()) + 7200},
])
async def test_noncanonical_access_claims_are_denied(signing, changes):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [signing.public]}))) as http:
        assert await OAuthTokenVerifier(CONFIG, http).verify_token(signing.token(**changes)) is None
