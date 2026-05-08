"""PII redaction for structured log payloads.

Scans string values in log dicts and replaces detected PII patterns with
masked placeholders.  Designed to run inline in the log pipeline (fast,
no allocations on clean payloads).

Supported patterns:
- Email addresses  → ``[EMAIL]``
- Credit card numbers (13-19 digit Luhn-shaped) → ``[CC]``
- US phone numbers  → ``[PHONE]``
- US SSN patterns   → ``[SSN]``
- JWT / bearer tokens → ``[TOKEN]``
- IP addresses (v4) → anonymised to /24 (last octet zeroed)

The redactor is conservative: it only masks values that match strong
patterns. Field-name hinting (``email``, ``password``, ``token``,
``secret``, ``ssn``, ``credit_card``) forces full masking regardless of
content.
"""

from __future__ import annotations

import re
from typing import Any

# Field names whose values are always fully masked, regardless of content.
_SENSITIVE_FIELD_NAMES = frozenset({
    "password", "passwd", "secret", "token", "access_token", "refresh_token",
    "api_key", "apikey", "authorization", "credit_card", "cc_number",
    "ssn", "social_security", "card_number",
})

# Field names whose values are masked as email specifically.
_EMAIL_FIELD_NAMES = frozenset({"email", "user_email", "owner_email", "requester_email"})

_EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
)
_PHONE_RE = re.compile(
    r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b",
)
_SSN_RE = re.compile(
    r"\b\d{3}[-.\s]?\d{2}[-.\s]?\d{4}\b",
)
_CC_RE = re.compile(
    r"\b(?:\d[ -]?){13,19}\b",
)
_JWT_RE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b",
)
_IPV4_RE = re.compile(
    r"\b(\d{1,3}\.\d{1,3}\.\d{1,3})\.\d{1,3}\b",
)
_BEARER_RE = re.compile(
    r"(?i)\bBearer\s+\S{20,}\b",
)


def _redact_string(value: str) -> str:
    """Apply all pattern-based redactions to a single string."""
    value = _JWT_RE.sub("[TOKEN]", value)
    value = _BEARER_RE.sub("Bearer [TOKEN]", value)
    value = _EMAIL_RE.sub("[EMAIL]", value)
    value = _SSN_RE.sub("[SSN]", value)
    value = _CC_RE.sub("[CC]", value)
    value = _PHONE_RE.sub("[PHONE]", value)
    value = _IPV4_RE.sub(r"\1.0", value)
    return value


def redact_payload(payload: dict[str, Any], *, depth: int = 0) -> dict[str, Any]:
    """Return a copy of *payload* with PII patterns masked.

    Recurses into nested dicts up to 5 levels deep.  Lists of strings
    are redacted element-wise; other iterables are left as-is.
    """
    if depth > 5:
        return payload

    result: dict[str, Any] = {}
    for key, value in payload.items():
        lower_key = str(key).lower().strip()

        if lower_key in _SENSITIVE_FIELD_NAMES:
            result[key] = "[REDACTED]"
        elif lower_key in _EMAIL_FIELD_NAMES:
            result[key] = "[EMAIL]" if isinstance(value, str) and value else value
        elif isinstance(value, str):
            result[key] = _redact_string(value)
        elif isinstance(value, dict):
            result[key] = redact_payload(value, depth=depth + 1)
        elif isinstance(value, list):
            result[key] = [
                _redact_string(item) if isinstance(item, str) else item
                for item in value
            ]
        else:
            result[key] = value
    return result
