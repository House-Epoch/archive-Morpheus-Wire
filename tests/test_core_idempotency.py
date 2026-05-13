from __future__ import annotations

from core.idempotency import (
    IDEMPOTENT_METHODS,
    IdempotencyASGIMiddleware,
    IdempotencyMiddleware,
    _hash_cache_key,
)


def test_idempotency_core_exports_gateway_middleware_alias() -> None:
    assert IdempotencyMiddleware is IdempotencyASGIMiddleware
    assert "POST" in IDEMPOTENT_METHODS


def test_idempotency_cache_key_is_stable() -> None:
    assert _hash_cache_key("post", "/runtime/project-a/path", "key-a") == _hash_cache_key(
        "POST",
        "/runtime/project-a/path",
        "key-a",
    )
