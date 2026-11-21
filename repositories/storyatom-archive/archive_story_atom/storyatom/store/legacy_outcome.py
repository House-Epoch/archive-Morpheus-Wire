"""An explicit host-authorized exception, never an ordinary retry decision."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from uuid import UUID

from storyatom.contracts import ContractError

FORMAT = 'legacy_unknown_provider_outcome.v1'
MINIMUM_COOLING_SECONDS = 24 * 60 * 60


def cooling_boundary(submitted_at: str) -> datetime:
    """An evidenced timestamp only; a missing timestamp must never mean now."""
    from datetime import timedelta
    basis = datetime.fromisoformat(submitted_at)
    if basis.tzinfo is None or basis.utcoffset() is None:
        raise ValueError('Cooling evidence requires an explicit timezone')
    return basis.astimezone(timezone.utc) + timedelta(seconds=MINIMUM_COOLING_SECONDS)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def validate(store, grant, *, agent, scope, target, receipt_hash, source_revision):
    """A host receipt may exempt exactly one unchanged legacy ledger row.

The hosting system must authenticate approval, reserve the grant atomically
with journal preparation and consume it with the first POST claim. This local
check is defense in depth; it is never a substitute for that cloud transaction.
"""
    def require(test, message):
        if not test:
            raise ContractError('SEMANTIC_RECONCILIATION_REFUSED', '/provider/reconciliation', message)
    require(isinstance(grant, dict) and grant.get('format') == FORMAT, 'Explicit legacy policy receipt required')
    try:
        UUID(grant['id'])
        not_before = datetime.fromisoformat(grant['not_before'])
        if not_before.tzinfo is None or not_before.utcoffset() is None:
            raise ValueError('Cooling boundary requires an explicit timezone')
        earliest = cooling_boundary(grant['cooling_basis_at'])
    except (KeyError, TypeError, ValueError):
        require(False, 'Legacy policy identity or cooling evidence is malformed')
    require(not_before >= earliest and datetime.now(timezone.utc) >= not_before,
            'Legacy unknown outcomes require at least 24 hours cooling')
    require(grant.get('authorization') == 'one_legacy_viewer_replacement', 'Replacement was not explicitly authorized')
    require(agent == 'viewer_agent' and not target, 'Policy permits only one whole-chronology Viewer replacement')
    require(grant.get('project') == store.project and grant.get('scope') == (scope or ''), 'Policy project or scope changed')
    require(grant.get('source_revision') == source_revision and grant.get('replacement_receipt_hash') == receipt_hash,
            'Policy source or exact replacement request changed')
    original = store._conn.execute('SELECT * FROM authoring_calls WHERE project=? AND sequence=?',
                                  (store.project, grant.get('original_sequence'))).fetchone()
    require(original is not None and digest(dict(original)) == grant.get('original_call_sha256'),
            'Original paid call history changed')
    require(original['agent'] == agent and original['scope'] == (scope or '') and not original['target'] and
            original['status'] == 'started' and not original['response_text'] and original['actual_cost'] is None and
            original['usage_evidence'] == '{}' and original['source_revision'] == source_revision,
            'Original call is not an unchanged legacy unknown outcome')
    require(not store._conn.execute('SELECT 1 FROM submission_intents WHERE project=? AND sequence=?',
                                   (store.project, original['sequence'])).fetchone(),
            'A request with a durable retrieval intent is not a legacy policy case')
    store._conn.execute('''CREATE TABLE IF NOT EXISTS legacy_outcome_replacements (
        project TEXT NOT NULL, original_sequence INTEGER NOT NULL, replacement_sequence INTEGER NOT NULL,
        grant_id TEXT NOT NULL UNIQUE, grant_json TEXT NOT NULL,
        PRIMARY KEY(project,original_sequence), UNIQUE(project,replacement_sequence))''')
    mapping = store._conn.execute('SELECT * FROM legacy_outcome_replacements WHERE project=? AND original_sequence=?',
                                 (store.project,original['sequence'])).fetchone()
    later = store._conn.execute('SELECT sequence,status FROM authoring_calls WHERE project=? AND agent=? AND scope=? AND sequence>? ORDER BY sequence',
                               (store.project,agent,scope or '',original['sequence'])).fetchall()
    require((not mapping and not later) or (mapping and mapping['grant_id'] == grant['id'] and
            mapping['grant_json'] == json.dumps(grant,sort_keys=True) and
            [r['sequence'] for r in later] == [mapping['replacement_sequence']]),
            'Policy cannot authorize a second replacement or conceal a later Viewer call')
    require(not later or later[0]['status'] == 'started',
            'The single policy replacement is already terminal; another purchase is prohibited')
    return original['sequence']


def record(store, grant, sequence):
    store._conn.execute('INSERT INTO legacy_outcome_replacements VALUES (?,?,?,?,?)',
        (store.project,grant['original_sequence'],sequence,grant['id'],json.dumps(grant,sort_keys=True)))


def mapping(store, sequence):
    table = store._conn.execute("SELECT 1 FROM sqlite_master WHERE name='legacy_outcome_replacements'").fetchone()
    if not table:
        return None
    row = store._conn.execute('SELECT * FROM legacy_outcome_replacements WHERE project=? AND replacement_sequence=?',
                             (store.project,sequence)).fetchone()
    return dict(row) if row else None


def superseded_partition(store, call):
    """Retire old Viewer obligations by current acceptance, never ledger edits."""
    if call['agent'] != 'viewer_agent' or not call['target']:
        return False
    table = store._conn.execute("SELECT 1 FROM sqlite_master WHERE name='legacy_outcome_replacements'").fetchone()
    if not table:
        return False
    row = store._conn.execute('''SELECT c.* FROM legacy_outcome_replacements r
        JOIN authoring_calls c ON c.project=r.project AND c.sequence=r.replacement_sequence
        WHERE c.project=? AND c.scope=? AND c.agent='viewer_agent' AND c.target=''
        AND c.status='complete' AND c.sequence>? AND c.accepted_artifact<>''
        AND NOT EXISTS(SELECT 1 FROM authoring_calls n WHERE n.project=c.project
            AND n.agent=c.agent AND n.scope=c.scope AND n.sequence>c.sequence)''',
        (store.project,call['scope'],call['sequence'])).fetchone()
    if row is None:
        return False
    from storyatom.waves.receipt import accepted_semantic_artifact
    from storyatom.waves.spec import AGENTS
    return row['accepted_artifact'] == accepted_semantic_artifact(store, AGENTS['viewer_agent'], call['scope'] or None)
