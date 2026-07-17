from __future__ import annotations

import contextvars
import os
from pathlib import Path

from fastapi import Request, WebSocket

from core.project_paths import default_projects_root, resolve_owner_user_id


_request_user_var: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar(
    "morpheuswire_request_user", default={"id": "", "email": ""}
)

# Forwarded-identity headers set by web.proxy.proxy_runtime_http on every
# request it proxies to this sidecar.
_FORWARDED_USER_ID_HEADER = "x-morpheuswire-user-id"
_FORWARDED_USER_EMAIL_HEADER = "x-morpheuswire-user-email"


def resolve_spawn_owner_user_id() -> str:
    """Owner id for this sidecar process.

    Prefer the explicit spawn env var (gateway stamps it). When that is
    blank — the historic Railway failure mode where path-derivation
    stamped "" and later sources refused to overwrite — fall back to the
    on-disk layout from PROJECT_DIR + MORPHEUSWIRE_PROJECTS_ROOT.
    """
    project_dir = str(os.getenv("PROJECT_DIR") or "").strip()
    projects_root = str(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT") or "").strip()
    return resolve_owner_user_id(
        os.getenv("MORPHEUSWIRE_OWNER_USER_ID"),
        project_dir=Path(project_dir) if project_dir else None,
        projects_root=Path(projects_root) if projects_root else default_projects_root(),
    )


# Env-var + layout fallback: gateway sets MORPHEUSWIRE_OWNER_USER_ID on the
# sidecar process at spawn time. Tests may monkeypatch this module attribute.
_SPAWN_OWNER_USER_ID = resolve_spawn_owner_user_id()


def current_request_user_ctx() -> dict[str, str]:
    """Return the authenticated user identity bound to the current request."""
    return dict(_request_user_var.get() or {"id": "", "email": ""})


def current_request_user(request: Request | WebSocket) -> dict[str, str]:
    """Return the authenticated user identity for the current request.

    Resolution order:
      1. Forwarded identity headers from the web gateway
         (`X-Morpheuswire-User-Id` / `X-Morpheuswire-User-Email`).
      2. Spawn owner (env + on-disk layout fallback).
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
    if not user_id:
        # Prefer the module attribute (tests monkeypatch it) but re-resolve
        # when blank so a late env/layout recovery still works.
        user_id = str(_SPAWN_OWNER_USER_ID or "").strip() or resolve_spawn_owner_user_id()
    return {"id": user_id, "email": email}
