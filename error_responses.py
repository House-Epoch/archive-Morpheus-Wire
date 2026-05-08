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

    from error_responses import install_error_handlers
    install_error_handlers(app)
"""

from __future__ import annotations

import logging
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
        from graph.api import current_correlation_id
        cid = current_correlation_id()
        return str(cid) if cid else None
    except Exception:  # noqa: bare-except-ok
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
        body.update(extras)
    return JSONResponse(
        status_code=status,
        content=body,
        headers={"Content-Type": "application/problem+json"},
    )


async def _http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail) if exc.detail else None
    if exc.status_code >= 500:
        cid = _correlation_id(request)
        logger.error(
            "gateway_http_exception_5xx status=%d path=%s method=%s cid=%s",
            exc.status_code,
            request.url.path,
            request.method,
            cid or "-",
        )
    resp = _build_problem(exc.status_code, detail, request)
    if exc.headers:
        for key, value in exc.headers.items():
            resp.headers.append(key, value)
    return resp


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
        extras={"validation_errors": errors[:10]},
    )


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    cid = _correlation_id(request)
    error_type = type(exc).__name__
    # ClientDisconnect is benign — the browser closed the connection before
    # the server finished responding. Log at WARNING to avoid noise.
    is_client_disconnect = error_type in (
        "ClientDisconnect", "ConnectionResetError", "BrokenPipeError",
    )
    log_fn = logger.warning if is_client_disconnect else logger.exception
    log_fn(
        "gateway_unhandled_exception path=%s method=%s error_type=%s cid=%s",
        request.url.path,
        request.method,
        error_type,
        cid or "-",
    )
    return _build_problem(500, "An unexpected error occurred.", request)


def install_error_handlers(app: FastAPI) -> None:
    """Register RFC 7807 error handlers on the given FastAPI app."""
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)
