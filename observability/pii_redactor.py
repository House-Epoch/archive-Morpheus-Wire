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
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b",
)


def _luhn_valid(digits: str) -> bool:
    total = 0
    parity = len(digits) % 2
    for index, character in enumerate(digits):
        value = int(character)
        if index % 2 == parity:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _redact_credit_card(match: re.Match[str]) -> str:
    candidate = match.group(0)
    digits = re.sub(r"\D", "", candidate)
    return "[CC]" if 13 <= len(digits) <= 19 and _luhn_valid(digits) else candidate


def _placeholder_suffix(index: int) -> str:
    letters = ""
    value = index
    while True:
        letters = chr(ord("A") + (value % 26)) + letters
        value = value // 26 - 1
        if value < 0:
            return letters


def _redact_string(value: str) -> str:
    """Apply all pattern-based redactions to a single string."""
    # A UUID's numeric groups previously matched the permissive card regex and
    # appeared as [CC][CC], destroying run/attempt correlation. Protect valid
    # UUIDs during pattern passes and require a Luhn-valid card candidate.
    protected_uuids: list[tuple[str, str]] = []

    def protect_uuid(match: re.Match[str]) -> str:
        token = f"MWUUIDPLACEHOLDER{_placeholder_suffix(len(protected_uuids))}END"
        protected_uuids.append((token, match.group(0)))
        return token

    value = _UUID_RE.sub(protect_uuid, value)
    value = _JWT_RE.sub("[TOKEN]", value)
    value = _BEARER_RE.sub("Bearer [TOKEN]", value)
    value = _EMAIL_RE.sub("[EMAIL]", value)
    value = _SSN_RE.sub("[SSN]", value)
    value = _CC_RE.sub(_redact_credit_card, value)
    value = _PHONE_RE.sub("[PHONE]", value)
    value = _IPV4_RE.sub(r"\1.0", value)
    for token, original in protected_uuids:
        value = value.replace(token, original)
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
            result[key] = [_redact_nested(item, depth=depth + 1) for item in value]
        else:
            result[key] = value
    return result


def _redact_nested(value: Any, *, depth: int) -> Any:
    """Redact arbitrary list nesting, including dictionaries inside arrays."""
    if depth > 5:
        return value
    if isinstance(value, str):
        return _redact_string(value)
    if isinstance(value, dict):
        return redact_payload(value, depth=depth)
    if isinstance(value, list):
        return [_redact_nested(item, depth=depth + 1) for item in value]
    return value
