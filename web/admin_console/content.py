"""Content and invite serializers for Admin Console routes."""

from __future__ import annotations

import hashlib
import re as _re_module
import secrets
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

from fastapi import HTTPException, Request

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


def _serialize_news_more_post(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "eyebrow": row.get("eyebrow") or "Update",
        "summary": row.get("summary") or "",
        "body_html": row.get("body_html") or "",
        "code_block": row.get("code_block") or "",
        "code_language": row.get("code_language") or "html",
        "status": row.get("status") or "draft",
        "featured": bool(row.get("featured")),
        "sort_order": int(row.get("sort_order") or 100),
        "published_at": row.get("published_at"),
        "created_by_email": row.get("created_by_email"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def _news_more_payload_from_body(body: dict[str, Any], viewer: dict[str, Any]) -> dict[str, Any]:
    title = _plain_text(body.get("title"), max_length=180)
    if not title:
        raise HTTPException(status_code=400, detail="title_required")

    status = _plain_text(body.get("status") or "published", max_length=20).lower()
    if status not in {"draft", "published"}:
        raise HTTPException(status_code=400, detail="invalid_status")

    raw_sort_order = body.get("sort_order", body.get("sortOrder", 100))
    try:
        sort_order = int(raw_sort_order)
    except (TypeError, ValueError):
        sort_order = 100

    code_language = _plain_text(
        body.get("code_language") or body.get("codeLanguage") or "html",
        max_length=40,
    ).lower() or "html"
    body_html = _sanitize_embedded_html(body.get("body_html") or body.get("bodyHtml"))
    raw_code_block = body.get("code_block") if "code_block" in body else body.get("codeBlock")
    code_block = (
        _sanitize_embedded_html(raw_code_block, max_length=24000)
        if code_language in {"html", "svg"}
        else _plain_text(raw_code_block, max_length=24000)
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "title": title,
        "eyebrow": _plain_text(body.get("eyebrow") or "Update", max_length=80) or "Update",
        "summary": _plain_text(body.get("summary"), max_length=800),
        "body_html": body_html,
        "code_block": code_block,
        "code_language": code_language,
        "status": status,
        "featured": bool(body.get("featured")),
        "sort_order": sort_order,
        "published_at": now_iso if status == "published" else None,
        "created_by_user_id": viewer.get("user_id") or None,
        "created_by_email": viewer.get("email") or None,
    }

