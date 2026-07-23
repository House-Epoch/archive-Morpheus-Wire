"""Security headers middleware for the web gateway.

Adds standard HTTP security headers to every response:
- Content-Security-Policy (CSP)
- Strict-Transport-Security (HSTS)
- X-Content-Type-Options
- X-Frame-Options
- Referrer-Policy
- Permissions-Policy

Header values are configurable via environment variables so operators can
tighten or relax policies without redeploying. Defaults are strict-by-default
and aligned with OWASP 2025 recommendations.
"""

from __future__ import annotations

import os
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send


def _env_or(name: str, default: str) -> str:
    return (os.getenv(name) or "").strip() or default


# Supabase project URL is needed for CSP connect-src so the browser can
# reach the auth/storage APIs. Stripped to origin only.
_SUPABASE_ORIGIN = ""
_raw_sb = (os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL") or "").strip().rstrip("/")
if _raw_sb:
    try:
        from urllib.parse import urlparse
        _parsed = urlparse(_raw_sb)
        _SUPABASE_ORIGIN = f"{_parsed.scheme}://{_parsed.netloc}" if _parsed.scheme and _parsed.netloc else ""
    except Exception:  # noqa: bare-except-ok
        pass

def _build_default_csp(supabase_origin: str) -> str:
    parts = [
        "default-src 'self'",
        # script-src retains 'unsafe-inline' by necessity, not oversight: the
        # served apps/morpheus-studio/index.html carries two REQUIRED inline
        # <script> blocks (the boot-fallback panel and the stale-bundle
        # autoreload). This middleware runs on the gateway, which proxies that
        # HTML from the sidecar rather than serving it locally, and the bundle
        # can differ across a rolling deploy — so neither a build-emitted
        # 'sha256-' hash nor a serve-time nonce can be pinned reliably from
        # here without risking a blank page (the boot-fallback script would be
        # the first thing blocked). Proper fix is to emit the inline-script
        # hashes at frontend build time (or inject a per-response nonce where
        # index.html is served) and drop 'unsafe-inline' then. Operators can
        # tighten this today via the MORPHEUSWIRE_CSP override.
        (
            "script-src 'self' 'unsafe-inline' "
            "https://js.stripe.com https://*.js.stripe.com "
            "https://checkout.stripe.com https://maps.googleapis.com"
        ),
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' data: https://fonts.gstatic.com",
        (
            f"img-src 'self' data: blob: {supabase_origin} "
            "https://*.stripe.com https://*.link.com"
        ).strip(),
        f"media-src 'self' blob: {supabase_origin}".strip(),
        (
            f"connect-src 'self' {supabase_origin} wss://*.supabase.co "
            "https://api.stripe.com https://checkout.stripe.com "
            "https://maps.googleapis.com https://link.com https://*.link.com"
        ).strip(),
        (
            "frame-src https://js.stripe.com https://*.js.stripe.com "
            "https://hooks.stripe.com https://checkout.stripe.com "
            "https://link.com https://*.link.com"
        ),
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ]
    return "; ".join(parts)


_DEFAULT_CSP = _build_default_csp(_SUPABASE_ORIGIN)

# All header values are resolved once at import time (env vars are stable
# for the process lifetime). Override any header by setting the env var to
# an empty string to suppress it entirely.
_HEADERS: list[tuple[bytes, bytes]] = []


def _add(header: str, env_name: str, default: str) -> None:
    value = _env_or(env_name, default)
    if value:
        _HEADERS.append((header.lower().encode(), value.encode()))


_add("content-security-policy", "MORPHEUSWIRE_CSP", _DEFAULT_CSP)
# HSTS on plain-HTTP local dev is useless and can strand browsers that later
# try to force https://localhost when the gateway only listens on http.
_LOCAL_DEV = str(os.getenv("MORPHEUSWIRE_LOCAL_DEV") or "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
_add(
    "strict-transport-security",
    "MORPHEUSWIRE_HSTS",
    "" if _LOCAL_DEV else "max-age=63072000; includeSubDomains",
)
_add("x-content-type-options", "MORPHEUSWIRE_XCTO", "nosniff")
_add("x-frame-options", "MORPHEUSWIRE_XFO", "DENY")
_add("referrer-policy", "MORPHEUSWIRE_REFERRER_POLICY", "strict-origin-when-cross-origin")
_add("permissions-policy", "MORPHEUSWIRE_PERMISSIONS_POLICY", "camera=(), microphone=(), geolocation=()")
_HEADERS.append((b"x-api-version", b"1"))


class SecurityHeadersMiddleware:
    """Pure ASGI middleware that appends security headers to every HTTP response.

    Non-HTTP scopes (WebSocket, lifespan) are passed through untouched.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or not _HEADERS:
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or [])
                headers.extend(_HEADERS)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
