import json
from pathlib import Path
import sqlite3

import pytest

from pipeline.storyatom.v15_graph import refresh_project_graph_if_store_ahead, store_unfinished_authoring_calls
from scripts.ms_authoring_checkpoint_probe import vendor, blocked


@pytest.mark.asyncio
async def test_recovery_projection_keeps_authoring_blocker_with_same_node_count(tmp_path):
    original = await vendor('create', tmp_path, 'synthetic')
    (tmp_path / 'graph').mkdir()
    old = dict(original['graph'])
    old.pop('unfinished_authoring_calls')
    (tmp_path / 'graph/project_graph.json').write_text(json.dumps(old), encoding='utf-8')
    refreshed = refresh_project_graph_if_store_ahead(tmp_path)
    assert refreshed['unfinished_authoring_calls'] == original['graph']['unfinished_authoring_calls']
    (tmp_path / 'graph.json').write_text(json.dumps(refreshed), encoding='utf-8')
    rebuilt = (await vendor('graph', tmp_path, 'synthetic'))['handoff']
    assert blocked(rebuilt, tmp_path)
    assert rebuilt['authoring_revision'] == original['handoff']['authoring_revision']


@pytest.mark.asyncio
async def test_recovery_projection_from_store_retains_blocker(tmp_path):
    await vendor('create', tmp_path, 'synthetic')
    # No graph file exists. Recovery projects current Store rows.
    refreshed = refresh_project_graph_if_store_ahead(tmp_path)
    assert refreshed['unfinished_authoring_calls'][0]['status'] == 'incomplete'
    assert json.loads((tmp_path / 'graph/project_graph.json').read_text())['unfinished_authoring_calls']


def test_present_but_unreadable_completion_ledger_fails_explicitly(tmp_path):
    with sqlite3.connect(tmp_path / 'store.db') as con:
        con.execute('CREATE TABLE authoring_calls (broken TEXT)')
    with pytest.raises(ValueError, match='completion ledger is unreadable'):
        store_unfinished_authoring_calls(tmp_path)


@pytest.mark.parametrize('with_reasons', [False, True])
def test_completion_recovery_preserves_reasons_and_accepts_older_checkpoints(tmp_path, with_reasons):
    with sqlite3.connect(tmp_path / 'store.db') as con:
        con.execute('''CREATE TABLE authoring_calls (
            sequence INTEGER PRIMARY KEY, project TEXT, run TEXT, agent TEXT,
            wave TEXT, scope TEXT, target TEXT, status TEXT)''')
        con.execute("INSERT INTO authoring_calls VALUES (1, 'project', 'r1', 'prop_agent', '2', '', '', 'incomplete')")
        if with_reasons:
            con.execute("ALTER TABLE authoring_calls ADD COLUMN blocking_problems TEXT DEFAULT '[]'")
            con.execute('UPDATE authoring_calls SET blocking_problems = ?', (json.dumps(['prop_agent: node refused']),))
    finding = store_unfinished_authoring_calls(tmp_path)[0]
    assert finding['status'] == 'incomplete'
    assert finding.get('blocking_problems', []) == (['prop_agent: node refused'] if with_reasons else [])


def test_corrupt_refusal_reasons_are_not_silently_discarded(tmp_path):
    with sqlite3.connect(tmp_path / 'store.db') as con:
        con.execute('''CREATE TABLE authoring_calls (
            sequence INTEGER PRIMARY KEY, project TEXT, agent TEXT, wave TEXT,
            scope TEXT, target TEXT, status TEXT, blocking_problems TEXT)''')
        con.execute("INSERT INTO authoring_calls VALUES (1, 'project', 'prop_agent', '2', '', '', 'incomplete', 'null')")
    with pytest.raises(ValueError, match='completion ledger has invalid blocking problems'):
        store_unfinished_authoring_calls(tmp_path)
