"""Request body size limit middleware for the web gateway.

Rejects HTTP requests whose body exceeds a configurable maximum. Returns
413 Payload Too Large with a JSON body so clients receive a structured
error instead of a connection reset.

The limit is read from MORPHEUSWIRE_MAX_BODY_BYTES (default 10 MiB).
Set to 0 to disable the limit entirely (not recommended in production).
"""

from __future__ import annotations

import os
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

_DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 10 MiB
MAX_BODY_BYTES = int(os.getenv("MORPHEUSWIRE_MAX_BODY_BYTES", str(_DEFAULT_MAX_BYTES)) or 0)


class MaxBodySizeMiddleware:
    """Pure ASGI middleware that enforces a request body size cap.

    Non-HTTP scopes (WebSocket, lifespan) pass through untouched.
    When the accumulated body exceeds ``max_bytes``, the middleware
    short-circuits with a 413 response and stops reading.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or self.max_bytes <= 0:
            await self.app(scope, receive, send)
            return

        total = 0
        rejected = False

        async def limited_receive() -> dict[str, Any]:
            nonlocal total, rejected
            message = await receive()
            if message.get("type") == "http.request":
                body = message.get("body", b"")
                total += len(body)
                if total > self.max_bytes:
                    rejected = True
                    raise _BodyTooLarge(self.max_bytes)
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            response_body = (
                b'{"type":"https://morpheuswire.io/errors/payload-too-large",'
                b'"title":"Payload Too Large",'
                b'"status":413,'
                b'"detail":"Request body exceeds the maximum allowed size of '
                + str(self.max_bytes).encode()
                + b' bytes."}'
            )
            await send({
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/problem+json"),
                    (b"content-length", str(len(response_body)).encode()),
                ],
            })
            await send({
                "type": "http.response.body",
                "body": response_body,
            })


class _BodyTooLarge(Exception):
    """Internal signal — never escapes the middleware."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        super().__init__(f"Body exceeds {max_bytes} bytes")
