"""Cloud identity/decision tests; synthetic paid receipts do not prove live quality."""
import hashlib
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import intent_authoring as owner
from pipeline.directing import machine_visual_review as machine
from pipeline.directing import visual_preparation as visuals
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.artifacts import CloudArtifacts
from pipeline.storyatom.contracts import contract_call
from tests.test_ms_director_media import fixture, pixels
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_paid_director import route
from tests.test_ms_visual_preparation import setup
from tests.test_ms_visual_semantic_repair import invalid_bible


async def saved_look(monkeypatch, problem=None):
    runtime, row, plate, _ = await setup(monkeypatch, 'pending')
    runtime.context.update(review_policy='automatic_clear')
    # Amendments intentionally preserve the original budget plan policy.
    runtime.context['plan'].update(review_policy='human_every_frame')
    runtime.fence = {'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 7}
    row.update(reviewer_user_id=None, reason=None)
    candidate = await runtime.read(row['candidate_reference'], 'manifest')
    bible = await runtime.read(candidate['visual_bible_reference'], 'look')
    if problem == 'semantics':
        bible = invalid_bible(bible)
    elif problem == 'append_schema':
        bible['values']['lighting_grammar'] = 'dramatic side lighting'
        bible['values']['camera_grammar'] = 'handheld'
    elif problem == 'unresolved':
        bible['unresolved_decisions'] = ['Resolve the source-bound visual choice.']
    elif problem == 'capacity':
        bible['values']['lighting_grammar'] = ['Preserve the exact lamp. ' * 250]
        runtime.context['plan'].update(video_enabled=True, video_attempt_cap=3, generated_video_ms_cap=30_000, delivered_video_ms_cap=30_000)
        runtime.context['refs']['executor_config'] = await runtime.put(config_fixture())
    candidate['visual_bible_reference'] = await runtime.put(bible, 'look')
    request = {'phase': 'visuals', 'request_id': 'owner_test', 'task': {'runtime_context': {
        'bible_id': bible['bible_id'], 'revision_stamp': candidate['revision_stamp'],
        'catalog_draft_reference': candidate['catalog_reference']}}}
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps({'OWNER_REQUEST': request})))
    # Whitespace must survive SDK acceptance; parsed-envelope equality is insufficient.
    raw = ' { "result": ' + json.dumps(bible) + ', "status": "ready" }\n'
    receipt = {'format': 'storyatom.visual_authoring_receipt/v1', 'request_id': 'owner_test',
        'raw_response': raw, 'raw_response_sha256': hashlib.sha256(raw.encode()).hexdigest(),
        'status': 'rejected' if problem == 'semantics' else 'accepted',
        'result': None if problem == 'semantics' else bible}
    if problem == 'semantics':
        receipt['draft_result'] = bible
    response = {'id': 'paid_response_1', 'status': 'completed', 'model': 'grok-4.6', 'output': [
        {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': raw}]}]}
    candidate.update(owner_attempt_id=str(uuid4()), receipt_reference=await runtime.put(receipt, 'observation'))
    row['candidate_reference'] = await runtime.put(candidate)
    input_ref = await runtime.put({'task_json': prepared.assembled.task_json})
    attempt = {'id': candidate['owner_attempt_id'], 'run_id': runtime.identity['run_id'],
        'status': 'complete', 'outcome': 'delivered', 'category': 'agent', 'target_id': 'owner_test:owner',
        'input_manifest': await runtime.put({'input_reference': input_ref}),
        'response_manifest': await runtime.put(response, 'observation'),
        'artifact_id': (await runtime.put(json.loads(raw), 'observation'))['artifact_id'],
        'provider_request_id': response['id'], 'tariff_snapshot': {'model': response['model']}}
    original_select = runtime.client.select_rows

    async def select(table, *, filters, columns=None):
        if table == 'morpheuswire_production_attempts':
            return [deepcopy(attempt)]
        return await original_select(table, filters=filters, columns=columns)

    runtime.client.select_rows = select
    restore = AsyncMock(return_value=(prepared, None))
    monkeypatch.setattr(owner.PaidStoryOwner, '_restore', restore)

    async def sdk(value):
        assert value['operation'] == 'accept_visual_development'
        assert value['prepared'] == request and value['raw_response'] == raw
        return {'result': deepcopy(receipt)}

    monkeypatch.setattr(machine, 'contract_call', AsyncMock(side_effect=sdk))
    journal = {}

    async def rpc(name, params):
        assert name == 'morpheuswire_record_machine_look_verdict'
        assert json.loads(params['p_owner_response_canonical']) == response
        assert json.loads(params['p_receipt_canonical']) == receipt
        assert json.loads(params['p_visual_bible_canonical']) == bible
        verdict = json.loads(params['p_verdict_canonical'])
        # The database compares the entire v1 document, including on replay.
        # Runtime-only classification must not change these immutable bytes.
        assert set(verdict) == {
            'format', 'verdict_id', 'run_id', 'project_id', 'owner_user_id', 'stage', 'target_id',
            'revision_stamp', 'candidate_reference', 'receipt_reference', 'owner_attempt_id',
            'policy', 'decision', 'actor', 'reviewer_user_id', 'reason', 'look_preflight',
            'renderer_capacity', 'unresolved_decisions', 'promoted_refs'}
        result = {'id': params['p_verdict_id'], 'verdict': verdict, 'verdict_reference': params['p_verdict_reference']}
        if result['id'] in journal:
            assert journal[result['id']] == result
        journal[result['id']] = result
        return deepcopy(result)

    runtime.client.rpc = AsyncMock(side_effect=rpc)
    return runtime, row, candidate, bible, receipt, attempt, plate, journal


@pytest.mark.asyncio
async def test_valid_machine_look_promotes_exact_plates_without_owner_approval(monkeypatch):
    runtime, row, candidate, _, _, _, _, journal = await saved_look(monkeypatch)
    untouched = deepcopy(row)
    assert await visuals.consume_visual_review(runtime) is None
    assert row == untouched and row['decision'] == 'pending' and row['reviewer_user_id'] is None
    verdict = next(iter(journal.values()))['verdict']
    assert verdict['actor'] == 'machine' and verdict['reviewer_user_id'] is None
    assert verdict['decision'] == 'accept' and verdict['promoted_refs'] == {
        key: runtime.context['refs'][key] for key in ('visual_bible', 'catalog', 'looks')}
    assert (await runtime.read(candidate['visual_bible_reference'], 'look'))['approval'] == 'draft'
    assert runtime.repair is None
    # Completion re-entry needs neither a provider call nor another decision.
    assert await visuals.consume_visual_review(runtime) is None
    runtime.client.rpc.assert_awaited_once()


@pytest.mark.asyncio
async def test_blocking_look_machine_repair_is_stable_after_discarding_scratch(monkeypatch):
    runtime, row, candidate, bible, _, _, _, journal = await saved_look(monkeypatch, 'append_schema')
    assert await visuals.consume_visual_review(runtime) is None
    first = deepcopy(runtime.repair)
    assert first['actor'] == 'machine' and first['purpose'] == 'contract_repair'
    assert first['candidate'] == candidate and first['id'] != row['id']
    assert first['repair_causes'] == ['visual_schema_invalid']
    assert first['repairability'] == 'machine_repairable'
    assert 'visual_bible' not in runtime.context['refs']
    assert next(iter(journal.values()))['verdict']['promoted_refs'] == {}
    runtime.cloud = CloudArtifacts(runtime.client, namespace=runtime.cloud.namespace)
    runtime.repair = None
    assert await visuals.consume_visual_review(runtime) is None
    assert runtime.repair == first and len(journal) == 1
    assert await runtime.read(candidate['visual_bible_reference'], 'look') == bible
    visuals._attach.assert_not_awaited()


@pytest.mark.asyncio
async def test_current_spend_auth_without_repair_hold_allows_schema_repair(monkeypatch):
    runtime, *_ = await saved_look(monkeypatch, 'append_schema')
    runtime.context['plan'].pop('repair_hold_micro_usd', None)
    assert runtime.context['plan']['format'] == 'ms.spend_authorization/v1'
    assert await visuals.consume_visual_review(runtime) is None
    assert runtime.repair['purpose'] == 'contract_repair'
    assert runtime.repair['repairability'] == 'machine_repairable'


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['locks', 'unresolved'])
async def test_valid_repair_cannot_silently_change_owner_decisions(monkeypatch, change):
    runtime, row, candidate, bible, *_ = await saved_look(monkeypatch)
    previous = deepcopy(bible)
    if change == 'locks':
        previous['locks'] = [{'pointer': '/values/palette', 'reason': 'Owner locked palette'}]
    else:
        previous['unresolved_decisions'] = ['Owner must choose the lighting.']
    previous_candidate = {**candidate, 'visual_bible_reference': await runtime.put(previous, 'look')}
    candidate['replaces_candidate_reference'] = await runtime.put(previous_candidate)
    row['candidate_reference'] = await runtime.put(candidate)
    result = await visuals.consume_visual_review(runtime)
    assert result['status'] == 'needs_input'
    assert result['reason'] == 'automatic_look_repair_requires_input'
    assert result['diagnostic_reference']
    assert 'visual_bible' not in runtime.context['refs']
    visuals._attach.assert_not_awaited()
    runtime.client.rpc.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('problem,reason', [
    ('unresolved', 'automatic_look_repair_requires_input'),
    ('capacity', 'automatic_look_repair_capability_blocked'),
    ('semantics', 'automatic_look_repair_requires_input'),
])
async def test_non_machine_look_failures_stop_without_burning_repair(monkeypatch, problem, reason):
    runtime, *_ = await saved_look(monkeypatch, problem)
    result = await visuals.consume_visual_review(runtime)
    assert result['status'] == 'needs_input' and result['reason'] == reason
    assert runtime.repair is None
    visuals._attach.assert_not_awaited()


@pytest.mark.asyncio
async def test_machine_look_without_approved_repair_allowance_stops_with_exact_diagnostic(monkeypatch):
    runtime, *_ = await saved_look(monkeypatch, 'append_schema')
    runtime.context['plan'] = {
        'budget_revision': 'legacy-1', 'tariff_revision': 'tariff-1',
        'authorized_micro_usd': 100, 'repair_hold_micro_usd': 0,
    }
    result = await visuals.consume_visual_review(runtime)
    assert result['reason'] == 'automatic_look_repair_budget_exhausted'
    assert result['diagnostic_reference'] and runtime.repair is None
    visuals._attach.assert_not_awaited()


@pytest.mark.asyncio
async def test_explicit_owner_intervention_keeps_its_reason_under_automatic_policy(monkeypatch):
    runtime, row, *_ = await saved_look(monkeypatch)
    row.update(decision='rejected', reviewer_user_id=runtime.identity['user_id'],
        reason='Use the softer dusk treatment permitted by my brief.')
    assert await visuals.consume_visual_review(runtime) is None
    assert runtime.repair['id'] == row['id'] and runtime.repair['reason'] == row['reason']
    assert runtime.repair['purpose'] == 'semantic_replan'
    runtime.client.rpc.assert_not_awaited()
    visuals._attach.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('problem', ['missing_identity', 'unsettled', 'wrong_run', 'wrong_target',
    'wrong_model', 'wrong_provider', 'wrong_envelope', 'wrong_receipt', 'changed_plate'])
async def test_machine_look_rejects_substituted_or_unsettled_evidence(monkeypatch, problem):
    runtime, row, candidate, _bible, receipt, attempt, plate, journal = await saved_look(monkeypatch)
    if problem == 'missing_identity':
        candidate.pop('owner_attempt_id')
    elif problem == 'unsettled':
        attempt['status'] = 'submitted'
    elif problem == 'wrong_run':
        attempt['run_id'] = str(uuid4())
    elif problem == 'wrong_target':
        attempt['target_id'] = 'other_owner:owner'
    elif problem == 'wrong_model':
        attempt['tariff_snapshot']['model'] = 'other-model'
    elif problem == 'wrong_provider':
        attempt['provider_request_id'] = 'another-response'
    elif problem == 'wrong_envelope':
        attempt['artifact_id'] = (await runtime.put({'different': True}, 'observation'))['artifact_id']
    elif problem == 'wrong_receipt':
        candidate['receipt_reference'] = await runtime.put({**receipt, 'raw_response': '{}'}, 'observation')
    else:
        artifact, _ = await runtime.cloud.read(project_id=runtime.identity['project_id'],
            user_id=runtime.identity['user_id'], artifact_id=plate.artifact_id)
        runtime.client.objects[artifact.bucket + '/' + artifact.object_key] = b'changed'
    row['candidate_reference'] = await runtime.put(candidate)
    with pytest.raises((DirectorInputError, RuntimeError)):
        await visuals.consume_visual_review(runtime)
    assert not journal
    visuals._attach.assert_not_awaited()


@pytest.mark.asyncio
async def test_machine_look_journal_failure_cannot_promote(monkeypatch):
    runtime, *_ = await saved_look(monkeypatch)
    runtime.client.rpc = AsyncMock(side_effect=RuntimeError('stale fence'))
    with pytest.raises(RuntimeError, match='stale fence'):
        await visuals.consume_visual_review(runtime)
    assert 'visual_bible' not in runtime.context['refs']
    visuals._attach.assert_not_awaited()


@pytest.mark.asyncio
async def test_cold_retry_after_journal_before_attach_preserves_exact_promoted_bytes(monkeypatch):
    runtime, _, _, _, _, _, _, journal = await saved_look(monkeypatch)
    original_contract = visuals.contract_call

    async def resolve(request):
        result = await original_contract(request)
        if request['operation'] == 'resolve_look':
            result['result']['snapshot_id'] = request['context']['snapshot_id']
        return result

    monkeypatch.setattr(visuals, 'contract_call', resolve)
    runtime.repair = {'id': str(uuid4())}
    original_attach = visuals._attach
    monkeypatch.setattr(visuals, '_attach', AsyncMock(side_effect=RuntimeError('lost worker after journal')))
    with pytest.raises(RuntimeError, match='lost worker'):
        await visuals.consume_visual_review(runtime)
    assert len(journal) == 1 and 'visual_bible' not in runtime.context['refs']
    runtime.cloud = CloudArtifacts(runtime.client, namespace=runtime.cloud.namespace)
    runtime.repair = None
    monkeypatch.setattr(visuals, '_attach', original_attach)
    assert await visuals.consume_visual_review(runtime) is None
    assert len(journal) == 1


@pytest.mark.asyncio
async def test_real_sdk_paid_request_and_cold_machine_look_chain(monkeypatch):
    """Real SDK, paid manifest restore and original pixels; only DB/provider facts are synthetic."""
    from pipeline.directing.paid import request_for

    runtime, row, _, catalog = await setup(monkeypatch, 'pending')
    monkeypatch.setattr(visuals, 'contract_call', contract_call)
    runtime.context.update(review_policy='automatic_clear', plan=fixture('budget'))
    runtime.fence = {'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 3}
    row.update(reviewer_user_id=None, reason=None)
    project, user = runtime.identity['project_id'], runtime.identity['user_id']
    plate = await runtime.cloud.put(project_id=project, user_id=user, role='identity',
        media_type='image/png', content=pixels('blue', (512, 512)))
    first = catalog['entries'][0]['variants'][0]['assets'][0]
    first.update(artifact=plate.reference(), width=512, height=512)
    refs = runtime.context['refs']
    refs['executor_config'] = await runtime.put(config_fixture())
    refs['catalog_draft'] = await runtime.put(catalog, 'catalog')
    text = 'Mara notices the key at the counter.'
    grid = {'format': 'storyatom.grid/v1.5', 'files': ['source.txt'], 'assets': [],
        'rows': [{'r': 1, 'indent': 0, 'text': text.ljust(72), 'file': 'source.txt'}]}
    refs['source'] = await runtime.put({'format': 'ms.production_source/v1', 'text': text,
        'grid': grid, 'source_sha256': hashlib.sha256(text.encode()).hexdigest()}, 'source')
    candidate = await runtime.read(row['candidate_reference'], 'manifest')
    bible = await runtime.read(candidate['visual_bible_reference'], 'look')
    bible['reference_artifact_ids'] = [plate.artifact_id]
    known = set(bible['source_ids']) | {'chr_0001', 'scene_01', 'cast_mara'}
    refs['graph'] = await runtime.put({'nodes': [
        {'cid': cid, 'scope': 'full-feature', 'fields': {}} for cid in sorted(known)]}, 'graph')
    bound = {'format': 'storyatom.director_runtime/v1', 'phase': 'visuals', 'project_id': project,
        'scope': 'full-feature', 'revision_stamp': runtime.context['revision_stamp'],
        'source_reference': refs['source'], 'graph_reference': refs['graph'],
        'request_id': 'owner_real_sdk', 'bible_id': bible['bible_id'], 'context_manifest_id': 'context_real_sdk',
        'budget_plan': runtime.context['plan'], 'catalog_draft_reference': refs['catalog_draft'],
        'reference_images': [{'reference': plate.reference(), 'source_ids': ['cast_mara']}]}
    prepared = await owner.prepare_story_owner(cloud=runtime.cloud, project_id=project, user_id=user,
        runtime_context=bound, limits=runtime.limits.images)
    input_ref = await runtime.put(prepared.record())
    model_route = route()
    paid_request = request_for(prepared, input_ref, model_route)
    raw = ' ' + json.dumps({'request_id': bound['request_id'], 'status': 'ready', 'result': bible,
        'missing_ids': [], 'errors': [], 'decision_summary': 'Complete source-bound visual draft.'}) + '\n'
    receipt = await owner.accept_story_owner(cloud=runtime.cloud, project_id=project, user_id=user,
        prepared=prepared, raw_response=raw)
    assert receipt['status'] == 'accepted'
    candidate.update(owner_attempt_id=str(uuid4()), receipt_reference=receipt['receipt_reference'],
        visual_bible_reference=receipt['result_reference'], catalog_reference=refs['catalog_draft'])
    row['candidate_reference'] = await runtime.put(candidate)
    response = {'id': 'synthetic_paid_response', 'status': 'completed', 'model': model_route.model,
        'output': [{'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': raw}]}]}
    attempt = {'id': candidate['owner_attempt_id'], 'run_id': runtime.identity['run_id'], 'status': 'complete',
        'outcome': 'delivered', 'category': 'agent', 'target_id': paid_request.record['target_id'],
        'revision_stamp': runtime.context['revision_stamp'], 'request_digest': paid_request.record['request_digest'],
        'input_manifest': await runtime.put(paid_request.record),
        'response_manifest': await runtime.put(response, 'observation'), 'provider_request_id': response['id'],
        'artifact_id': (await runtime.put(json.loads(raw), 'observation'))['artifact_id'],
        'tariff_snapshot': model_route.tariff.reservation_snapshot(model_route.maximum_quantities())}
    original_select = runtime.client.select_rows

    async def select(table, *, filters, columns=None):
        return [attempt] if table == 'morpheuswire_production_attempts' else await original_select(table, filters=filters, columns=columns)

    runtime.client.select_rows = select

    async def record(name, params):
        assert name == 'morpheuswire_record_machine_look_verdict'
        verdict = json.loads(params['p_verdict_canonical'])
        assert json.loads(params['p_receipt_canonical'])['raw_response'] == raw
        return {'id': verdict['verdict_id'], 'verdict': verdict, 'verdict_reference': params['p_verdict_reference']}

    runtime.client.rpc = AsyncMock(side_effect=record)
    runtime.cloud = CloudArtifacts(runtime.client, namespace=runtime.cloud.namespace)
    assert await visuals.consume_visual_review(runtime) is None
    assert runtime.repair is None
    promoted = await runtime.read(refs['visual_bible'], 'look')
    assert promoted == {**bible, 'approval': 'approved'}
    assert row['reviewer_user_id'] is None and row['decision'] == 'pending'
    assert runtime.client.rpc.await_count == 1
