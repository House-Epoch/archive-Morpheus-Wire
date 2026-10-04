"""Production AV authorization and cold recovery, using synthetic cloud/provider adapters."""
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from pipeline.directing.av_profiles import AV, AVAuditError, EVIDENCE_SHA
from pipeline.production.autonomous_av import ProductionAVObservation
from tests.test_ms_av_observation import _observation, clip, terminal


@pytest.mark.asyncio
@pytest.mark.parametrize('modern', [False, True], ids=['legacy-policy', 'modern-no-review-policy'])
async def test_machine_av_uses_run_authority_and_recovers_original_paid_id(clip, modern):
    calls = []
    def provider(request):
        calls.append(request.method)
        return httpx.Response(201, json=terminal())
    db, old, request, args = await _observation(clip, provider=provider)
    service = ProductionAVObservation(db, transport=old.transport)
    select, rpc = db.select_rows, db.rpc
    active = True
    async def rows(table, **kwargs):
        if table == 'morpheuswire_production_runs':
            context = ({'format': 'ms.director_runtime/v1', 'mode': 'ms.director'}
                if modern else {'review_policy': 'automatic_clear'})
            return [{'status': 'ready', 'context': context}] if active else []
        return await select(table, **kwargs)
    reservations = []
    async def call(name, payload):
        if name in {service.reservation_rpc, 'morpheuswire_reserve_generated_av_observation'}:
            reservations.append((name, payload))
            return await rpc('morpheuswire_reserve_av_observation', payload)
        return await rpc(name, payload)
    db.select_rows, db.rpc = rows, call
    original = await old._read(args['project_id'], args['user_id'], request['approval_reference'])
    authority = {key: original[key] for key in ('project_id', 'owner_user_id', 'run_id', 'source_reference',
        'revision_stamp', 'evidence_reference', 'recorded_at')}
    authority.update(format='ms.production_av_authorization/v1', actor='machine', policy='automatic_clear',
        reviewer_user_id=None, automatic_acceptance=False, request_profile_ids=[AV], evidence_sha256=EVIDENCE_SHA)
    if modern:
        authority.pop('policy')
        authority.pop('reviewer_user_id')
        authority.update(format='ms.generated_media_av_authorization/v1',
            director_input_reference={'artifact_id': str(uuid4())},
            request_reference={'artifact_id': str(uuid4())},
            media_attempt_id=str(uuid4()), video_decision_id=str(uuid4()),
            reviewer_user_id=None, lineage_case='historical_paid_recovery',
            decision_projection_canonical=None)
    ref = await service._put(args['project_id'], args['user_id'], authority, role='manifest')
    usage = db.attempt['usage_job_id']
    del db.attempt
    args['attempt_id'] = str(uuid4())
    try:
        await service.reserve(project_id=args['project_id'], user_id=args['user_id'], run_id=args['run_id'],
            attempt_id=args['attempt_id'], input_reference=request['input_reference'],
            approval_reference=ref.reference(), request_profile_id=AV, usage_job_id=usage,
            **({key: args[key] for key in ('job_id', 'fence_token', 'fence_version')} if modern else {}))
        result = await service.execute(**args)
        assert result['status'] == 'report_with_warnings'  # Paid malformed output stays unaccepted.
        active = False  # Recovery of paid output survives later policy closure.
        replacement = ProductionAVObservation(db, transport=old.transport)
        again = await replacement.execute(**args)
        assert again == result and calls == ['POST'] and len(db.settlements) == 1
        assert len(reservations) == 1
        assert reservations[0][0] == ('morpheuswire_reserve_generated_av_observation'
            if modern else 'morpheuswire_reserve_production_av_observation')
        if modern:
            assert reservations[0][1]['p_job_id'] == args['job_id']
        with pytest.raises(AVAuditError, match='no longer active'):
            await replacement._approval(args['project_id'], args['user_id'], args['run_id'], ref.reference(),
                request['source_reference'], for_submission=True)
    finally:
        await old.transport.aclose()
