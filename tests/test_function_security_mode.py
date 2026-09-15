"""A function's security mode must travel with its body, not in a trailing ALTER.

`morpheuswire_commit_clip_acceptance` writes `morpheuswire_observer_commitments`
and `morpheuswire_av_commitments` to release the thin automatic_clear holds.
Both tables grant `service_role` SELECT only, so the RPC only works as SECURITY
DEFINER. It was elevated by a detached `ALTER FUNCTION ... SECURITY DEFINER`
(20260914170000) while its canonical `CREATE OR REPLACE` (20260914130000)
declared nothing.

`CREATE OR REPLACE FUNCTION` resets every property the new definition does not
restate. So the next replace of that body silently drops the function back to
INVOKER, the release raises SQLSTATE 42501 / PostgREST 403, and the worker
reports `cloud_state_operation_failed` after a delivered take -- #832 verbatim,
with nothing in the diff that looks like a security change.

The durable shape is the clause INLINE in the definition. These tests read the
migrations as the schema contract; `EXPECTED_PROSECDEF` is the matching
expectation for `pg_proc.prosecdef` in a live catalog.
"""

from __future__ import annotations

import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / 'supabase' / 'migrations'

DEFINITION = re.compile(
    r'create\s+(?:or\s+replace\s+)?function\s+(?:public\.)?(morpheuswire_\w+)\s*\(', re.I)
# The body opener; everything between the definition and it is the header that
# carries LANGUAGE / SECURITY / SET.
BODY = re.compile(r'\bas\s+\$', re.I)
ALTER_SECURITY = re.compile(
    r'alter\s+function\s+(?:public\.)?(morpheuswire_\w+)\s*\(.*?\)\s*security\s+(definer|invoker)',
    re.I | re.S)
INLINE_SECURITY = re.compile(r'\bsecurity\s+(definer|invoker)\b', re.I)


def _declared_mode(sql: str, start: int) -> str | None:
    """The security mode declared inline by the definition starting at ``start``."""
    body = BODY.search(sql, start)
    header = sql[start:body.start()] if body else sql[start:]
    found = INLINE_SECURITY.search(header)
    return found.group(1).lower() if found else None


def _scan() -> tuple[dict[str, str | None], dict[str, tuple[str, str]]]:
    """Return the last inline mode per function, and the last detached ALTER."""
    inline: dict[str, str | None] = {}
    altered: dict[str, tuple[str, str]] = {}
    for path in sorted(MIGRATIONS.glob('*.sql')):
        sql = path.read_text()
        for match in DEFINITION.finditer(sql):
            inline[match.group(1).lower()] = _declared_mode(sql, match.start())
        for match in ALTER_SECURITY.finditer(sql):
            altered[match.group(1).lower()] = (match.group(2).lower(), path.name)
    return inline, altered


# What `pg_proc.prosecdef` must be for these functions in a live catalog. The
# thin automatic_clear release path is the whole reason the flag matters:
#   select proname, prosecdef from pg_proc
#    where proname in (...) and pronamespace='public'::regnamespace;
EXPECTED_PROSECDEF: dict[str, bool] = {
    # Cancels the held observer + AV commitments on thin clip acceptance.
    'morpheuswire_commit_clip_acceptance': True,
    # The narrow definer helper the frames lane calls for the same release.
    'morpheuswire_release_frame_observer_commitment': True,
    # Deliberately INVOKER: it does the acceptance insert under the caller's
    # own RLS and delegates its single privileged write to the helper above.
    'morpheuswire_commit_frame_acceptance': False,
}


def test_the_clip_commit_declares_security_definer_in_its_own_body() -> None:
    inline, _ = _scan()
    assert inline['morpheuswire_commit_clip_acceptance'] == 'definer', (
        'the canonical definition must carry the clause; a trailing ALTER is '
        'undone by the next CREATE OR REPLACE and reproduces #832')


def test_no_function_relies_on_a_detached_alter_for_its_security_mode() -> None:
    """The whole class, not just the one instance: an ALTER is not durable."""
    inline, altered = _scan()
    assert altered, 'the ALTER scan must actually find the detached elevations'
    drifting = {
        name: {'altered_to': mode, 'by': path, 'definition_declares': inline.get(name)}
        for name, (mode, path) in altered.items()
        if inline.get(name) != mode
    }
    assert drifting == {}, (
        'security mode set only by ALTER; the next CREATE OR REPLACE reverts it: '
        + repr(drifting))


def test_every_function_expected_to_be_definer_declares_it() -> None:
    inline, _ = _scan()
    for name, definer in EXPECTED_PROSECDEF.items():
        assert name in inline, name
        # INVOKER is the default, so an absent clause is a correct -- if less
        # explicit -- invoker declaration. DEFINER is never implicit.
        assert (inline[name] == 'definer') is definer, (name, inline[name])


def test_the_clip_commit_body_is_the_one_that_shipped() -> None:
    """The redefinition must be the current body, not a stale copy of it.

    A security-only migration that also rewinds the plpgsql would undo the thin
    clip release it exists to protect.
    """
    canonical = (MIGRATIONS / '20260914130000_thin_clip_automatic_clear_skip_observer.sql').read_text()
    pinned = (MIGRATIONS / '20260915110000_ms_commit_clip_security_definer_inline.sql').read_text()

    def _body(sql: str) -> str:
        start = sql.index('CREATE OR REPLACE FUNCTION public.morpheuswire_commit_clip_acceptance')
        opener = sql.index('AS $function$', start)
        return sql[opener:sql.index('$function$;', opener)]

    assert _body(pinned) == _body(canonical)
    # And it releases the holds -- the exact writes that need the elevation.
    assert 'morpheuswire_observer_commitments set state=' in _body(pinned)
