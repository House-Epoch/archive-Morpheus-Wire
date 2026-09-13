from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid5
import pytest
from pipeline.directing import video_direction_repair as module
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_routes import VideoProfileError
from tests.test_ms_video_media import compiler_input


@pytest.mark.asyncio
@pytest.mark.parametrize('current', [False, True])
async def test_overflow_rewrite_is_paid_once_then_restored_from_cloud(monkeypatch, current):
    prepared, decision = await compiler_input(monkeypatch)
    original = '11111111-1111-4111-8111-111111111111'
    successor = str(uuid5(UUID(original), 'renderer-prompt-repair/v1'))
    paid = {'status': 'direction_ready', 'attempt': {'id': original}, 'output_reference': {'artifact_id': 'original'}}
    repaired = {'status': 'direction_ready', 'attempt': {'id': successor}, 'output_reference': {'artifact_id': 'shortened'}}
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value=repaired))
    runtime = SimpleNamespace(identity={'project_id': 'project', 'user_id': 'owner', 'run_id': 'run'},
        context={'plan': {'format': 'ms.spend_authorization/v1', 'max_attempts': 4} if current else {'contract_repair_call_cap': 2}, 'review_policy': 'automatic_clear', 'usage_job_id': 'usage'},
        fence={'job_id': 'job', 'fence_token': 'fence', 'fence_version': 1}, cloud=object(), limits=object(),
        client=SimpleNamespace(rpc=AsyncMock(), select_rows=AsyncMock(return_value=[])),
        directors={'clips': director}, read=AsyncMock(return_value=decision), put=AsyncMock(return_value={'artifact_id': 'input'}),
        _attempt_exists=AsyncMock(return_value=False), _restore_clip_director_input=AsyncMock(return_value=prepared))
    prepare = AsyncMock(return_value=prepared)
    monkeypatch.setattr(module, 'prepare_video_director', prepare)
    compiler = AsyncMock(side_effect=[VideoProfileError('Prompt has 4590 Unicode characters; profile permits 4096.'), {'exact': True}])
    monkeypatch.setattr(module, 'compile_video_direction', compiler)
    result = await module.compile_with_repairs(runtime, prepared, paid, target='clip', revision={}, route='route')
    assert result['compiled'] == {'exact': True}
    feedback = prepare.await_args.kwargs['task']['EXECUTION']['compiler_feedback']
    assert feedback['actor'] == 'machine' and feedback['previous_decision'] == decision
    assert feedback['previous_decision_reference'] == paid['output_reference']
    assert director.reserve.await_args.kwargs['attempt_id'] == successor
    assert director.reserve.await_args.kwargs['purpose'] == 'contract_repair'
    assert director.reserve.await_args.kwargs['repair'] is True
    assert runtime.client.rpc.await_args.args[0] == 'morpheuswire_bind_clip_director_rewrite'
    assert runtime.client.rpc.await_args.args[1]['p_predecessor_id'] == original
    runtime._attempt_exists.return_value = True
    compiler.side_effect = [VideoProfileError('Prompt has 4590 Unicode characters; profile permits 4096.'), {'exact': True}]
    await module.compile_with_repairs(runtime, prepared, paid, target='clip', revision={}, route='route', allow_new=False)
    assert director.reserve.await_count == 1
    assert runtime.client.rpc.await_count == 1
    runtime._restore_clip_director_input.assert_awaited_once_with(successor, 'clip')


