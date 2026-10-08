"""Bounded public OAuth discovery, not account authentication or linking.

Run explicitly before deployment/packaging. Never loads checkout credentials.
Metadata compatibility is not proof of token issuance or actual consent.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from morpheus_chatgpt.auth import _https_url
from core.project_recall import READ_SCOPE

MAX_METADATA_BYTES = 256 * 1024


async def _metadata(client: httpx.AsyncClient, url: str) -> tuple[dict, int, str | None]:
    try:
        async with client.stream("GET", url, timeout=10, follow_redirects=False) as response:
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                if len(raw) + len(chunk) > MAX_METADATA_BYTES:
                    return {}, response.status_code, "metadata_exceeds_limit"
                raw.extend(chunk)
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                return {}, response.status_code, "invalid_metadata_document"
            if response.status_code != 200:
                code = "oauth_server_disabled" if payload.get("error_code") == "feature_disabled" else "metadata_endpoint_unavailable"
                return {}, response.status_code, code
            return payload, response.status_code, None
    except (httpx.HTTPError, ValueError, UnicodeError):
        return {}, 0, "metadata_endpoint_unavailable"


def discovery_url(issuer: str, kind: str) -> str:
    _https_url(issuer)
    parts = urlsplit(issuer)
    return f"{parts.scheme}://{parts.netloc}/.well-known/{kind}{parts.path.rstrip('/')}"


async def inspect_public_oauth(client: httpx.AsyncClient, *, issuer: str, jwks_url: str,
                               scopes: tuple[str, ...] = (READ_SCOPE,), resource: str | None = None) -> dict:
    _https_url(issuer)
    _https_url(jwks_url)
    if not scopes or any(not isinstance(s, str) or not s or any(c.isspace() for c in s) for s in scopes):
        raise ValueError("Explicit nonempty scope names are required")
    if resource is not None:
        _https_url(resource)
        if urlsplit(resource).path != "/mcp":
            raise ValueError("MCP resource must use the /mcp path")
    checks = []

    def check(name: str, passed: bool, **details):
        checks.append({"check": name, "passed": bool(passed), **details})

    metadata, status, error = await _metadata(client, discovery_url(issuer, "oauth-authorization-server"))
    check("issuer_discovery", error is None, http_status=status, error=error)
    if error is None:
        check("exact_issuer", metadata.get("issuer") == issuer)
        for key in ("authorization_endpoint", "token_endpoint"):
            try:
                _https_url(metadata.get(key, ""))
            except (ValueError, TypeError, AttributeError):
                check(key, False)
            else:
                check(key, True)
        check("jwks_uri_matches_configuration", metadata.get("jwks_uri") == jwks_url)
        check("pkce_s256", isinstance(metadata.get("code_challenge_methods_supported"), list)
              and "S256" in metadata["code_challenge_methods_supported"])
        check("authorization_code_grant", isinstance(metadata.get("grant_types_supported"), list)
              and "authorization_code" in metadata["grant_types_supported"])
        supported = metadata.get("scopes_supported")
        check("required_scopes_supported", isinstance(supported, list)
              and all(s in supported for s in scopes), required_scopes=list(scopes))
    keys, status, error = await _metadata(client, jwks_url)
    usable = keys.get("keys")
    check("asymmetric_signing_keys", error is None and isinstance(usable, list)
          and 1 <= len(usable) <= 64 and any(isinstance(k, dict) and k.get("kid")
          and k.get("alg") in {"RS256", "ES256"} and k.get("use", "sig") == "sig" for k in usable),
          http_status=status, error=error)
    issuer_compatible = all(c["passed"] for c in checks)
    if resource is not None:
        protected, status, error = await _metadata(client, discovery_url(resource, "oauth-protected-resource"))
        check("protected_resource_discovery", error is None, http_status=status, error=error)
        if error is None:
            check("exact_resource", protected.get("resource") == resource)
            check("resource_issuer", isinstance(protected.get("authorization_servers"), list)
                  and issuer in protected["authorization_servers"])
    return {"schema_version": 1, "checked_at": datetime.now(timezone.utc).isoformat(),
            "mode": "public_metadata_only", "issuer": issuer, "resource": resource,
            "issuer_metadata_compatible": issuer_compatible,
            "ready_for_link_test": resource is not None and all(c["passed"] for c in checks),
            "authenticated_chatgpt_link_proven": False, "checks": checks}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--jwks-url", required=True)
    parser.add_argument("--scope", action="append")
    parser.add_argument("--resource")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    async def run():
        async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client:
            return await inspect_public_oauth(client, issuer=args.issuer, jwks_url=args.jwks_url,
                                               scopes=tuple(args.scope or [READ_SCOPE]), resource=args.resource)

    result = asyncio.run(run())
    text = json.dumps(result, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as output:
            output.write(text)
    print(text, end="")
    raise SystemExit(0 if result["issuer_metadata_compatible"] else 2)


if __name__ == "__main__":
    main()
