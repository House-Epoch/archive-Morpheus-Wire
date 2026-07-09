"""Stable id minting for O2 census proposals (never re-mint downstream)."""

from __future__ import annotations

import re


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(name: str, *, max_len: int = 48) -> str:
    raw = (name or "").strip().lower()
    raw = raw.replace("'", "")
    slug = _SLUG_RE.sub("_", raw).strip("_")
    if not slug:
        slug = "unknown"
    return slug[:max_len]


def mint_id(kind: str, display_name: str, *, used: set[str] | None = None) -> str:
    """Mint ``cast_<slug>`` / ``loc_<slug>`` / ``prop_<slug>`` with collision suffix."""
    prefix = {
        "cast": "cast_",
        "character": "cast_",
        "location": "loc_",
        "loc": "loc_",
        "prop": "prop_",
    }.get((kind or "").strip().lower(), "ent_")
    base = prefix + slugify(display_name)
    if used is None:
        return base
    candidate = base
    n = 2
    while candidate in used:
        candidate = f"{base}_{n}"
        n += 1
    used.add(candidate)
    return candidate
