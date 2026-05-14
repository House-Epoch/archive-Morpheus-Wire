"""Lightweight in-memory TTL cache for Supabase REST reads.

Reduces redundant round-trips to Supabase for data that changes
infrequently (access grants, viewer metadata, project listings).
Process-local; safe for single-replica Railway deployments.

Usage::

    from persistence.supabase_cache import cached_select, invalidate_table

    rows = await cached_select("access_grants", params, ttl=30)
    invalidate_table("access_grants")  # after a write
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

logger = logging.getLogger("supabase_cache")

_DEFAULT_TTL = 30  # seconds
_MAX_ENTRIES = 500


class _Entry:
    __slots__ = ("table", "expires_at", "rows")

    def __init__(self, table: str, expires_at: float, rows: list[dict[str, Any]]) -> None:
        self.table = table
        self.expires_at = expires_at
        self.rows = rows


_cache: dict[str, _Entry] = {}


def _cache_key(table: str, params: dict[str, str]) -> str:
    return f"{table}:{json.dumps(sorted(params.items()))}"


def _prune() -> None:
    if len(_cache) <= _MAX_ENTRIES:
        return
    now = time.monotonic()
    expired = [k for k, e in _cache.items() if e.expires_at <= now]
    for k in expired:
        del _cache[k]
    if len(_cache) > _MAX_ENTRIES:
        oldest = sorted(_cache.items(), key=lambda kv: kv[1].expires_at)
        for k, _ in oldest[: len(_cache) - _MAX_ENTRIES]:
            del _cache[k]


def get_cached(table: str, params: dict[str, str]) -> list[dict[str, Any]] | None:
    """Return cached result or None if miss/expired."""
    key = _cache_key(table, params)
    entry = _cache.get(key)
    if entry is None:
        return None
    if time.monotonic() > entry.expires_at:
        del _cache[key]
        return None
    return entry.rows


def put_cached(
    table: str,
    params: dict[str, str],
    rows: list[dict[str, Any]],
    ttl: float = _DEFAULT_TTL,
) -> None:
    """Store a result in the cache."""
    _prune()
    key = _cache_key(table, params)
    _cache[key] = _Entry(table, time.monotonic() + ttl, rows)


def invalidate_table(table: str) -> None:
    """Evict all cached entries for a given table."""
    keys = [k for k, e in _cache.items() if e.table == table]
    for k in keys:
        del _cache[k]


def invalidate_all() -> None:
    """Clear the entire cache."""
    _cache.clear()
