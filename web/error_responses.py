"""RFC 7807 Problem Details error handlers for the web gateway.

Registers exception handlers on the FastAPI ``app`` so that all error
responses use a consistent ``application/problem+json`` shape::

    {
        "type": "https://morpheuswire.io/errors/<slug>",
        "title": "<short human summary>",
        "status": <http-status>,
        "detail": "<optional longer explanation>",
        "instance": "<request URL>",
        "correlation_id": "<X-Correlation-Id if present>"
    }

Usage in web_gateway.py::

    from web.error_responses import install_error_handlers
    install_error_handlers(app)
"""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("error_responses")

_STATUS_TITLES: dict[int, str] = {
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    413: "Payload Too Large",
    422: "Unprocessable Entity",
    429: "Too Many Requests",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
    504: "Gateway Timeout",
}


def _slug(status: int) -> str:
    return _STATUS_TITLES.get(status, "error").lower().replace(" ", "-")


def _correlation_id(request: Request) -> str | None:
    try:
        from pipeline.graph.api import current_correlation_id

        cid = current_correlation_id()
        if cid:
            return str(cid)
    except Exception:  # noqa: bare-except-ok
        pass
    # Minimal gateway apps and requests outside a graph execution have no
    # context-local id. Preserve the caller's correlation id in that case so
    # Problem Details remain traceable at every HTTP seam.
    return request.headers.get("x-correlation-id")


def _build_problem(
    status: int,
    detail: str | None,
    request: Request,
    *,
    extras: dict[str, Any] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://morpheuswire.io/errors/{_slug(status)}",
        "title": _STATUS_TITLES.get(status, "Error"),
        "status": status,
    }
    if detail:
        body["detail"] = detail
    body["instance"] = str(request.url)
    cid = _correlation_id(request)
    if cid:
        body["correlation_id"] = cid
    if extras:
        # RFC 7807 explicitly permits extension members. Keep them typed so a
        # client can branch on ``code``/``action``/revision evidence instead of
        # parsing backend prose, but do not let an exception override the
        # response's authoritative status or request instance.
        body.update(
            {
                key: value
                for key, value in extras.items()
                if key not in {"status", "instance"} and value is not None
            }
        )
    return JSONResponse(
        status_code=status,
        content=body,
        headers={"Content-Type": "application/problem+json"},
    )


async def _http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict):
        structured = dict(exc.detail)
        raw_detail = structured.pop("detail", None)
        raw_message = structured.pop("message", None)
        detail = next(
            (
                value.strip()
                for value in (raw_detail, raw_message, structured.get("reason"))
                if isinstance(value, str) and value.strip()
            ),
            None,
        )
        code = structured.get("code") or structured.get("error")
        if isinstance(code, str) and code.strip():
            normalized = re.sub(r"[^a-z0-9_-]+", "-", code.strip().lower()).strip("-")
            structured["code"] = normalized or _slug(exc.status_code)
            structured.setdefault(
                "type", f"https://morpheuswire.io/errors/{structured['code']}"
            )
        return _build_problem(exc.status_code, detail, request, extras=structured)
    detail = exc.detail.strip() if isinstance(exc.detail, str) and exc.detail.strip() else None
    return _build_problem(exc.status_code, detail, request)


async def _validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    summary = "; ".join(
        f"{'.'.join(str(l) for l in e.get('loc', []))}: {e.get('msg', '')}"
        for e in errors[:5]
    )
    return _build_problem(
        422,
        summary,
        request,
        extras={
            "code": "request_validation_failed",
            "action": "edit_request",
            "retryable": False,
            "validation_errors": errors[:10],
        },
    )


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_exception url=%s", request.url)
    return _build_problem(500, "An unexpected error occurred.", request)


def install_error_handlers(app: FastAPI) -> None:
    """Register RFC 7807 error handlers on the given FastAPI app."""
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)
