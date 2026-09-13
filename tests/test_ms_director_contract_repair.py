import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pipeline.directing.contract_repair import repair_contract
from pipeline.directing.media import prepare_image_director, restore_image_director
from pipeline.production.board import canonical
from pipeline.production.artifacts import CloudArtifacts
from tests.test_ms_director_media import setup_inputs, args, LIMITS


@pytest.mark.asyncio
@pytest.mark.parametrize('crash_before_reserve', [False, True])
async def test_contract_successor_rehydrates_cloud_and_never_repurchases(crash_before_reserve):
    db, cloud, raw, prior, receipt, task = await setup_inputs()
    prepared = await prepare_image_director(**args(db, cloud, prior, receipt, task))
    rejected = {'decision_summary': 'one', 'result': {'decision_summary': 'two'}}
    response = await cloud.put(project_id='test-project', user_id=db.user, content=canonical(rejected),
        role='observation', media_type='application/json')
    identity = {'project_id': 'test-project', 'user_id': db.user, 'run_id': str(uuid4())}
    original = str(uuid4())
    stopped = {'status': 'needs_input', 'repair_classification': 'contract_repair',
        'source_error': {'system': 'story_atom', 'code': 'STALE_CONTEXT', 'pointer': '/decision_summary'},
        'attempt': {'id': original}, 'output_reference': response.reference()}
    bindings, attempts = {}, set()
    async def read(ref, role):
        _, content = await CloudArtifacts(db, namespace='test-director').read(project_id='test-project', user_id=db.user,
            artifact_id=ref['artifact_id'], maximum_bytes=4_000_000)
        return json.loads(content)
    async def put(value):
        return (await CloudArtifacts(db, namespace='test-director').put(project_id='test-project', user_id=db.user,
            content=canonical(value), role='manifest', media_type='application/json')).reference()
    async def bind(name, data):
        bindings[data['p_attempt_id']] = {'input_reference': data['p_input_reference']}
    async def reserve(**kw):
        attempts.add(kw['attempt_id'])
    async def restore(**kw):
        return await restore_image_director(cloud=CloudArtifacts(db, namespace='test-director'), limits=LIMITS, **kw)
    director = SimpleNamespace(reserve=AsyncMock(side_effect=reserve), restore_input=AsyncMock(side_effect=restore),
        execute=AsyncMock(return_value={'status': 'direction_ready', 'attempt': {'id': 'successor'}}))
    def worker():
        return SimpleNamespace(identity=identity, cloud=CloudArtifacts(db, namespace='test-director'), limits=SimpleNamespace(images=LIMITS),
            context={'review_policy': 'automatic_clear', 'plan': {'format': 'ms.spend_authorization/v1', 'max_attempts': 4}, 'usage_job_id': str(uuid4())},
            fence={'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1},
            directors={'frames': director}, read=read, put=put,
            _attempt_exists=AsyncMock(side_effect=lambda key:key in attempts),
            client=SimpleNamespace(rpc=AsyncMock(side_effect=bind), select_rows=AsyncMock(
                side_effect=lambda table,filters:list(bindings.values()))))
    if crash_before_reserve:
        director.reserve.side_effect = RuntimeError('worker stopped after durable binding')
        with pytest.raises(RuntimeError, match='worker stopped'):
            await repair_contract(worker(), prepared, stopped, stage='frames', target='frame', route='route')
        assert len(bindings) == 1 and not attempts
        director.reserve.reset_mock(side_effect=True)
        director.reserve.side_effect = reserve
    if not crash_before_reserve:
        from pipeline.directing.prompts import DirectorInputError
        with pytest.raises(DirectorInputError, match='Purchased media'):
            await repair_contract(worker(), prepared, stopped, stage='frames', target='frame', route='route', allow_new=False)
        assert not bindings and not attempts
    updated, result = await repair_contract(worker(), prepared, stopped, stage='frames', target='frame', route='route')
    assert result['status'] == 'direction_ready'
    assert json.loads(updated.assembled.task_json)['TARGET_FRAME'] == task['TARGET_FRAME']
    assert rejected['decision_summary'] != rejected['result']['decision_summary']
    del updated  # A replacement worker restores the successor from cloud bytes.
    updated, result = await repair_contract(worker(), prepared, stopped, stage='frames', target='frame', route='route', allow_new=False)
    assert result['status'] == 'direction_ready'
    assert director.reserve.await_count == 1
    assert director.restore_input.await_count == 1 + int(crash_before_reserve)
    assert director.reserve.await_args.kwargs['purpose'] == 'contract_repair'
    assert director.reserve.await_args.kwargs['repair'] is True


@pytest.mark.asyncio
@pytest.mark.parametrize('policy,pointer', [('human_every_clip','/decision_summary'),('automatic_clear','/context_id')])
async def test_unapproved_or_unrelated_failures_do_not_purchase(policy,pointer):
    runtime=SimpleNamespace(context={'review_policy':policy,'plan':{'format':'ms.spend_authorization/v1','max_attempts':4}},
        directors={'frames':object()})
    stopped={'status':'needs_input','repair_classification':'contract_repair',
        'source_error':{'system':'story_atom','code':'STALE_CONTEXT','pointer':pointer}}
    prepared=object()
    assert await repair_contract(runtime,prepared,stopped,stage='frames',target='frame',route=None)==(prepared,stopped)




@pytest.mark.asyncio
async def test_saved_contract_recovery_requires_actual_disagreement():
    from web.director_contract_recovery import saved_director_contract
    paid={'status':'complete','outcome':'delivered','category':'agent','target_id':'frame:director',
        'revision_stamp':{},'artifact_id':'response','actual_micro_usd':1,'terminal_receipt':{'status':'succeeded'}}
    runs=SimpleNamespace(client=SimpleNamespace(select_rows=AsyncMock(return_value=[paid])),
        budget=SimpleNamespace(snapshot=AsyncMock(return_value={'state':'authorized','revision_stamp':{}})),
        _json=AsyncMock(return_value={'decision_summary':'one','result':{'decision_summary':'two'}}))
    kwargs=dict(project_id='project',user_id='owner',run={'run_id':'run','context':{'review_policy':'automatic_clear'}},
        result={'stage':'frames','target_id':'frame'},detail={'format':'ms.director_pending/v1',
        'repair_classification':'contract_repair','attempt_id':'attempt','output_reference':{'artifact_id':'response'},
        'source_error':{'system':'story_atom','code':'STALE_CONTEXT','pointer':'/decision_summary'}})
    assert (await saved_director_contract(runs,**kwargs))['resolution']['action']=='resume_authorized_contract_repair'
    runs._json.return_value['result']['decision_summary']='one'
    assert await saved_director_contract(runs,**kwargs) is None
