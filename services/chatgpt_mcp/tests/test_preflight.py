import httpx
import pytest
from morpheus_chatgpt.preflight import inspect_public_oauth, discovery_url

ISSUER = "https://issuer.example/auth/v1"
JWKS = ISSUER + "/.well-known/jwks.json"
RESOURCE = "https://mcp.example/mcp"
BASE = {"issuer": ISSUER, "authorization_endpoint": ISSUER + "/oauth/authorize",
        "token_endpoint": ISSUER + "/oauth/token", "jwks_uri": JWKS,
        "code_challenge_methods_supported": ["S256"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "scopes_supported": ["morpheus:read"]}
KEYS = {"keys": [{"kid": "test-key", "alg": "ES256", "use": "sig"}]}


def handler(metadata, *, status=200, keys=KEYS):
    def dispatch(request):
        if str(request.url) == JWKS:
            return httpx.Response(200, json=keys)
        if request.url.host == "mcp.example":
            return httpx.Response(200, json={"resource": RESOURCE, "authorization_servers": [ISSUER]})
        return httpx.Response(status, json=metadata)
    return dispatch


async def test_discovery_readiness_does_not_claim_real_account_link():
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler(BASE))) as client:
        result = await inspect_public_oauth(client, issuer=ISSUER, jwks_url=JWKS, resource=RESOURCE)
    assert result["ready_for_link_test"]
    assert not result["authenticated_chatgpt_link_proven"]


async def test_issuer_alone_is_not_a_deployed_mcp():
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler(BASE))) as client:
        result = await inspect_public_oauth(client, issuer=ISSUER, jwks_url=JWKS)
    assert result["issuer_metadata_compatible"]
    assert not result["ready_for_link_test"]


@pytest.mark.parametrize("changes,expected", [
    ({"issuer": "https://other.example"}, "exact_issuer"),
    ({"code_challenge_methods_supported": ["plain"]}, "pkce_s256"),
    ({"scopes_supported": ["openid", "email", "profile", "phone"]}, "required_scopes_supported"),
    ({"token_endpoint": "http://issuer.example/token"}, "token_endpoint"),
    ({"grant_types_supported": ["client_credentials"]}, "authorization_code_grant"),
    ({"jwks_uri": "https://other.example/keys"}, "jwks_uri_matches_configuration"),
])
async def test_incompatible_issuer_blocks_release(changes, expected):
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler({**BASE, **changes}))) as client:
        result = await inspect_public_oauth(client, issuer=ISSUER, jwks_url=JWKS, resource=RESOURCE)
    assert not result["ready_for_link_test"]
    assert any(c["check"] == expected and not c["passed"] for c in result["checks"])


async def test_disabled_supabase_issuer_does_not_expose_private_response_body():
    payload = {"error_code": "feature_disabled", "msg": "PRIVATE_BODY"}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler(payload, status=404))) as client:
        result = await inspect_public_oauth(client, issuer=ISSUER, jwks_url=JWKS)
    assert result["checks"][0]["error"] == "oauth_server_disabled"
    assert "PRIVATE_BODY" not in str(result)
    assert not result["issuer_metadata_compatible"]


async def test_metadata_download_is_bounded():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 300000))) as client:
        result = await inspect_public_oauth(client, issuer=ISSUER, jwks_url=JWKS)
    assert result["checks"][0]["error"] == "metadata_exceeds_limit"


def test_discovery_keeps_issuer_path_and_rejects_query():
    assert discovery_url(ISSUER, "oauth-authorization-server") == "https://issuer.example/.well-known/oauth-authorization-server/auth/v1"
    with pytest.raises(ValueError):
        discovery_url(ISSUER + "?token=not-permitted", "oauth-authorization-server")
