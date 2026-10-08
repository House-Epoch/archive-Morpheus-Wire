"""Explicit public hosted boundary proof; never authenticates a user or runs providers."""
from __future__ import annotations
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import secrets
from urllib.parse import parse_qs, urlsplit
import httpx

CALLBACK = "https://chatgpt.com/connector_platform_oauth_redirect"

def prove(resource: str, client_file: Path) -> dict:
    parts = urlsplit(resource)
    if parts.scheme != "https" or parts.path != "/mcp" or parts.query or parts.fragment:
        raise ValueError("An exact HTTPS MCP resource is required")
    origin = f"{parts.scheme}://{parts.netloc}"
    reused = client_file.exists()
    with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
        health = client.get(origin + "/healthz")
        assert health.status_code == 200, ("health", health.status_code)
        assert health.json()["service"] == "morpheus-wire-mcp"
        denied = client.post(resource, headers={"Accept": "application/json, text/event-stream"},
                             json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert denied.status_code == 401, ("anonymous_mcp", denied.status_code)
        challenge_header = denied.headers.get("www-authenticate", "")
        assert 'resource_metadata="' in challenge_header, "Missing protected-resource challenge"
        protected = client.get(origin + "/.well-known/oauth-protected-resource/mcp")
        assert protected.status_code == 200, ("protected_metadata", protected.status_code)
        assert protected.json()["resource"] == resource
        assert origin in protected.json()["authorization_servers"]
        metadata = client.get(origin + "/.well-known/oauth-authorization-server")
        assert metadata.status_code == 200, ("issuer_metadata", metadata.status_code)
        issuer = metadata.json()
        assert issuer["issuer"] == origin
        assert issuer["code_challenge_methods_supported"] == ["S256"]
        assert set(issuer["token_endpoint_auth_methods_supported"]) == {"none", "client_secret_post"}
        assert issuer["authorization_response_iss_parameter_supported"] is True
        for key in ("authorization_endpoint", "token_endpoint", "registration_endpoint", "revocation_endpoint"):
            assert issuer[key].startswith(origin + "/"), key
        bad = client.post(issuer["registration_endpoint"], json={
            "client_name": "Morpheus public boundary diagnostic",
            "redirect_uris": ["https://example.invalid/callback"],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"], "token_endpoint_auth_method": "none", "scope": "morpheus:read"})
        assert bad.status_code == 400, ("callback_rejection", bad.status_code)
        if reused:
            saved = json.loads(client_file.read_text(encoding="utf-8"))
            assert saved["resource"] == resource
            client_id = saved["client_id"]
        else:
            registered = client.post(issuer["registration_endpoint"], json={
                "client_name": "Morpheus public boundary diagnostic",
                "redirect_uris": [CALLBACK], "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"], "token_endpoint_auth_method": "none",
                "application_type": "web", "scope": "morpheus:read"})
            assert registered.status_code == 201, ("registration", registered.status_code)
            body = registered.json()
            assert not body.get("client_secret"), "Unexpected credential"
            client_id = body["client_id"]
            client_file.write_text(json.dumps({"resource": resource, "client_id": client_id}) + "\n", encoding="utf-8")
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        params = {"client_id": client_id, "redirect_uri": CALLBACK, "response_type": "code",
                  "scope": "morpheus:read", "state": state, "resource": resource,
                  "code_challenge_method": "S256", "code_challenge": challenge}
        wrong = client.get(issuer["authorization_endpoint"], params={**params, "resource": "https://example.invalid/mcp"})
        assert wrong.status_code in (400, 303), ("resource_rejection", wrong.status_code)
        if wrong.status_code == 303:
            error_query = parse_qs(urlsplit(wrong.headers["location"]).query)
            assert error_query["error"] == ["invalid_target"] and error_query["iss"] == [origin]
        authorized = client.get(issuer["authorization_endpoint"], params=params)
        assert authorized.status_code in (302, 303, 307), ("authorize", authorized.status_code)
        consent_url = authorized.headers["location"]
        assert consent_url.startswith(origin + "/oauth/consent?")
        request_id = parse_qs(urlsplit(consent_url).query)["request"][0]
        consent = client.get(consent_url)
        assert consent.status_code == 200, ("consent", consent.status_code)
        assert "Give ChatGPT read access" in consent.text
        assert "frame-ancestors 'none'" in consent.headers["content-security-policy"]
        assert "no-store" in consent.headers["cache-control"]
        cookie = consent.headers.get("set-cookie", "").lower()
        assert "__host-mw_oauth_browser=" in cookie and "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie
        rejected = client.post(origin + "/oauth/consent", headers={"Origin": origin},
                               json={"request": request_id, "approved": True})
        assert rejected.status_code == 400 and rejected.json()["error"] == "access_denied", ("missing_session", rejected.status_code)
        cross_origin = client.post(origin + "/oauth/consent", headers={"Origin": "https://example.invalid"},
                                   json={"request": request_id, "approved": False})
        assert cross_origin.status_code == 403, ("origin_rejection", cross_origin.status_code)
        cancelled = client.post(origin + "/oauth/consent", headers={"Origin": origin},
                                json={"request": request_id, "approved": False})
        assert cancelled.status_code == 200, ("cancel", cancelled.status_code)
        callback = urlsplit(cancelled.json()["redirect_uri"])
        assert f"{callback.scheme}://{callback.netloc}{callback.path}" == CALLBACK
        query = parse_qs(callback.query)
        assert query["error"] == ["access_denied"] and query["state"] == [state] and query["iss"] == [origin]
        assert "code" not in query
        invalid = client.post(issuer["token_endpoint"], data={
            "grant_type": "authorization_code", "client_id": client_id, "code": "invalid-diagnostic-code",
            "code_verifier": verifier, "redirect_uri": CALLBACK, "resource": resource})
        assert invalid.status_code == 400 and invalid.json()["error"] == "invalid_grant", ("invalid_code", invalid.status_code)
    return {"schema_version": 1, "captured_at": datetime.now(timezone.utc).isoformat(),
            "resource": resource, "health": 200, "anonymous_mcp": 401,
            "resource_metadata": 200, "authorization_metadata": 200,
            "durable_public_client_reused": reused, "consent_page": 200,
            "missing_session_rejected": True, "cross_origin_rejected": True,
            "bad_callback_rejected": True, "wrong_resource_rejected": True,
            "denial_state_and_issuer_verified": True, "invalid_code_rejected": True,
            "user_grants_created": 0, "provider_calls": 0, "chatgpt_link_proven": False}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--resource", required=True)
    parser.add_argument("--client-file", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--write-auth-diagnostics", action="store_true", required=True)
    args = parser.parse_args()
    report = prove(args.resource, args.client_file)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
