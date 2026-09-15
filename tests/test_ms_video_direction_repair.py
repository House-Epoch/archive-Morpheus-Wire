from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid5
from dataclasses import replace
import json
import pytest
from pipeline.directing import video_direction_repair as module
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_routes import VideoProfileError
from tests.test_ms_video_media import compiler_input


@pytest.mark.asyncio
async def test_overflow_rewrite_is_paid_once_then_restored_from_cloud(monkeypatch):
    prepared, decision = await compiler_input(monkeypatch)
    original = '11111111-1111-4111-8111-111111111111'
    successor = str(uuid5(UUID(original), 'renderer-prompt-repair/v1'))
    paid = {'status': 'direction_ready', 'attempt': {'id': original}, 'output_reference': {'artifact_id': 'original'}}
    repaired = {'status': 'direction_ready', 'attempt': {'id': successor}, 'output_reference': {'artifact_id': 'shortened'}}
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value=repaired))
    runtime = SimpleNamespace(identity={'project_id': 'project', 'user_id': 'owner', 'run_id': 'run'},
        context={'plan': {'contract_repair_call_cap': 2}, 'review_policy': 'automatic_clear', 'usage_job_id': 'usage'},
        fence={'job_id': 'job', 'fence_token': 'fence', 'fence_version': 1}, cloud=object(), limits=object(),
        client=SimpleNamespace(rpc=AsyncMock()),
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
async def test_semantics_repair_never_injects_legacy_renderer_projection(monkeypatch):
    prepared, decision = await compiler_input(monkeypatch)
    task = json.loads(prepared.assembled.task_json)
    task['CALL']['director_contract_version'] = 'storyatom.director_semantics/v2'
    task['CALL']['prompt_release'] = 'ms.director-semantics/2.0.0'
    prepared = replace(prepared, assembled=replace(prepared.assembled, task_json=json.dumps(task)))
    original = '11111111-1111-4111-8111-111111111111'
    runtime = SimpleNamespace(identity={'project_id': 'project', 'user_id': 'owner', 'run_id': 'run'},
        context={'plan': {'contract_repair_call_cap': 1}, 'review_policy': 'automatic_clear', 'usage_job_id': 'usage'},
        fence={'job_id': 'job', 'fence_token': 'fence', 'fence_version': 1}, cloud=object(), limits=object(),
        client=SimpleNamespace(rpc=AsyncMock()), directors={'clips': SimpleNamespace(
            reserve=AsyncMock(), execute=AsyncMock(return_value={'status': 'direction_ready',
                'attempt': {'id': str(uuid5(UUID(original), 'renderer-prompt-repair/v1'))},
                'output_reference': {'artifact_id': 'short'}}))},
        read=AsyncMock(return_value=decision), put=AsyncMock(return_value={'artifact_id': 'input'}),
        _attempt_exists=AsyncMock(return_value=False))
    captured = None
    async def prepare(**kwargs):
        nonlocal captured
        captured = kwargs['task']
        return prepared
    monkeypatch.setattr(module, 'prepare_video_director', prepare)
    monkeypatch.setattr(module, 'compile_video_direction', AsyncMock(side_effect=[
        VideoProfileError('Prompt has 5000 Unicode characters.'), {'compiled': True}]))
    result = await module.compile_with_repairs(runtime, prepared,
        {'attempt': {'id': original}, 'output_reference': {'artifact_id': 'original'}},
        target='clip', revision={}, route='route')
    assert result['compiled'] == {'compiled': True}
    assert 'director_renderer_prompt' not in captured['EXECUTION']
    assert 'renderer_projection' not in captured['EXECUTION']
    assert captured['EXECUTION']['compiler_feedback']['instruction'].startswith('Shorten selection.visual_guidance')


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
async def test_compile_with_repairs_reads_spend_authorization_max_attempts(monkeypatch):
    """Orchid live plans are ms.spend_authorization/v1 — no contract_repair_call_cap."""
    from pipeline.production.spend_envelope import build_spend_authorization
    from pipeline.production.retry_policy import MAX_ATTEMPTS
    plan = build_spend_authorization(
        budget_revision='financial-orchid', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000)
    assert 'contract_repair_call_cap' not in plan
    compiler = AsyncMock(return_value={'exact': True})
    monkeypatch.setattr(module, 'compile_video_direction', compiler)
    runtime = SimpleNamespace(
        context={'plan': plan, 'review_policy': 'automatic_clear'},
        directors={'clips': SimpleNamespace(reserve=AsyncMock())},
        read=AsyncMock(return_value={'selection': {}}))
    paid = {'attempt': {'id': '11111111-1111-4111-8111-111111111111'},
            'output_reference': {'artifact_id': 'obs'}}
    result = await module.compile_with_repairs(
        runtime, object(), paid, target='clip', revision={}, route='route')
    assert result['status'] == 'compiled'
    assert result['compiled'] == {'exact': True}
    compiler.assert_awaited_once()
    # Cap is readable for the loop bound without KeyError.
    from pipeline.production.spend_envelope import plan_contract_repair_call_cap
    assert plan_contract_repair_call_cap(plan) == MAX_ATTEMPTS


@pytest.mark.asyncio
async def test_paid_request_timing_walks_past_earlier_compilable_repair(monkeypatch):
    """Thin prompt compilers must not bind an earlier repair against a later paid request.

    Orchid clip4: #835 made f2427 compile, but video 574a7250 was authored under
    727a's duration_reason — accept then raised Provider timing differs.
    """
    original = '11111111-1111-4111-8111-111111111111'
    successor = str(uuid5(UUID(original), 'renderer-prompt-repair/v1'))
    early = {'duration_execution': {'director_duration_reason': 'early', 'provider_execution_duration_ms': 8000}}
    late = {'duration_execution': {'director_duration_reason': 'late', 'provider_execution_duration_ms': 8000}}
    required = late['duration_execution']
    paid = {'status': 'direction_ready', 'attempt': {'id': original}, 'output_reference': {'artifact_id': 'early'}}
    repaired = {'status': 'direction_ready', 'attempt': {'id': successor}, 'output_reference': {'artifact_id': 'late'}}
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value=repaired))
    runtime = SimpleNamespace(identity={'project_id': 'project', 'user_id': 'owner', 'run_id': 'run'},
        context={'plan': {'contract_repair_call_cap': 2}, 'review_policy': 'automatic_clear', 'usage_job_id': 'usage'},
        fence={'job_id': 'job', 'fence_token': 'fence', 'fence_version': 1}, cloud=object(), limits=object(),
        client=SimpleNamespace(rpc=AsyncMock()),
        directors={'clips': director}, read=AsyncMock(side_effect=[{}, {}]),
        put=AsyncMock(return_value={'artifact_id': 'input'}),
        _attempt_exists=AsyncMock(return_value=True),
        _restore_clip_director_input=AsyncMock(return_value=object()))
    compiler = AsyncMock(side_effect=[early, late])
    monkeypatch.setattr(module, 'compile_video_direction', compiler)
    result = await module.compile_with_repairs(
        runtime, object(), paid, target='clip', revision={}, route='route', allow_new=False,
        required_duration_execution=required)
    assert result['compiled'] == late
    assert result['directed']['attempt']['id'] == successor
    assert compiler.await_count == 2
    runtime._restore_clip_director_input.assert_awaited_once_with(successor, 'clip')
    director.reserve.assert_not_awaited()


