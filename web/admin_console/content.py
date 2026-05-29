"""Content and invite serializers for Admin Console routes."""

from __future__ import annotations

import hashlib
import re as _re_module
import secrets
from typing import Any
from urllib.parse import urlencode

from fastapi import Request

from web.admin_console.state import _TRIAL_INVITE_TOKEN_PREFIX


def _sanitize_embedded_html(value: Any, *, max_length: int = 20000) -> str:
    """Allow authored HTML/CSS while blocking executable script entrypoints."""
    text = str(value or "")[:max_length]
    text = _re_module.sub(r"(?is)<\s*script\b[^>]*>.*?<\s*/\s*script\s*>", "", text)
    text = _re_module.sub(r"(?is)<\s*iframe\b[^>]*>.*?<\s*/\s*iframe\s*>", "", text)
    text = _re_module.sub(r"(?i)\s+on[a-z]+\s*=\s*(['\"]).*?\1", "", text)
    text = _re_module.sub(r"(?i)\s+on[a-z]+\s*=\s*[^\s>]+", "", text)
    text = _re_module.sub(r"(?i)javascript\s*:", "", text)
    return text.strip()


def _plain_text(value: Any, *, max_length: int = 4000) -> str:
    return str(value or "").strip()[:max_length]


def _new_trial_invite_token() -> str:
    return f"{_TRIAL_INVITE_TOKEN_PREFIX}{secrets.token_urlsafe(24)}"


def _hash_trial_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _request_origin(request: Request) -> str:
    forwarded_proto = request.headers.get("x-forwarded-proto")
    forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if forwarded_host:
        proto = (forwarded_proto or request.url.scheme or "https").split(",")[0].strip()
        host = forwarded_host.split(",")[0].strip()
        return f"{proto}://{host}".rstrip("/")
    return str(request.base_url).rstrip("/")


def _trial_invite_url(request: Request, *, email: str, token: str) -> str:
    return f"{_request_origin(request)}/?{urlencode({'trial_invite': token, 'email': email})}"

