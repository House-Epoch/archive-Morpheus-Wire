"""
Request logging middleware for Project Greenlight.

Logs all API requests to the request_logs table via admin client.
Extracts user info from JWT without full verification (auth handles that).
"""

import base64
import json
import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware that logs each API request to the request_logs table."""

    async def dispatch(self, request: Request, call_next):
        start_time = time.time()

        response: Response | None = None
        error_detail = ""

        try:
            response = await call_next(request)
        except Exception as e:
            error_detail = str(e)[:500]
            raise
        finally:
            duration_ms = int((time.time() - start_time) * 1000)

            path = request.url.path
            # Only log /api/ requests, skip health checks and root
            if path.startswith("/api/") and "/health" not in path:
                try:
                    # Extract user info from JWT if present
                    user_id = None
                    user_email = ""
                    auth_header = request.headers.get("authorization", "")
                    if auth_header.startswith("Bearer "):
                        token = auth_header[7:]
                        try:
                            payload = token.split(".")[1]
                            # Add padding for base64
                            payload += "=" * (4 - len(payload) % 4)
                            decoded = json.loads(base64.urlsafe_b64decode(payload))
                            user_id = decoded.get("sub")
                            user_email = decoded.get("email", "")
                        except Exception:
                            pass

                    # Lazy import to avoid circular imports at module load
                    from greenlight.core.supabase_client import get_admin_client

                    client = get_admin_client()
                    client.table("request_logs").insert({
                        "method": request.method,
                        "path": path,
                        "status_code": response.status_code if response else 500,
                        "duration_ms": duration_ms,
                        "user_id": user_id,
                        "user_email": user_email,
                        "ip_address": request.client.host if request.client else "",
                        "user_agent": request.headers.get("user-agent", "")[:200],
                        "error_detail": error_detail,
                    }).execute()
                except Exception as log_err:
                    # Never let logging break the request
                    logger.debug(f"Request logging failed: {log_err}")

        return response
