"""Public (unauthenticated) fetch route for Error Diagnostic Report Links.

The visible token in the URL is the capability — no bearer required — so an
external AI agent can fetch a clean diagnostic report directly. The token is
verified against the stored SHA-256 hash; revoked or expired links return 410.
A lightweight per-IP rate limit guards against scraping/abuse.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from web.admin_console.diagnostics import hash_diagnostic_token, render_diagnostic_markdown
from web.admin_console.postgrest import _pgrest_service_get, _pgrest_write
from web.admin_console.state import logger


def _diagnostics_rpm() -> int:
    try:
        return max(1, int(os.getenv("MORPHEUSWIRE_DIAGNOSTICS_RPM", "30") or 30))
    except (TypeError, ValueError):
        return 30


# Per-IP sliding-window request log. In-process and per-replica (same posture as
# the console snapshot cache) — sufficient for abuse prevention; can move to the
# api_rate_limits table / Redis if stronger guarantees are needed.
_RATE_WINDOW_SECONDS = 60.0
_rate_log: dict[str, deque[float]] = defaultdict(deque)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(request: Request) -> None:
    ip = _client_ip(request)
    now = time.monotonic()
    bucket = _rate_log[ip]
    cutoff = now - _RATE_WINDOW_SECONDS
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= _diagnostics_rpm():
        raise HTTPException(
            status_code=429,
            detail="rate_limited",
            headers={"Retry-After": str(int(_RATE_WINDOW_SECONDS))},
        )
    bucket.append(now)


def _wants_json(request: Request, fmt: str | None) -> bool:
    if fmt:
        return fmt.strip().lower() == "json"
    accept = (request.headers.get("accept") or "").lower()
    return "application/json" in accept and "text/markdown" not in accept


def register_diagnostics_routes(app: FastAPI) -> None:
    @app.get("/diagnostics/errors/{token}")
    async def fetch_diagnostic_report(token: str, request: Request, format: str | None = None):
        _enforce_rate_limit(request)

        rows = await _pgrest_service_get(
            "morpheuswire_error_diagnostic_reports",
            params={"token_hash": f"eq.{hash_diagnostic_token(token)}", "limit": "1"},
        )
        if not rows:
            raise HTTPException(status_code=404, detail="diagnostic_report_not_found")
        report = rows[0]

        if report.get("status") == "revoked":
            raise HTTPException(status_code=410, detail="diagnostic_report_revoked")

        expires_at = report.get("expires_at")
        if expires_at:
            try:
                expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                if expiry.tzinfo is None:
                    expiry = expiry.replace(tzinfo=timezone.utc)
                if expiry < datetime.now(timezone.utc):
                    raise HTTPException(status_code=410, detail="diagnostic_report_expired")
            except ValueError:
                pass

        # Only count a view once the link has passed status/expiry/rate checks.
        try:
            await _pgrest_write(
                "PATCH",
                "morpheuswire_error_diagnostic_reports",
                body={"view_count": int(report.get("view_count") or 0) + 1},
                params={"id": f"eq.{report.get('id')}"},
                prefer="return=minimal",
            )
        except HTTPException:
            logger.warning("diagnostic_view_count_bump_failed report_id=%s", report.get("id"))

        if _wants_json(request, format):
            context = report.get("context")
            return JSONResponse(context if isinstance(context, dict) else {})

        markdown = render_diagnostic_markdown(report)
        return Response(content=markdown, media_type="text/markdown; charset=utf-8")