@pytest.mark.asyncio
async def test_worker_recovers_failed_audit_chain_without_repeating_paid_work():
    from types import SimpleNamespace
    from uuid import UUID, uuid5
    from pipeline.production.autonomous_av import observe_clip
    run = '11111111-1111-4111-8111-111111111111'
    first = str(uuid5(UUID(run), 'production-av:clip:request'))
    second = str(uuid5(UUID(first), 'av-input-repair/v1'))
    service = SimpleNamespace(execute=AsyncMock(side_effect=[{'status': 'provider_failed'},
        {'status': 'quality_report_ready', 'output_reference': {'artifact_id': 'report'}}]))
    runtime = SimpleNamespace(identity={'run_id': run}, fence={}, av_observer=service,
        context={'plan': {'contract_repair_call_cap': 2}}, _attempt_exists=AsyncMock(return_value=True))
    result = await observe_clip(runtime, artifact_reference={'artifact_id': 'clip'},
        input_reference={}, request_reference={'artifact_id': 'request'})
    assert result == {'status': 'ready', 'attempt_id': second, 'report_reference': {'artifact_id': 'report'}}
    assert [call.kwargs['attempt_id'] for call in service.execute.await_args_list] == [first, second]
    runtime.context['plan']['contract_repair_call_cap'] = 0
    service.execute.side_effect = [{'status': 'provider_failed'}]
    with pytest.raises(AVAuditError, match='exhausted'):
        await observe_clip(runtime, artifact_reference={'artifact_id': 'clip'},
            input_reference={}, request_reference={'artifact_id': 'request'})


def _moment_av_inputs():
    images = [dict(artifact_id='image'+str(i), sha256=str(i)*64,
                   media_type='image/png', durable_uri='supabase://assets/image'+str(i))
              for i in (1, 2)]
    task = {'CALL': {'selected_moment_video_contract': 'morpheus.selected_moment_video/v1',
                    'available_video_moments': [
                        {'decision_id': 'decision'+str(i), 'artifact_reference': image}
                        for i, image in enumerate(images, 1)]},
            'TARGET_CLIP': {'intent': {'format': 'morpheus.video_assignment/v1'}}}
    # The Director input only inspected a storyboard. The compiled request
    # preserves exact selected moment IDs and original renderer images.
    original = {'attachments': [{'artifact_id': 'storyboard', 'source_ids': []}]}
    request = {'selected_frame_ids': ['decision1', 'decision2'],
               'references': [images[0] | {'uri': 'https://signed.invalid/image1', 'role': 'opening_anchor'}]}
    return task, original, request, images


def test_modern_av_resolves_all_selected_original_moments_without_legacy_slots():
    from pipeline.production.autonomous_av import _clip_image_references
    task, original, request, images = _moment_av_inputs()
    assert _clip_image_references(task, original, request) == images


@pytest.mark.parametrize('fault', ['unknown', 'repeat', 'hash', 'foreign_renderer', 'missing_available', 'missing_uri'])
def test_modern_av_rejects_inexact_saved_frame_authority(fault):
    from pipeline.production.autonomous_av import _clip_image_references
    task, original, request, _ = _moment_av_inputs()
    if fault == 'unknown': request['selected_frame_ids'] = ['missing']
    elif fault == 'repeat': request['selected_frame_ids'] = ['decision1', 'decision1']
    elif fault == 'hash': request['references'][0]['sha256'] = 'f'*64
    elif fault == 'foreign_renderer': request['references'][0]['artifact_id'] = 'foreign'
    elif fault == 'missing_uri': del request['references'][0]['durable_uri']
    else: del task['CALL']['available_video_moments']
    with pytest.raises(AVAuditError, match='Exact selected original'):
        _clip_image_references(task, original, request)


def test_legacy_av_retains_explicit_required_frame_coverage():
    from pipeline.production.autonomous_av import _clip_image_references
    _, _, _, images = _moment_av_inputs()
    task = {'TARGET_CLIP': {'intent': {'required_frame_ids': ['required']}}}
    original = {'attachments': [images[0] | {'source_ids': ['selected']},
                                images[1] | {'source_ids': ['required']}]}
    request = {'references': [images[0]]}
    assert _clip_image_references(task, original, request) == images
    original['attachments'].pop()
    with pytest.raises(AVAuditError, match='Exact selected original'):
        _clip_image_references(task, original, request)
    del task['TARGET_CLIP']['intent']['required_frame_ids']
    with pytest.raises(AVAuditError, match='Exact selected original'):
        _clip_image_references(task, original, request)


