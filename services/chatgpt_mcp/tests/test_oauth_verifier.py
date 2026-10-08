"""Independent OAuth verifier checks; no shared recall-interface dependency."""
import httpx
import pytest
from morpheus_chatgpt.auth import AuthenticationUnavailable, OAuthTokenVerifier
from conftest import CONFIG, OWNER, CLIENT

async def test_valid_jwt_verifies_signature_and_principal(signing):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [signing.public]}))) as http:
        access = await OAuthTokenVerifier(CONFIG, http).verify_token(signing.token())
    assert access.subject == OWNER
    assert access.resource == CONFIG.resource
    assert access.client_id == CLIENT


@pytest.mark.parametrize("changes", [
    {"aud": "authenticated"}, {"aud": "https://elsewhere.example/mcp"},
    {"iss": "https://attacker.example"}, {"exp": 1}, {"nbf": 9999999999},
    {"client_id": "not_registered"}, {"role": "service_role"}, {"scope": ""},
    {"sub": "not-a-user-id"}, {"sub": "../../someone"},
])
async def test_wrong_claims_fail_closed(signing, changes):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [signing.public]}))) as http:
        assert await OAuthTokenVerifier(CONFIG, http).verify_token(signing.token(**changes)) is None


@pytest.mark.parametrize("claim", ["client_id", "exp", "iat", "sub", "aud", "iss"])
async def test_missing_access_claims_fail_closed(signing, claim):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [signing.public]}))) as http:
        assert await OAuthTokenVerifier(CONFIG, http).verify_token(signing.token(remove=[claim])) is None


@pytest.mark.parametrize("token", ["service-role-key", "sb_secret_test", "", "a" * 17000, "not.a.jwt"])
async def test_no_api_key_or_oversized_token_fallback(token):
    async with httpx.AsyncClient() as http:
        assert await OAuthTokenVerifier(CONFIG, http).verify_token(token) is None


async def test_issuer_outage_is_not_invalid_credentials(signing):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as http:
        with pytest.raises(AuthenticationUnavailable):
            await OAuthTokenVerifier(CONFIG, http).verify_token(signing.token())
