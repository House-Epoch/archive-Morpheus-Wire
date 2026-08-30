"""ULID generation helpers.

ULIDs are sortable 26-character identifiers made from a 48-bit timestamp
and 80 bits of randomness. This implementation avoids adding a runtime
dependency for project creation.
"""

from __future__ import annotations

import os
import hashlib
import time

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ULID_LENGTH = 26


def new_ulid() -> str:
    """Return a new uppercase Crockford-base32 ULID string."""
    timestamp_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    randomness = int.from_bytes(os.urandom(10), "big")
    value = (timestamp_ms << 80) | randomness
    chars = []
    for index in range(_ULID_LENGTH):
        shift = 5 * (_ULID_LENGTH - index - 1)
        chars.append(_CROCKFORD[(value >> shift) & 31])
    return "".join(chars)


def deterministic_ulid(seed: str) -> str:
    """Return a stable ULID-shaped identifier for an idempotent operation."""
    value = int.from_bytes(hashlib.sha256(seed.encode("utf-8")).digest()[:16], "big")
    chars = []
    for index in range(_ULID_LENGTH):
        shift = 5 * (_ULID_LENGTH - index - 1)
        chars.append(_CROCKFORD[(value >> shift) & 31])
    return "".join(chars)
