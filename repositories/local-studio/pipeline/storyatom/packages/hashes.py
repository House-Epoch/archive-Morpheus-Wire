"""Deterministic hashes for package items and resolved reference bindings."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_dumps(value: Any) -> str:
    """Stable JSON for hashing. Sort keys; do not pretty-print."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def package_hash(package: dict[str, Any]) -> str:
    """Hash the authored package item exactly as Story Atom emitted it."""
    if not isinstance(package, dict):
        raise TypeError("package hash requires a package object")
    return digest_text(canonical_dumps(package))


def derived_handoff_revision(
    *,
    format: str,
    scope: str,
    packages: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    gaps: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
) -> str:
    """Stable ``sha256:`` identity of one handoff's exact bytes.

    Used when Story Atom emitted packages but no ``authoring_revision``. This
    is a fingerprint of the packaged contract, not a creative repair.
    """
    digest = digest_text(
        canonical_dumps(
            {
                "format": str(format or ""),
                "scope": str(scope or ""),
                "packages": list(packages),
                "gaps": list(gaps),
            }
        )
    )
    return f"sha256:{digest}"


def reference_binding_hash(resolved: dict[str, Any]) -> str:
    """Hash only the resolved dependency set (ids + artifact pointers/digests).

    Missing requirements are a readiness state, not part of a successful
    binding hash. The hash therefore moves if and only if the actual resolved
    artifacts or their identities change.
    """
    if not isinstance(resolved, dict):
        raise TypeError("reference binding hash requires a mapping")
    return digest_text(canonical_dumps(resolved))
