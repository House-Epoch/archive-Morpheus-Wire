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
