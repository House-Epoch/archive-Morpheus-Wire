from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

CacheEntry = tuple[float, str, dict[str, Any]]


def resolve_workspace_snapshot(
    *,
    project_id: str,
    project_dir: Path,
    cache: dict[str | None, CacheEntry],
    max_size: int,
    ttl_seconds: float,
    cache_key_fn: Callable[[Path], str | None],
    signature_fn: Callable[[Path], str],
    build_fn: Callable[[str, Path], dict[str, Any]],
    log_warning: Callable[[str, str, Exception], None],
    now_fn: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    try:
        cache_key = cache_key_fn(project_dir)
        signature = signature_fn(project_dir)
        cached = cache.get(cache_key)
        now = now_fn()
        if cached is not None:
            cached_at, cached_signature, snapshot = cached
            if cached_signature == signature and (now - cached_at) < ttl_seconds:
                return snapshot
            if cached_signature == signature:
                cache[cache_key] = (now, cached_signature, snapshot)
                return snapshot
    except Exception as exc:
        log_warning("lookup", project_id, exc)
        now = now_fn()
        cache_key = None
        signature = ""

    snapshot = build_fn(project_id, project_dir)

    if cache_key is not None:
        try:
            cache[cache_key] = (now, signature, snapshot)
            if len(cache) > max_size:
                oldest = sorted(cache, key=lambda k: cache[k][0])
                for key in oldest[: len(cache) - max_size]:
                    cache.pop(key, None)
        except Exception as exc:
            log_warning("store", project_id, exc)

    return snapshot
