"""Bounded, secret-free metadata for durable execution telemetry and bundles."""
from __future__ import annotations

import os
import re
from urllib.parse import urlsplit, urlunsplit

_PRIVATE_KEY = re.compile(r'(?:authorization|cookie|password|secret|api[_-]?key|(?:access|refresh|auth|id)[_-]?token|^token$|service[_-]?role[_-]?key|anon[_-]?key|jwt|credential)', re.I)
_JWT = re.compile(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b')
_BEARER = re.compile(r'\bBearer\s+[^\s,;"\']+', re.I)
_KEY = re.compile(r'\b(?:sk|xai|sb_secret|sb_publishable)[-_][A-Za-z0-9_-]{12,}\b')
_URL = re.compile(r'https?://[^\s<>"\']+')
_BODY_KEYS = frozenset({'prompt', 'context', 'response_body', 'request_body', 'body', 'body_base64', 'headers', 'messages',
    'reasoning', 'chain_of_thought', 'analysis', 'scratchpad', 'reasoning_content',
    'check_token', 'fence_token', 'lease_token', 'project_fence_token'})


def redact_observability_payload(value, *, secrets: tuple[str, ...] | None = None, text_limit: int | None = 4000):
    """Keep references/hashes, never credentials, raw request bodies or signed URLs.

    This is telemetry-only. It must not rewrite the immutable provider request
    whose exact bytes are needed by financial recovery.
    """
    known = secrets if secrets is not None else tuple(v for k, v in os.environ.items()
        if (_PRIVATE_KEY.search(k) or k.endswith(('_TOKEN', '_KEY')) or k == 'OPENAI_API') and len(v) >= 8)

    def text(raw: str) -> str:
        if raw.startswith('data:'):
            return '[INLINE_ARTIFACT_REDACTED]'
        for secret in known:
            if secret:
                raw = raw.replace(secret, '[REDACTED]')
        raw = _JWT.sub('[REDACTED_JWT]', _BEARER.sub('Bearer [REDACTED]', _KEY.sub('[REDACTED_KEY]', raw)))
        def clean_url(match):
            try:
                url = urlsplit(match.group())
                host = url.hostname or ''
                if url.port:
                    host += ':' + str(url.port)
                return urlunsplit((url.scheme, host, url.path, '', ''))
            except ValueError:
                return '[REDACTED_URL]'
        clean = _URL.sub(clean_url, raw)
        return clean if text_limit is None else clean[:text_limit]

    def visit(item, depth=0):
        if depth > 8:
            return '[DEPTH_LIMIT]'
        if isinstance(item, dict):
            result = {}
            for key, child in list(item.items())[:100]:
                name = str(key)[:120]
                result[name] = ('[REDACTED]' if _PRIVATE_KEY.search(name) or name.lower() in _BODY_KEYS
                    else visit(child, depth + 1))
            return result
        if isinstance(item, (list, tuple)):
            return [visit(child, depth + 1) for child in item[:100]]
        if isinstance(item, str):
            return text(item)
        if item is None or isinstance(item, (bool, int)):
            return item
        if isinstance(item, float):
            return item if item == item and abs(item) != float('inf') else None
        return '[UNSUPPORTED_VALUE]'

    return visit(value)