def _eligible_task(prepared, **call):
    """Real eligible route options so the feedback can restate their slot contract."""
    from pipeline.directing.video_routes import video_operation_options
    task = json.loads(prepared.assembled.task_json)
    task['CALL'].update(call)
    task['EXECUTION']['operation_options'] = video_operation_options(evidence={
        profile: {'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
                  'capability_revision': 'cap-1', 'tariff_revision': 'tariff-1'}
        for profile in ('xai_i2v_480p_native_v2', 'xai_r2v_480p_native_v2')})
    return replace(prepared, assembled=replace(prepared.assembled, task_json=json.dumps(task)))


def test_recoverable_emit_conditions_carry_a_machine_readable_repair_class():
    from pipeline.directing import video_routes

    profile = video_routes.get_video_profile('xai_i2v_480p_native_v2')
    reference = {'artifact_id': 'a', 'role': 'opening_anchor', 'sha256': 'f' * 64,
                 'media_type': 'image/png', 'uri': 'https://example.test/a.png'}
    common = dict(request_profile_id=profile.request_profile_id, prompt='go',
        selected_frame_ids=['frame_1'], branch_revision={'branch_id': 'b'},
        visual_input_mode='single_frame', target_duration_ms=4000)

    def compile_with(**overrides):
        args = {**common, 'references': [reference], 'expected_artifact_ids': ['a'], **overrides}
        with pytest.raises(VideoProfileError) as caught:
            video_routes.compile_video_request(**args)
        return caught.value

    # i2v declares one opening_anchor; four authored anchors legitimately exist.
    extra = [{**reference, 'artifact_id': item, 'role': role} for item, role in
             (('b', 'closing_anchor'), ('c', 'action_beat'), ('d', 'montage_cut'))]
    over = compile_with(references=[reference, *extra], expected_artifact_ids=['a', 'b', 'c', 'd'])
    assert over.repair_class == video_routes.REFERENCE_SLOT_CONTRACT
    assert 'exceeds selected profile input slots' in str(over)
    role = compile_with(references=[{**reference, 'role': 'storyboard'}])
    assert role.repair_class == video_routes.REFERENCE_SLOT_CONTRACT
    assert compile_with(target_duration_ms=40_000).repair_class == video_routes.DURATION_PROFILE_CONTRACT
    assert compile_with(target_duration_ms=4500).repair_class == video_routes.DURATION_PROFILE_CONTRACT
    assert compile_with(prompt='x' * 5000).repair_class == video_routes.RENDERER_PROMPT_OVERFLOW
    # Untagged conditions stay terminal: nothing the agent re-decides fixes them.
    assert compile_with(branch_revision={}).repair_class is None
    assert video_routes.VideoProfileError('plain').repair_class is None
    with pytest.raises(ValueError, match='Unknown renderer repair class'):
        video_routes.VideoProfileError('x', repair_class='invented')


