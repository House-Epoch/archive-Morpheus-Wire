"""The SDK cannot mistake a cooling preference for purchase authorization."""
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from storyatom.contracts import ContractError
from storyatom.llm import submissions
from storyatom.store.db import Store
from storyatom.store.legacy_outcome import FORMAT, cooling_boundary, digest


def test_cooling_is_24_hours_with_explicit_timezone():
    assert cooling_boundary('2026-09-12T19:28:17.202519Z') == datetime(
        2026, 9, 13, 19, 28, 17, 202519, tzinfo=timezone.utc)
    assert cooling_boundary('2026-09-12T12:28:17.202519-07:00') == cooling_boundary(
        '2026-09-12T19:28:17.202519Z')
    for value in ('2026-09-12T19:28:17', '', 'not-a-time'):
        with pytest.raises(ValueError):
            cooling_boundary(value)


@pytest.fixture
def legacy(tmp_path, monkeypatch):
    monkeypatch.setattr(submissions, '_factory', None)
    store = Store.open(tmp_path, 'project')
    args = dict(run='old', agent='viewer_agent', wave='3.5', scope='film', target='',
                receipt_hash='old-request', source_revision='source')
    sequence = store.begin_authoring_call(**args)
    original = dict(store._conn.execute('SELECT * FROM authoring_calls').fetchone())
    grant = dict(format=FORMAT, id=str(uuid4()), not_before='2020-01-02T00:00:00Z',
                 cooling_basis_at='2020-01-01T00:00:00Z',
                 authorization='one_legacy_viewer_replacement', project='project', scope='film',
                 source_revision='source', replacement_receipt_hash='new-request',
                 original_sequence=sequence, original_call_sha256=digest(original))
    args.update(run='replacement', receipt_hash='new-request')
    yield store, args, grant, original
    store.close()


def test_cooling_or_grant_without_host_journal_never_allocates(legacy):
    store, args, grant, original = legacy
    with pytest.raises(ContractError):
        store.begin_authoring_call(**args, replacement_grant=grant)
    assert [dict(r) for r in store._conn.execute('SELECT * FROM authoring_calls')] == [original]


@pytest.mark.parametrize('change', [
    {'authorization': ''}, {'not_before': '2020-01-01T23:59:59Z'},
    {'not_before': '2100-01-02T00:00:00Z', 'cooling_basis_at': '2100-01-01T00:00:00Z'},
    {'cooling_basis_at': '2020-01-01T00:00:00'}, {'not_before': '2020-01-02T00:00:00'},
    {'source_revision': 'changed'}, {'replacement_receipt_hash': 'changed'},
    {'original_call_sha256': 'changed'}, {'project': 'another-project'},
])
def test_changed_or_early_grant_does_not_allocate(legacy, monkeypatch, change):
    store, args, grant, original = legacy
    monkeypatch.setattr(submissions, '_factory', object())
    with pytest.raises(ContractError):
        store.begin_authoring_call(**args, replacement_grant={**grant, **change})
    assert [dict(r) for r in store._conn.execute('SELECT * FROM authoring_calls')] == [original]


def test_one_separate_intent_and_stable_legacy_history(legacy, monkeypatch):
    store, args, grant, original = legacy
    monkeypatch.setattr(submissions, '_factory', object())
    with pytest.raises(ContractError):
        store.begin_authoring_call(**args)
    replacement = store.begin_authoring_call(**args, replacement_grant=grant)
    assert replacement != original['sequence']
    assert store.begin_authoring_call(**args, replacement_grant=grant) == replacement
    assert store._conn.execute('SELECT COUNT(*) FROM submission_intents').fetchone()[0] == 1
    store.finish_authoring_call(replacement, parsed=True, has_more=False, accepted_artifact='artifact')
    with pytest.raises(ContractError):
        store.begin_authoring_call(**args, replacement_grant=grant)
    assert dict(store._conn.execute('SELECT * FROM authoring_calls WHERE sequence=?',
                                   (original['sequence'],)).fetchone()) == original


def test_policy_acceptance_does_not_rewrite_any_historical_partition(legacy, monkeypatch):
    store, args, grant, original = legacy
    # A historical partition predates the unresolved whole-graph submission.
    store._conn.execute("INSERT INTO authoring_calls(project,run,agent,wave,scope,target,status) VALUES (?,?,?,?,?,?,?)",
                        ('project','partition','viewer_agent','3.5','film','chr_0001','incomplete'))
    store._conn.execute('UPDATE authoring_calls SET sequence=0 WHERE run=?', ('partition',))
    store._conn.commit()
    before = [dict(r) for r in store._conn.execute('SELECT * FROM authoring_calls ORDER BY sequence')]
    monkeypatch.setattr(submissions, '_factory', object())
    replacement = store.begin_authoring_call(**args, replacement_grant=grant)
    from storyatom.waves.receipt import accepted_semantic_artifact
    from storyatom.waves.spec import AGENTS
    artifact = accepted_semantic_artifact(store, AGENTS['viewer_agent'], 'film')
    store.finish_authoring_call(replacement, parsed=True, has_more=False, accepted_artifact=artifact)
    assert [dict(r) for r in store._conn.execute('SELECT * FROM authoring_calls WHERE sequence<? ORDER BY sequence',
                                               (replacement,))] == before
    assert store.unfinished_authoring_calls(scope='film') == []
    store._conn.execute('UPDATE authoring_calls SET accepted_artifact=? WHERE sequence=?', ('stale', replacement))
    assert any(r['target']=='chr_0001' for r in store.unfinished_authoring_calls(scope='film'))
