from __future__ import annotations

import contextvars
import os

from fastapi import Request, WebSocket


_request_user_var: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar(
    "morpheuswire_request_user", default={"id": "", "email": ""}
)

# Forwarded-identity headers set by web.proxy.proxy_runtime_http on every
# request it proxies to this sidecar.
_FORWARDED_USER_ID_HEADER = "x-morpheuswire-user-id"
_FORWARDED_USER_EMAIL_HEADER = "x-morpheuswire-user-email"

# Env-var fallback: the gateway sets MORPHEUSWIRE_OWNER_USER_ID on the sidecar
# process at spawn time. Direct worker invocations and tests can still rely on
# this even when no gateway headers are present.
_SPAWN_OWNER_USER_ID = str(os.getenv("MORPHEUSWIRE_OWNER_USER_ID") or "").strip()


def current_request_user_ctx() -> dict[str, str]:
    """Return the authenticated user identity bound to the current request."""
    return dict(_request_user_var.get() or {"id": "", "email": ""})


def current_request_user(request: Request | WebSocket) -> dict[str, str]:
    """Return the authenticated user identity for the current request.

    Resolution order:
      1. Forwarded identity headers from the web gateway
         (`X-Morpheuswire-User-Id` / `X-Morpheuswire-User-Email`).
      2. `MORPHEUSWIRE_OWNER_USER_ID` env var set at sidecar spawn time.
      3. Empty strings when neither source is available.
    """
    user_id = ""
    email = ""
    try:
        headers = request.headers
    except Exception:
        headers = None
    if headers is not None:
        user_id = str(headers.get(_FORWARDED_USER_ID_HEADER) or "").strip()
        email = str(headers.get(_FORWARDED_USER_EMAIL_HEADER) or "").strip()
    if not user_id and _SPAWN_OWNER_USER_ID:
        user_id = _SPAWN_OWNER_USER_ID
    return {"id": user_id, "email": email}