def test_repair_class_reads_the_tag_before_any_message_prose():
    from pipeline.directing.video_routes import REFERENCE_SLOT_CONTRACT, RENDERER_PROMPT_OVERFLOW

    assert module.repair_class(VideoProfileError('reworded ceiling text',
        repair_class=REFERENCE_SLOT_CONTRACT)) == REFERENCE_SLOT_CONTRACT
    # Historical evidence carries no tag; its exact measured prefix still walks.
    assert module.repair_class(VideoProfileError('Prompt has 4590 Unicode characters')) == RENDERER_PROMPT_OVERFLOW
    assert module.repair_class(VideoProfileError('Renderer request requires its pinned branch revision')) is None
    assert module.repair_class(DirectorInputError('Prompt has 10 characters')) is None


@pytest.mark.asyncio
@pytest.mark.parametrize('failure,expected,opening', [
    (VideoProfileError('Complete reference list exceeds selected profile input slots',
        repair_class='reference_slot_contract'), 'reference_slot_contract', 'Re-bind selection.references'),
    (VideoProfileError('Duration is outside the exact profile range or whole-second increment',
        repair_class='duration_profile_contract'), 'duration_profile_contract', 'Return a target_duration_ms'),
    (VideoProfileError('Prompt has 4590 Unicode characters; profile permits 4096.'),
        'renderer_prompt_overflow', 'Shorten selection.visual_guidance'),
])
async def test_automatic_clear_repairs_every_tagged_emit_class_with_its_slot_contract(
        monkeypatch, failure, expected, opening):
    prepared, decision = await compiler_input(monkeypatch)
    prepared = _eligible_task(prepared, director_contract_version='storyatom.director_semantics/v2',
                              prompt_release='ms.director-semantics/2.0.0')
    original = '11111111-1111-4111-8111-111111111111'
    successor = str(uuid5(UUID(original), 'renderer-prompt-repair/v1'))
    director = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'direction_ready', 'attempt': {'id': successor},
        'output_reference': {'artifact_id': 'repaired'}}))
    runtime = SimpleNamespace(identity={'project_id': 'project', 'user_id': 'owner', 'run_id': 'run'},
        context={'plan': {'contract_repair_call_cap': 2}, 'review_policy': 'automatic_clear', 'usage_job_id': 'usage'},
        fence={'job_id': 'job', 'fence_token': 'fence', 'fence_version': 1}, cloud=object(), limits=object(),
        client=SimpleNamespace(rpc=AsyncMock()), directors={'clips': director},
        read=AsyncMock(return_value=decision), put=AsyncMock(return_value={'artifact_id': 'input'}),
        _attempt_exists=AsyncMock(return_value=False))
    captured = {}

    async def prepare(**kwargs):
        captured.update(kwargs)
        return prepared

    monkeypatch.setattr(module, 'prepare_video_director', prepare)
    monkeypatch.setattr(module, 'compile_video_direction', AsyncMock(side_effect=[failure, {'exact': True}]))
    result = await module.compile_with_repairs(runtime, prepared,
        {'status': 'direction_ready', 'attempt': {'id': original}, 'output_reference': {'artifact_id': 'original'}},
        target='clip', revision={}, route='route')
    assert result['compiled'] == {'exact': True}
    feedback = captured['task']['EXECUTION']['compiler_feedback']
    assert feedback['format'] == 'ms.director_contract_repair/v1'
    assert feedback['repair_class'] == expected
    assert feedback['instruction'].startswith(opening)
    assert feedback['measurement'] == str(failure)
    contract = feedback['profile_contract']
    assert contract['selected_request_profile_id'] == decision['selection']['request_profile_id']
    slots = {row['request_profile_id']: row for row in contract['eligible_profiles']}
    # The route's own declared bounds ride with the failure, not a paraphrase.
    assert slots['xai_i2v_480p_native_v2']['input_slots'][0]['max_count'] == 1
    assert slots['xai_i2v_480p_native_v2']['input_slots'][0]['roles'] == ['opening_anchor']
    assert slots['xai_r2v_480p_native_v2']['input_slots'][0]['max_count'] == 7
    assert (slots['xai_i2v_480p_native_v2']['minimum_duration_ms'],
            slots['xai_i2v_480p_native_v2']['maximum_duration_ms']) == (1000, 15000)
    assert director.reserve.await_args.kwargs['purpose'] == 'contract_repair'


