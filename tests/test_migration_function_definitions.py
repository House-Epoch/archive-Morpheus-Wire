"""Every morpheuswire function a migration calls must be created by a migration.

#830 shipped `morpheuswire_reserve_production_attempt` calling
`public.morpheuswire_plan_category_fuse(...)`, a helper no migration ever
created. Its Python tests passed; the SQL raised `42883` on the universal paid
reservation path, which the worker reports as `cloud_state_operation_failed`.
A schema rebuilt from migrations is the contract, so scan for the whole class.
"""

from __future__ import annotations

import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / 'supabase' / 'migrations'

DEFINITION = re.compile(
    r'create\s+(?:or\s+replace\s+)?function\s+(?:public\.)?(morpheuswire_\w+)', re.I)
# 20260907043000 installs morpheuswire_stop_unsubmitted_production by renaming
# the previous body aside; a rename is a definition of the new name.
RENAME = re.compile(r'rename\s+to\s+(morpheuswire_\w+)', re.I)
RELATION = re.compile(
    r'\b(?:table|view|index|policy|trigger|type)\s+(?:if\s+not\s+exists\s+)?(?:public\.)?(morpheuswire_\w+)', re.I)
RELATION_ON = re.compile(r'\bon\s+(?:public\.)?(morpheuswire_\w+)', re.I)
CALL = re.compile(r'public\.(morpheuswire_\w+)\s*\(', re.I)
# `insert into public.t(cols)` and `references public.t(id)` look exactly like a
# call; only a relation keyword can tell them apart.
NOT_A_CALL = re.compile(r'(?:from|join|into|update|on|table|only|exists|references)\s+$', re.I)


def _scan() -> tuple[set[str], set[str], dict[str, set[str]]]:
    functions: set[str] = set()
    relations: set[str] = set()
    calls: dict[str, set[str]] = {}
    for path in sorted(MIGRATIONS.glob('*.sql')):
        sql = path.read_text()
        for pattern in (DEFINITION, RENAME):
            functions.update(match.group(1).lower() for match in pattern.finditer(sql))
        for pattern in (RELATION, RELATION_ON):
            relations.update(match.group(1).lower() for match in pattern.finditer(sql))
        for match in CALL.finditer(sql):
            if NOT_A_CALL.search(sql[max(0, match.start() - 14):match.start()]):
                continue
            calls.setdefault(match.group(1).lower(), set()).add(path.name)
    return functions, relations, calls


def test_every_called_migration_function_is_defined_by_a_migration() -> None:
    functions, relations, calls = _scan()
    assert len(functions) > 100, 'the definition scan must actually find the schema'
    undefined = {name: sorted(files) for name, files in calls.items()
                 if name not in functions and name not in relations}
    assert undefined == {}, (
        'called by a migration but created by none; a rebuilt schema raises 42883: '
        + repr(undefined))


def test_the_reservation_fuse_helper_is_one_of_them() -> None:
    """Guards the scan itself: this is the call #830 left undefined."""
    functions, _, calls = _scan()
    assert 'morpheuswire_plan_category_fuse' in calls
    assert '20260914160000_ms_spend_auth_purpose_limit_per_target.sql' in (
        calls['morpheuswire_plan_category_fuse'])
    assert 'morpheuswire_plan_category_fuse' in functions