@pytest.mark.asyncio
@pytest.mark.parametrize('policy,cap,allow_new,message', [
    ('automatic_clear', 0, True, 'exhausted'),
    ('automatic_clear', 2, False, 'original durable'),
    ('human_every_clip', 2, True, 'Prompt has'),
])
async def test_repair_never_bypasses_budget_existing_media_or_historical_policy(monkeypatch, policy, cap, allow_new, message):
    compiler = AsyncMock(side_effect=VideoProfileError('Prompt has 5000 Unicode characters; profile permits 4096.'))
    monkeypatch.setattr(module, 'compile_video_direction', compiler)
    director = SimpleNamespace(reserve=AsyncMock())
    runtime = SimpleNamespace(context={'plan': {'contract_repair_call_cap': cap}, 'review_policy': policy},
        directors={'clips': director}, read=AsyncMock(return_value={}), _attempt_exists=AsyncMock(return_value=False))
    paid = {'attempt': {'id': '11111111-1111-4111-8111-111111111111'}, 'output_reference': {}}
    with pytest.raises((DirectorInputError, VideoProfileError), match=message):
        await module.compile_with_repairs(runtime, object(), paid, target='clip', revision={}, route='route', allow_new=allow_new)
    director.reserve.assert_not_awaited()

@pytest.mark.asyncio
async def test_submitted_rewrite_yields_to_worker_continuation_without_repurchase(monkeypatch):
    original = '11111111-1111-4111-8111-111111111111'
    successor = str(uuid5(UUID(original), 'renderer-prompt-repair/v1'))
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'awaiting_same_response', 'attempt': {'id': successor}}))
    runtime = SimpleNamespace(identity={}, fence={}, context={'plan': {'contract_repair_call_cap': 2}, 'review_policy': 'automatic_clear'},
        directors={'clips': director}, read=AsyncMock(return_value={}), _attempt_exists=AsyncMock(return_value=True),
        _restore_clip_director_input=AsyncMock(return_value=object()))
    monkeypatch.setattr(module, 'compile_video_direction', AsyncMock(side_effect=VideoProfileError('Prompt has 5000 Unicode characters.')))
    result = await module.compile_with_repairs(runtime, object(), {'attempt': {'id': original}, 'output_reference': {}},
        target='clip', revision={}, route='route')
    assert result['status'] == 'pending'
    assert result['directed']['status'] == 'awaiting_same_response'
    director.reserve.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('allow_new', [False, True])
async def test_renderer_rewrite_summary_failure_enters_named_repair_before_compiling(monkeypatch, allow_new):
    from pipeline.directing import contract_repair
    original = '11111111-1111-4111-8111-111111111111'
    successor = str(uuid5(UUID(original), 'renderer-prompt-repair/v1'))
    rejected = {'status': 'needs_input', 'repair_classification': 'contract_repair',
        'attempt': {'id': successor}, 'source_error': {'system': 'story_atom', 'code': 'STALE_CONTEXT',
        'pointer': '/decision_summary'}, 'output_reference': {'artifact_id': 'rejected'}}
    repaired = {'status': 'direction_ready', 'attempt': {'id': 'summary-successor'},
        'output_reference': {'artifact_id': 'repaired'}}
    prepared, derivative = object(), object()
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value=rejected))
    runtime = SimpleNamespace(identity={}, fence={},
        context={'plan': {'format': 'ms.spend_authorization/v1', 'max_attempts': 4}, 'review_policy': 'automatic_clear'},
        directors={'clips': director}, read=AsyncMock(return_value={}), _attempt_exists=AsyncMock(return_value=True),
        _restore_clip_director_input=AsyncMock(return_value=prepared))
    repair = AsyncMock(return_value=(derivative, repaired))
    monkeypatch.setattr(contract_repair, 'repair_contract', repair)
    compiler = AsyncMock(side_effect=[VideoProfileError('Prompt has 5000 Unicode characters.'), {'valid': True}])
    monkeypatch.setattr(module, 'compile_video_direction', compiler)
    result = await module.compile_with_repairs(runtime, object(), {'attempt': {'id': original}, 'output_reference': {}},
        target='clip', revision={}, route='route', allow_new=allow_new)
    repair.assert_awaited_once_with(runtime, prepared, rejected, stage='clips', target='clip', route='route', allow_new=allow_new)
    assert result['directed'] == repaired and result['prepared'] is derivative
    assert compiler.await_args.args[0] is derivative
    director.reserve.assert_not_awaited()