@pytest.mark.asyncio
async def test_untagged_profile_failure_still_parks_terminally_under_automatic_clear(monkeypatch):
    failure = VideoProfileError('Renderer request requires its pinned branch revision')
    monkeypatch.setattr(module, 'compile_video_direction', AsyncMock(side_effect=failure))
    director = SimpleNamespace(reserve=AsyncMock())
    runtime = SimpleNamespace(
        context={'plan': {'contract_repair_call_cap': 2}, 'review_policy': 'automatic_clear'},
        directors={'clips': director}, read=AsyncMock(return_value={}),
        _attempt_exists=AsyncMock(return_value=False))
    with pytest.raises(VideoProfileError, match='pinned branch revision'):
        await module.compile_with_repairs(runtime, object(),
            {'attempt': {'id': '11111111-1111-4111-8111-111111111111'}, 'output_reference': {}},
            target='clip', revision={}, route='route')
    director.reserve.assert_not_awaited()


@pytest.mark.asyncio
async def test_reference_slot_repair_never_walks_outside_automatic_clear(monkeypatch):
    monkeypatch.setattr(module, 'compile_video_direction', AsyncMock(side_effect=VideoProfileError(
        'Complete reference list exceeds selected profile input slots',
        repair_class='reference_slot_contract')))
    director = SimpleNamespace(reserve=AsyncMock())
    runtime = SimpleNamespace(
        context={'plan': {'contract_repair_call_cap': 2}, 'review_policy': 'human_every_clip'},
        directors={'clips': director}, read=AsyncMock(return_value={}),
        _attempt_exists=AsyncMock(return_value=False))
    with pytest.raises(VideoProfileError, match='input slots'):
        await module.compile_with_repairs(runtime, object(),
            {'attempt': {'id': '11111111-1111-4111-8111-111111111111'}, 'output_reference': {}},
            target='clip', revision={}, route='route')
    director.reserve.assert_not_awaited()


def test_video_prompt_binds_the_selected_profile_slot_and_duration_contract():
    from pipeline.directing.prompts import SEMANTICS_RELEASE, SEMANTICS_SPEC, verify_release

    assert verify_release(SEMANTICS_RELEASE)['release'] == SEMANTICS_RELEASE
    body = (SEMANTICS_SPEC / 'video.md').read_text(encoding='utf-8')
    assert 'input_slots' in body and 'max_count' in body
    assert 'min_output_duration_ms' in body and 'max_output_duration_ms' in body
    assert 'compiler_feedback' in body and 'repair_class' in body
