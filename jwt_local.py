"""Local JWT validation for Supabase access tokens.

When SUPABASE_JWT_SECRET is set, validates the JWT signature and claims
locally instead of calling Supabase ``/auth/v1/user`` on every request.
This eliminates ~90% of auth egress traffic — the Supabase round-trip
is only needed when local validation fails or when fresh user metadata
is required (e.g. email changes, role updates).

The fallback to remote validation is always available. If local
validation is not configured (no JWT secret) or fails for any reason,
callers should fall through to ``fetch_supabase_user()`` seamlessly.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any

logger = logging.getLogger("jwt_local")

_JWT_SECRET: str = ""
_JWT_ALGORITHMS: list[str] = ["HS256"]
_jwt_module: Any = None


def _ensure_loaded() -> bool:
    """Lazy-load PyJWT and the JWT secret. Returns True when ready."""
    global _JWT_SECRET, _jwt_module
    if _jwt_module is not None and _JWT_SECRET:
        return True
    secret = (os.getenv("SUPABASE_JWT_SECRET") or "").strip()
    if not secret:
        return False
    try:
        import jwt as _jwt
        _jwt_module = _jwt
        _JWT_SECRET = secret
        return True
    except ImportError:
        logger.warning("jwt_local_pyjwt_missing — pip install PyJWT to enable local JWT validation")
        return False


def validate_access_token(access_token: str) -> dict[str, Any] | None:
    """Validate a Supabase access token locally.

    Returns a user-like dict ``{"id": sub, "email": ..., "role": ...}``
    on success, or ``None`` if local validation is unavailable or the
    token is invalid/expired.

    This function never raises — all failures return None so the caller
    can fall through to the remote Supabase check.
    """
    if not access_token or not _ensure_loaded():
        return None
    jwt = _jwt_module
    try:
        payload = jwt.decode(
            access_token,
            _JWT_SECRET,
            algorithms=_JWT_ALGORITHMS,
            options={
                "require": ["sub", "exp", "iat"],
                "verify_exp": True,
                "verify_iat": True,
            },
            leeway=30,
        )
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None
    except Exception:
        logger.debug("jwt_local_decode_unexpected_error", exc_info=True)
        return None

    sub = payload.get("sub")
    if not sub:
        return None

    # Build a minimal user dict matching the shape returned by
    # Supabase /auth/v1/user — only the fields the gateway actually
    # reads. Callers that need richer user metadata (e.g. user_metadata,
    # app_metadata) should still round-trip to Supabase.
    email = payload.get("email", "")
    role = payload.get("role", "authenticated")
    return {
        "id": sub,
        "email": email,
        "role": role,
        "aud": payload.get("aud", "authenticated"),
        "_jwt_local": True,
    }
