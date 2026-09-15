"""Original cloud context survives policy changes and cold HTTP replay."""
import json
from copy import deepcopy
from uuid import uuid4

import pytest

from pipeline.production.automatic_policy import (
    AutomaticPolicy,
    cloud_dispatch_revision,
)
from pipeline.production.runs import ProductionRunError, ProductionRuns, canonical
from tests.test_ms_production_runs import setup


@pytest.mark.asyncio
async def test_new_automatic_run_uses_single_atomic_creation_rpc(monkeypatch):
    db, _, old = await setup()
    monkeypatch.setattr('pipeline.production.automatic_policy.cloud_dispatch_revision', lambda: '1234567abcde')
    db.rpc.reset_mock()
    await ProductionRuns(db).create(project_id='test-project', user_id=db.user, run_id=str(uuid4()),
        authoring_revision='authoring-v1', plan=db.plan, revision_stamp=old['context']['revision_stamp'],
        review_policy='automatic_clear')
    db.rpc.assert_awaited_once()
    name, args = db.rpc.await_args.args
    assert name == 'morpheuswire_create_automatic_run'
    assert args['p_worker_revision'] == '1234567abcde'
    context = json.loads(args['p_context_canonical'])
    assert context['review_policy'] == 'automatic_clear'
    assert context['refs'] == {} and context['prerequisites']
    cloud = AutomaticPolicy(db).runs.cloud
    _, raw = await cloud.read(project_id='test-project', user_id=db.user,
                              artifact_id=args['p_context_reference']['artifact_id'])
    assert raw.decode() == args['p_context_canonical']


@pytest.mark.asyncio
async def test_policy_proposal_preserves_original_cloud_inputs_caps_and_cold_replay(monkeypatch):
    db, runs, row = await setup()
    monkeypatch.setattr('pipeline.production.automatic_policy.cloud_dispatch_revision', lambda: '1234567abcde')
    stored = {**row['context'], 'review_policy': 'human_every_frame'}
    artifact = await runs.cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(stored), role='manifest', media_type='application/json')
    db.run.update(context=stored, context_reference=artifact.reference())
    row = db.run
    original_select = db.select_rows
    history = []

    async def select(table, **kwargs):
        if table == 'morpheuswire_production_policy_amendments':
            return deepcopy(history)
        return await original_select(table, **kwargs)

    db.select_rows = select
    original = deepcopy(db.run)
    args = {'project_id': 'test-project', 'user_id': db.user, 'run_id': row['run_id'],
            'amendment_id': str(uuid4()), 'expected_version': row['version'],
            'reason': 'Continue sequentially with the exact existing budget.'}
    body, ref = await AutomaticPolicy(db).prepare(**args)
    assert db.run == original
    assert json.loads(body['new_context_canonical']) == {**row['context'], 'review_policy': 'automatic_clear'}
    assert body['plan'] == db.plan
    history.append({'id': args['amendment_id'], 'expected_version': args['expected_version'],
                    'proposal': body, 'proposal_reference': ref})
    # Another execution has advanced the context. A fresh service recovers only
    # the original immutable proposal; no local object supplies authority.
    db.run['version'] += 1
    db.run['context']['review_policy'] = 'automatic_clear'
    assert await AutomaticPolicy(db).prepare(**args) == (body, ref)
    await AutomaticPolicy(db).amend(**args)
    name, supplied = db.rpc.await_args.args
    assert name == 'morpheuswire_amend_automatic_policy'
    assert supplied['p_proposal_reference'] == ref
    assert json.loads(supplied['p_proposal_canonical']) == body
    with pytest.raises(ProductionRunError, match='different immutable identity'):
        await AutomaticPolicy(db).prepare(**{**args, 'reason': 'Changed after the first approval'})


@pytest.mark.asyncio
async def test_foreign_actor_cannot_prepare_an_automatic_policy_artifact():
    db, _, row = await setup()
    before = len(db.requests)
    with pytest.raises(PermissionError):
        await AutomaticPolicy(db).prepare(project_id='test-project', user_id=str(uuid4()), run_id=row['run_id'],
            amendment_id=str(uuid4()), expected_version=row['version'], reason='Unapproved cross-owner request')
    assert len(db.requests) == before


def test_automatic_dispatch_refuses_an_unidentified_developer_build(monkeypatch):
    for key in ('MORPHEUSWIRE_BUILD_REVISION', 'RAILWAY_GIT_COMMIT_SHA', 'GIT_COMMIT_SHA', 'SOURCE_COMMIT'):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ProductionRunError, match='identified deployed cloud worker'):
        cloud_dispatch_revision()
