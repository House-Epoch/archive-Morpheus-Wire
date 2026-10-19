"""
Request logging middleware for Project Greenlight.

Logs all API requests to the request_logs table via admin client.
Extracts user info from JWT without full verification (auth handles that).

Uses raw ASGI middleware (not BaseHTTPMiddleware) to avoid interfering
with CORSMiddleware and streaming responses.
"""

import asyncio
import base64
import json
import logging
import time

logger = logging.getLogger(__name__)

_log_tasks: set[asyncio.Task] = set()


async def _fire_log(method, path, status_code, duration_ms, user_id, user_email, ip_address, user_agent, error_detail):
    """Insert a request log row in a background thread so the response isn't blocked."""
    try:
        from greenlight.core.supabase_client import get_admin_client
        supabase = get_admin_client()
        await asyncio.to_thread(
            lambda: supabase.table("request_logs").insert({
                "method": method,
                "path": path,
                "status_code": status_code,
                "duration_ms": duration_ms,
                "user_id": user_id,
                "user_email": user_email,
                "ip_address": ip_address,
                "user_agent": user_agent,
                "error_detail": error_detail,
            }).execute()
        )
    except Exception as log_err:
        logger.debug(f"Request logging failed: {log_err}")


def _extract_user_from_headers(headers: list[tuple[bytes, bytes]]) -> tuple[str | None, str]:
    """Extract user_id and email from Authorization header JWT."""
    for key, value in headers:
        if key == b"authorization":
            auth = value.decode("utf-8", errors="ignore")
            if auth.startswith("Bearer "):
                token = auth[7:]
                # NOTE: This decodes the JWT payload for logging purposes only —
                # no signature verification is performed here. Authentication and
                # signature verification are handled by the auth middleware.
                try:
                    parts = token.split(".")
                    if len(parts) != 3:
                        break
                    payload = parts[1]
                    payload += "=" * (4 - len(payload) % 4)
                    decoded = json.loads(base64.urlsafe_b64decode(payload))
                    return decoded.get("sub"), decoded.get("email", "")
                except Exception:
                    # Malformed token — skip logging user info gracefully
                    pass
            break
    return None, ""


class RequestLoggingMiddleware:
    """ASGI middleware that logs each API request to the request_logs table."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "")

        # Skip non-API, health, and OPTIONS (CORS preflight) requests
        if not path.startswith("/api/") or "/health" in path or method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        start_time = time.time()
        status_code = 500
        error_detail = ""

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message.get("status", 500)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as e:
            error_detail = str(e)[:500]
            raise
        finally:
            duration_ms = int((time.time() - start_time) * 1000)
            try:
                headers = scope.get("headers", [])
                user_id, user_email = _extract_user_from_headers(headers)

                # Get client IP
                client = scope.get("client")
                ip_address = client[0] if client else ""

                # Get user agent
                user_agent = ""
                for key, value in headers:
                    if key == b"user-agent":
                        user_agent = value.decode("utf-8", errors="ignore")[:200]
                        break

                # Fire-and-forget: don't block the response on the DB insert
                if len(_log_tasks) > 500:
                    return  # Skip logging under extreme load
                task = asyncio.create_task(_fire_log(
                    method, path, status_code, duration_ms,
                    user_id, user_email, ip_address, user_agent, error_detail,
                ))
                _log_tasks.add(task)
                task.add_done_callback(_log_tasks.discard)
            except Exception as log_err:
                # Never let logging break the request
                logger.debug(f"Request logging failed: {log_err}")
