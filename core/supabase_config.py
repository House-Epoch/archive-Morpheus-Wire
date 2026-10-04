"""Cheap configuration consistency checks; no network or database reads."""
from __future__ import annotations

import base64
import json
import os
from collections.abc import Mapping
from urllib.parse import urlsplit


class SupabaseConfigurationError(ValueError):
    code = 'supabase_configuration_mismatch'
    remedy = 'Align Supabase URL aliases and project keys, then restart the service.'

    def __init__(self, fields: tuple[str, ...]):
        self.fields = fields
        super().__init__(self.code + ': ' + ', '.join(fields) + '. ' + self.remedy)


def _project_ref(url: str, field: str) -> str | None:
    try:
        parsed = urlsplit(url.strip().rstrip('/'))
        parsed.port  # Force invalid/out-of-range ports into the typed diagnostic.
    except ValueError:
        raise SupabaseConfigurationError((field,)) from None
    if (parsed.scheme not in {'http', 'https'} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise SupabaseConfigurationError((field,))
    host = parsed.hostname.lower()
    if host.endswith('.supabase.co') and host.count('.') == 2:
        if parsed.path:
            raise SupabaseConfigurationError((field,))
        return host.split('.')[0]
    # Custom domains and local/container transports have no inferable project
    # ref. Their reachability and key validity remain the bounded health probe's job.
    return None


def validate_supabase_environment(env: Mapping[str, str] | None = None) -> None:
    env = os.environ if env is None else env
    known: dict[str, str] = {}
    for field in ('SUPABASE_URL', 'MORPHEUSWIRE_SUPABASE_URL', 'VITE_SUPABASE_URL'):
        value = str(env.get(field) or '').strip().rstrip('/')
        if value:
            ref = _project_ref(value, field)
            if ref:
                known[field] = ref
    if len(set(known.values())) > 1:
        raise SupabaseConfigurationError(tuple(known))
    if not known:
        return
    expected = next(iter(known.values()))
    for field in ('SUPABASE_SERVICE_ROLE_KEY', 'MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY',
                  'SUPABASE_ANON_KEY', 'MORPHEUSWIRE_SUPABASE_ANON_KEY', 'VITE_SUPABASE_ANON_KEY'):
        value = str(env.get(field) or '')
        if value.count('.') != 2:
            continue
        try:
            segment = value.split('.')[1]
            claims = json.loads(base64.urlsafe_b64decode(segment + '=' * (-len(segment) % 4)))
        except (ValueError, UnicodeError, RecursionError):
            continue
        # Unsigned decoding is only a negative consistency check. It cannot
        # establish access, signature validity or a usable opaque modern key.
        if isinstance(claims, dict) and claims.get('ref') and claims['ref'] != expected:
            raise SupabaseConfigurationError(tuple(known) + (field,))