@pytest.mark.asyncio
@pytest.mark.parametrize('selected', [[str(i) for i in range(11)], ['same', 'same'], [], [{}]])
async def test_uninspectable_clip_selection_blocks_before_budget_mutation(selected):
    from types import SimpleNamespace
    from pipeline.directing.runtime import DirectorRuntime
    from pipeline.directing.prompts import DirectorInputError
    runtime = DirectorRuntime.__new__(DirectorRuntime)
    runtime.client = SimpleNamespace(rpc=AsyncMock())
    with pytest.raises(DirectorInputError, match='before rendering'):
        await runtime._preflight_observer_budget(stage='clips', target='clip', revision={},
            director_id=str(uuid4()), media_id=str(uuid4()), media_maximum=1,
            request_reference={}, compiled={'selected_frame_ids': selected})
    runtime.client.rpc.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('projected', [False, True], ids=['original-decision', 'paid-decision-projection'])
async def test_modern_clip_av_submission_and_cold_recovery_keep_original_attempt(monkeypatch, projected):
    import json
    from types import SimpleNamespace
    from pipeline.production import autonomous_av
    task, original, request, images = _moment_av_inputs()
    original['task_json'] = json.dumps(task)
    request['timing'] = {'target_duration_ms': 5000}
    input_ref, request_ref = {'artifact_id': 'input'}, {'artifact_id': 'request'}
    projection_ref = {'artifact_id': 'projection'}
    projection = {'format': 'ms.video_decision_projection/v1', 'run_id': 'same-run',
                  'source_reference': {'artifact_id': 'original-paid-decision'}}
    published = []
    async def read(reference, role):
        if reference == projection_ref:
            assert role == 'manifest'
            return projection
        return original if reference == input_ref else request
    async def put(value):
        published.append(value)
        return {'artifact_id': 'manifest'+str(len(published))}
    prepare = AsyncMock(return_value={'evidence_reference': {'artifact_id': 'evidence'}})
    monkeypatch.setattr(autonomous_av, 'prepare_av_inputs', prepare)
    service = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={
        'status': 'quality_report_ready', 'output_reference': {'artifact_id': 'report'}}))
    media_id, decision_id = str(uuid4()), str(uuid4())
    async def rows(table, **kwargs):
        if table == 'morpheuswire_production_attempts':
            return [dict(id=media_id, target_id='clip-target', status='complete', outcome='delivered',
                input_manifest=request_ref, revision_stamp={}, actual_micro_usd=42,
                provider_request_id='original-paid-render')]
        if table == 'morpheuswire_production_video_decisions':
            return [dict(id=decision_id, input_reference=input_ref,
                decision_reference={'projection_reference': projection_ref} if projected else {})]
        if table == 'morpheuswire_av_commitments':
            return []
        raise AssertionError(table)
    runtime = SimpleNamespace(identity={'run_id': '11111111-1111-4111-8111-111111111111',
        'project_id': 'project', 'user_id': 'owner'}, fence={}, av_observer=service,
        context={'plan': {'contract_repair_call_cap': 1}, 'usage_job_id': 'usage'},
        _attempt_exists=AsyncMock(return_value=False), read=AsyncMock(side_effect=read),
        put=AsyncMock(side_effect=put), cloud=object(),
        client=SimpleNamespace(select_rows=AsyncMock(side_effect=rows)),
        runs=SimpleNamespace(get=AsyncMock(return_value={'status': 'ready', 'context': {
            'format': 'ms.director_runtime/v1', 'mode': 'ms.director'}}),
            budget=SimpleNamespace(snapshot=AsyncMock(return_value={'revision_stamp': {}}))),
        config={'recorded_at': '2026-10-04T00:00:00Z'}, _ensure_postpaid_affordability=AsyncMock())
    args = dict(artifact_reference={'artifact_id': 'paid_clip'}, input_reference=input_ref,
                request_reference=request_ref)
    result = await autonomous_av.observe_clip(runtime, **args)
    assert prepare.await_args.kwargs['image_references'] == images
    assert published[0]['inspected_image_references'] == images
    assert published[-1]['format'] == 'ms.generated_media_av_authorization/v1'
    assert published[-1]['media_attempt_id'] == media_id
    assert published[-1]['video_decision_id'] == decision_id
    assert published[-1]['lineage_case'] == 'historical_paid_recovery'
    assert published[-1]['decision_projection_canonical'] == (
        autonomous_av.canonical(projection).decode('utf-8') if projected else None)
    assert 'policy' not in published[-1] and 'review_policy' not in published[-1]
    assert service.reserve.await_args.kwargs['attempt_id'] == result['attempt_id']
    runtime._attempt_exists.return_value = True
    runtime.read.reset_mock()
    assert await autonomous_av.observe_clip(runtime, **args) == result
    runtime.read.assert_not_awaited()
    assert service.reserve.await_count == prepare.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('policy', [None, 'manual', 'automatic_clear'])