@pytest.mark.asyncio
async def test_renderer_rewrite_crash_after_binding_restores_cloud_input_before_reserve(monkeypatch):
    import json
    from pipeline.directing.video_media import prepare_video_director, restore_video_director
    from pipeline.production.artifacts import CloudArtifacts
    from pipeline.production.board import canonical
    from tests.test_ms_video_media import setup, LIMITS

    db, cloud, _, _, _, _, options, _ = await setup(monkeypatch)
    prepared = await prepare_video_director(**options)
    original = '11111111-1111-4111-8111-111111111111'
    successor = str(uuid5(UUID(original), 'renderer-prompt-repair/v1'))
    bindings, attempts = {}, set()
    async def put(value):
        return (await CloudArtifacts(db, namespace='test-video').put(project_id='test-project', user_id=db.user,
            content=canonical(value), role='manifest', media_type='application/json')).reference()
    original_ref = await put(prepared.record())
    async def bind(name, args):
        bindings[args['p_attempt_id']] = {'input_reference': args['p_input_reference']}
    async def restore(**kwargs):
        return await restore_video_director(cloud=CloudArtifacts(db, namespace='test-video'), limits=LIMITS, **kwargs)
    director = SimpleNamespace(reserve=AsyncMock(side_effect=RuntimeError('crash before reserve')),
        restore_input=AsyncMock(side_effect=restore), execute=AsyncMock(return_value={
            'status': 'direction_ready', 'attempt': {'id': successor}, 'output_reference': {}}))
    def worker():
        return SimpleNamespace(identity={'project_id': 'test-project', 'user_id': db.user, 'run_id': 'run'},
            fence={'job_id': 'job', 'fence_token': 'fence', 'fence_version': 1},
            context={'plan': {'format': 'ms.spend_authorization/v1', 'max_attempts': 4},
                'review_policy': 'automatic_clear', 'usage_job_id': 'usage'},
            cloud=CloudArtifacts(db, namespace='test-video'), limits=LIMITS,
            directors={'clips': director}, read=AsyncMock(return_value={}), put=put,
            client=SimpleNamespace(rpc=AsyncMock(side_effect=bind), select_rows=AsyncMock(
                side_effect=lambda table, filters: [bindings[filters['attempt_id'][3:]]] if filters['attempt_id'][3:] in bindings else [])),
            _attempt_exists=AsyncMock(side_effect=lambda key: key in attempts),
            _restore_clip_director_input=AsyncMock(side_effect=lambda *_: restore(
                project_id='test-project', user_id=db.user, input_reference=bindings[successor]['input_reference'])))
    compiler = AsyncMock(side_effect=VideoProfileError('Prompt has 5000 Unicode characters.'))
    monkeypatch.setattr(module, 'compile_video_direction', compiler)
    paid = {'attempt': {'id': original}, 'output_reference': {}}
    with pytest.raises(RuntimeError, match='crash before reserve'):
        await module.compile_with_repairs(worker(), prepared, paid, target='clip', revision={}, route='route')
    assert len(bindings) == 1 and not attempts
    del prepared  # The next worker has only immutable Storage records.
    prepared = await restore(project_id='test-project', user_id=db.user, input_reference=original_ref)
    director.reserve.reset_mock(side_effect=True)
    director.reserve.side_effect = lambda **kwargs: attempts.add(kwargs['attempt_id'])
    compiler.side_effect = [VideoProfileError('Prompt has 5000 Unicode characters.'), {'valid': True}]
    forbidden = AsyncMock(side_effect=AssertionError('must restore bound input instead of constructing another'))
    monkeypatch.setattr(module, 'prepare_video_director', forbidden)
    result = await module.compile_with_repairs(worker(), prepared, paid, target='clip', revision={}, route='route')
    assert result['compiled'] == {'valid': True} and attempts == {successor}
    assert director.reserve.await_count == 1
    assert director.restore_input.await_count == 1
    assert json.loads(result['prepared'].assembled.task_json)['CALL']['decision_id'] == 'direction_' + successor
    forbidden.assert_not_awaited()
