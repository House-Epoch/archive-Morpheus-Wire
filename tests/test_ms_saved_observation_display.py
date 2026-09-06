"""Exact archived observer preview; no provider, writes, or full-image downloads."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from tests.test_ms_recovery_display import fixture
from web.production_recovery import SAVED_OBSERVATION_MESSAGE, saved_media_recovery


async def observer_fixture():
    runs, args, attempt, _ = await fixture()
    # Populate original cloud objects before the GET-only transport assertions.
    db = runs.client
    response_id, output_id = str(uuid4()), str(uuid4())
    template = db.rows[attempt['input_manifest']['artifact_id']]
    refs = []
    for identity in (response_id, output_id):
        row = deepcopy(template)
        row['id'] = identity
        row['metadata']['role'] = 'observation'
        row['storage_object_path'] = (
            f"{args['project_id']}/ms/production/observation/{identity}/{row['checksum_sha256']}")
        db.rows[identity] = row
        artifact = await runs.cloud.describe(project_id=args['project_id'], user_id=args['user_id'],
                                            artifact_id=identity)
        refs.append(artifact.reference())
    attempt.update(category='agent', status='complete', outcome='delivered', actual_micro_usd=123,
        target_id='target-1:observer', artifact_id=output_id, response_manifest=refs[0],
        tariff_snapshot={'provider':'xai','operation':'responses','model':'test'})
    args['result']['target_id'] = 'target-1'
    args['detail'] = {'format':'ms.director_pending/v1','reason':'needs_input',
        'provider_reason':None,'target_id':'target-1','attempt_id':attempt['id'],'output_reference':refs[1]}
    runs.budget = SimpleNamespace(snapshot=AsyncMock(return_value={
        'state':'authorized','revision_stamp':attempt['revision_stamp']}))
    previous = db.select_rows
    db.pending = []
    async def select(table, **kwargs):
        if table == 'morpheuswire_production_attempts':
            filters=kwargs['filters']
            assert filters['run_id'] == 'eq.' + args['run']['run_id']
            if 'id' in filters:
                assert filters['id'] == 'eq.' + attempt['id'] and filters['limit']=='2'
                return [attempt]
            assert filters['status']=='in.(reserved,submitting,submitted,reconcile_required)' and filters['limit']=='101'
            return db.pending
        return await previous(table, **kwargs)
    db.select_rows = select
    db.calls.clear()
    return runs, args, attempt


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', [None, 'observation_validation_failed'])
async def test_saved_observation_has_exact_read_only_resume_preview(reason):
    runs,args,attempt = await observer_fixture()
    args['detail']['provider_reason']=reason
    assert await saved_media_recovery(runs, **args)=={'message':SAVED_OBSERVATION_MESSAGE,
        'resolution':{'action':'resume_saved_work','stage':'frames','attempt_ids':[attempt['id']]}}
    runs.client.rpc.assert_not_awaited()
    runs.client.download_storage_object.assert_not_awaited()
    assert not runs.client.requests


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['unknown_reason','malformed_reason','incomplete','foreign_run','wrong_target',
    'wrong_category','missing_receipt','wrong_digest','wrong_output','wrong_response_hash','missing_input',
    'stale_revision','unfunded','running_job','closed_run','wrong_role'])
async def test_unproven_archived_observation_stays_blocked(case):
    runs,args,attempt=await observer_fixture()
    if case=='unknown_reason':args['detail']['provider_reason']='unclassified'
    elif case=='malformed_reason':args['detail']['provider_reason']={'private':'text'}
    elif case=='incomplete':attempt['status']='submitted'
    elif case=='foreign_run':attempt['run_id']=str(uuid4())
    elif case=='wrong_target':attempt['target_id']='other:observer'
    elif case=='wrong_category':attempt['category']='image'
    elif case=='missing_receipt':attempt['provider_request_id']=None
    elif case=='wrong_digest':attempt['request_digest']='not-a-digest'
    elif case=='wrong_output':args['detail']['output_reference']['artifact_id']=str(uuid4())
    elif case=='wrong_response_hash':attempt['response_manifest']['sha256']='f'*64
    elif case=='missing_input':runs.client.rows.pop(attempt['input_manifest']['artifact_id'])
    elif case=='stale_revision':runs.budget.snapshot.return_value={'state':'authorized','revision_stamp':{}}
    elif case=='unfunded':runs.budget.snapshot.return_value['state']='closed'
    elif case=='running_job':args['job']['status']='running'
    elif case=='closed_run':args['run']['status']='closed'
    elif case=='wrong_role':runs.client.rows[attempt['response_manifest']['artifact_id']]['metadata']['role']='manifest'
    assert (await saved_media_recovery(runs, **args))['resolution']=={'action':'operator_attention'}
    runs.client.rpc.assert_not_awaited()
    runs.client.download_storage_object.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('exact', [True,False])
async def test_saved_observer_does_not_hide_an_unresolved_purchase(monkeypatch,exact):
    runs,args,attempt=await observer_fixture()
    pending={**attempt,'id':str(uuid4()),'status':'submitted','target_id':'visuals:owner',
        'maximum_micro_usd':500,'provider_request_id':'earlier-unknown'}
    runs.client.pending=[pending]
    mapping={'original_attempt_id':pending['id'],'revision_stamp':pending['revision_stamp'],
        'original_request_digest':pending['request_digest'],'original_maximum_micro_usd':500,
        'original_provider_request_id':pending['provider_request_id'] if exact else 'foreign'}
    monkeypatch.setattr('pipeline.production.replacements.ReasoningReplacements',
        lambda _:SimpleNamespace(list_for_run=AsyncMock(return_value=[mapping])))
    result=await saved_media_recovery(runs,**args)
    assert result['resolution']['action']==('resume_saved_work' if exact else 'operator_attention')