async def test_production_av_requires_exact_machine_policy_when_validating_authorization(policy):
    from types import SimpleNamespace
    from pipeline.directing.av_profiles import EVIDENCE
    authority = dict(format='ms.production_av_authorization/v1', project_id='project',
        owner_user_id='owner', run_id='run', source_reference={'artifact_id': 'clip'},
        request_profile_ids=[AV], actor='machine', reviewer_user_id=None,
        automatic_acceptance=False, evidence_sha256=EVIDENCE_SHA,
        evidence_reference={'artifact_id': 'evidence'})
    if policy is not None:
        authority['policy'] = policy
    service = ProductionAVObservation(SimpleNamespace(enabled=True), transport=None)
    service._read = AsyncMock(side_effect=[authority, EVIDENCE])
    args = ('project', 'owner', 'run', {'artifact_id': 'authorization'}, {'artifact_id': 'clip'})
    if policy == 'automatic_clear':
        assert await service._approval(*args, for_submission=False) == authority
    else:
        with pytest.raises(AVAuditError, match='Exact production audiovisual authorization'):
            await service._approval(*args, for_submission=False)
        assert service._read.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('row', [None, {'status': 'closed', 'context': {'review_policy': 'automatic_clear'}},
    {'status': 'pending_preparation', 'context': {'review_policy': 'automatic_clear'}},
    {'status': 'ready', 'context': {'review_policy': 'approval_required'}},
    {'status': 'ready', 'context': {'review_policy': 'unsupported'}},
    {'status': 'ready', 'context': {}}, {'status': 'ready', 'context': {'review_policy': 'automatic_clear'}}])
async def test_first_av_submission_requires_current_run_policy(row):
    from types import SimpleNamespace
    from pipeline.directing.av_profiles import EVIDENCE
    authority = dict(format='ms.production_av_authorization/v1', project_id='project',
        owner_user_id='owner', run_id='run', source_reference={'artifact_id': 'clip'},
        request_profile_ids=[AV], actor='machine', policy='automatic_clear', reviewer_user_id=None,
        automatic_acceptance=False, evidence_sha256=EVIDENCE_SHA,
        evidence_reference={'artifact_id': 'evidence'})
    client = SimpleNamespace(enabled=True, select_rows=AsyncMock(return_value=[row] if row else []))
    service = ProductionAVObservation(client, transport=None)
    service._read = AsyncMock(side_effect=[authority, EVIDENCE])
    args = ('project', 'owner', 'run', {'artifact_id': 'authorization'}, {'artifact_id': 'clip'})
    if row and row['status'] == 'ready' and row['context'].get('review_policy') == 'automatic_clear':
        assert await service._approval(*args, for_submission=True) == authority
    else:
        with pytest.raises(AVAuditError, match='no longer active'):
            await service._approval(*args, for_submission=True)
    assert client.select_rows.await_args.kwargs['filters'] == {
        'run_id': 'eq.run', 'project_id': 'eq.project', 'owner_user_id': 'eq.owner', 'limit': '1'}
