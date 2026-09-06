"""Paid invalid look evidence stays immutable; only an owner can request repair.

Cloud doubles exercise durable references. Pure preflight calls the published SDK.
No provider call, approval, or production cloud write occurs in these tests.
"""
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import intent_authoring as owner
from pipeline.directing import visual_preflight
from pipeline.directing import visual_preparation as visuals
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import digest
from pipeline.production.runs import ProductionRunError
from tests.test_ms_director_media import fixture
from tests.test_ms_production_runs import visual_review_setup
from tests.test_ms_story_owner import LIMITS, inputs
from tests.test_ms_visual_preparation import setup


def invalid_bible(bible=None):
    bible = deepcopy(bible or fixture('visual-bible'))
    bible.update(approval='draft', unresolved_decisions=[])
    bible['locks'] = [{'pointer': '/values/lighting_grammar', 'source_id': 'syn_fixture',
                       'reason': 'Preserve the authored lamp.'}]
    bible['overrides'] = [{'scope_id': 'scene_01', 'pointer': '/values/lighting_grammar',
                           'operation': 'append', 'value': 'Keep the exact authored lamp.', 'reason': 'Scene lighting.'}]
    return bible


@pytest.mark.asyncio
async def test_exact_sdk_preflight_reports_both_issues_without_approving_or_mutating():
    bible = invalid_bible()
    before = deepcopy(bible)
    checked = await visual_preflight.preflight_visual_bible(bible)
    assert not checked['valid'] and checked['bible_sha256'] == digest(bible)
    assert {item['code'] for item in checked['issues']} == {'LOOK_LOCKED', 'LOOK_APPEND'}
    assert bible == before and checked['automatic_acceptance'] is False


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [{'bible_sha256': 'a'*64}, {'valid': True}, {'automatic_acceptance': True}])
async def test_diagnostics_must_bind_exact_draft_and_cannot_claim_approval(monkeypatch, change):
    bible = invalid_bible()
    checked = await visual_preflight.preflight_visual_bible(bible)
    monkeypatch.setattr(visual_preflight, 'contract_call', AsyncMock(return_value={'result': {**checked, **change}}))
    with pytest.raises(DirectorInputError, match='exact unmodified draft'):
        await visual_preflight.preflight_visual_bible(bible)


@pytest.mark.asyncio
async def test_semantic_rejection_persists_exact_paid_text_and_separate_unapproved_candidate(monkeypatch):
    db, cloud, runtime, _ = await inputs(monkeypatch)
    prepared = await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
                                               runtime_context=runtime, limits=LIMITS)
    task = json.loads(prepared.assembled.task_json)
    task['OWNER_REQUEST']['phase'] = 'visuals'
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps(task)))
    bible = invalid_bible()
    checked = await visual_preflight.preflight_visual_bible(bible)
    raw = ' { "status": "ready", "result": ' + json.dumps(bible) + ' }\n'
    receipt = {'status': 'rejected', 'result': None, 'raw_response': raw, 'draft_result': bible,
               'diagnostic': {'code': 'INVALID_LOOK_SEMANTICS', 'preflight': checked}}
    monkeypatch.setattr(owner, 'contract_call', AsyncMock(return_value={'result': receipt}))
    saved = await owner.accept_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
                                           prepared=prepared, raw_response=raw)
    assert saved['status'] == 'rejected' and saved['result_reference'] is None
    _, receipt_raw = await cloud.read(project_id='test-project', user_id=db.user,
                                      artifact_id=saved['receipt_reference']['artifact_id'])
    _, draft_raw = await cloud.read(project_id='test-project', user_id=db.user,
                                    artifact_id=saved['draft_reference']['artifact_id'])
    assert json.loads(receipt_raw) == receipt and json.loads(draft_raw) == bible
    assert json.loads(receipt_raw)['raw_response'] == raw


@pytest.mark.asyncio
async def test_repair_preparation_and_cold_restoration_preserve_exact_diagnostics_and_rejected_draft(monkeypatch):
    db, cloud, runtime, _ = await inputs(monkeypatch)
    bible = invalid_bible()
    checked = await visual_preflight.preflight_visual_bible(bible)
    runtime.update(phase='visuals', rejected_visual_draft=bible, visual_repair_diagnostics=checked,
                   owner_review_reason='Retain the lamp; remove conflicting scene instructions.')
    async def prepare(request):
        assert request['operation'] == 'prepare_visual_development'
        return {'result': {'phase': 'visuals', 'request_id': 'repair-owner', 'instruction': 'Source-owned draft only.',
                           'response_schema': {}, 'task': {'runtime_context': request['context']['runtime_context'],
                                                           'context_manifest': {'revision': {'board_revision': 'board'}}}}}
    monkeypatch.setattr(owner, 'contract_call', AsyncMock(side_effect=prepare))
    prepared = await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
                                               runtime_context=runtime, limits=LIMITS)
    saved = (await cloud.put(project_id='test-project', user_id=db.user, role='manifest', media_type='application/json',
                             content=json.dumps(prepared.record()).encode())).reference()
    restored = await owner.restore_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
                                               input_reference=saved, limits=LIMITS)
    assert restored.record() == prepared.record()
    bound = json.loads(restored.assembled.task_json)['OWNER_REQUEST']['task']['runtime_context']
    assert bound['visual_repair_diagnostics'] == checked and bound['rejected_visual_draft'] == bible
    assert 'do not clear locks or approve the draft' in restored.assembled.instruction
    runtime['visual_repair_diagnostics'] = {**checked, 'bible_sha256': 'a'*64}
    with pytest.raises(DirectorInputError, match='changed before owner preparation'):
        await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
                                        runtime_context=runtime, limits=LIMITS)


@pytest.mark.asyncio
@pytest.mark.parametrize('invalid,purpose', [(True, 'contract_repair'), (False, 'semantic_replan')])
async def test_explicit_rejection_selects_repair_purpose_without_promotion_or_dispatch(monkeypatch, invalid, purpose):
    runtime, row, _, _ = await setup(monkeypatch, 'rejected')
    runtime.context['plan']['repair_hold_micro_usd'] = 1_000_000
    candidate = await runtime.read(row['candidate_reference'], 'manifest')
    bible = await runtime.read(candidate['visual_bible_reference'], 'look')
    if invalid:
        bible = invalid_bible(bible)
        candidate['visual_bible_reference'] = await runtime.put(bible, 'look')
        row['candidate_reference'] = await runtime.put(candidate)
    assert await visuals.consume_visual_review(runtime) is None
    assert runtime.repair['purpose'] == purpose
    assert runtime.repair['look_preflight']['valid'] is (not invalid)
    assert await runtime.read(candidate['visual_bible_reference'], 'look') == bible
    visuals._attach.assert_not_awaited()
    assert 'visual_bible' not in runtime.context['refs']
    # A fresh runtime uses this exact review ID, preserving the paid repair identity.
    assert runtime.repair['id'] == row['id']


@pytest.mark.asyncio
async def test_repair_cannot_use_replaced_catalog_or_foreign_reviewer(monkeypatch):
    runtime, row, _, _ = await setup(monkeypatch, 'rejected')
    runtime.context['plan']['repair_hold_micro_usd'] = 1
    candidate = await runtime.read(row['candidate_reference'], 'manifest')
    candidate['catalog_reference'] = {'artifact_id': 'substituted'}
    row['candidate_reference'] = await runtime.put(candidate)
    with pytest.raises(DirectorInputError, match='exact frozen draft'):
        await visuals.consume_visual_review(runtime)
    assert runtime.repair is None


@pytest.mark.asyncio
@pytest.mark.parametrize('invalid,purpose,capacity_failure', [
    (True, 'contract_repair', False), (False, 'semantic_replan', False), (False, 'contract_repair', True)])
async def test_claimed_preparation_forwards_exact_review_and_reserves_correct_bounded_purpose(monkeypatch, invalid, purpose, capacity_failure):
    runtime, row, _, _ = await setup(monkeypatch, 'rejected')
    refs, revision = runtime.context['refs'], runtime.context['revision_stamp']
    candidate = await runtime.read(row['candidate_reference'], 'manifest')
    bible = await runtime.read(candidate['visual_bible_reference'], 'look')
    if invalid:
        bible = invalid_bible(bible)
    if capacity_failure:
        bible['values']['lighting_grammar'] = ['Preserve the exact lamp. ' * 250]
    if invalid or capacity_failure:
        candidate['visual_bible_reference'] = await runtime.put(bible, 'look')
        row['candidate_reference'] = await runtime.put(candidate)
    refs.update(source=await runtime.put({}, 'source'), graph=await runtime.put({'nodes': []}, 'graph'))
    authorization = {'format': 'ms.authoring_authorization/v1', 'project_id': runtime.identity['project_id'],
                     'owner_user_id': runtime.identity['user_id'], 'revision_stamp': revision, 'approval': 'approved',
                     'scope': 'full-feature', 'frame_policy': deepcopy(owner.FRAME_POLICY), 'clip_policy': deepcopy(owner.CLIP_POLICY),
                     'approved_omission_chr_ids': [], 'permitted_treatments_by_chr': {}, 'reason': 'Preserve all source facts.'}
    refs['authoring_authorization'] = await runtime.put(authorization)
    runtime.context.update(plan=fixture('budget'), usage_job_id='usage-job')
    from tests.test_ms_executor_config import config_fixture
    refs['executor_config'] = await runtime.put(config_fixture())
    runtime.context['plan']['repair_hold_micro_usd'] = 1_000_000
    runtime.directors, runtime.config = {'frames': SimpleNamespace(transport=object())}, {}
    runtime._attempt_exists = AsyncMock(return_value=False)
    runtime.attempt_id = AsyncMock(return_value='attempt')
    paid = SimpleNamespace(reserve=AsyncMock(), execute=AsyncMock(return_value={'status': 'awaiting_same_response'}))
    monkeypatch.setattr(owner, 'PaidStoryOwner', lambda *args, **kw: paid)
    monkeypatch.setattr('pipeline.directing.executor_config.director_route', lambda _: 'exact-test-route')
    prepared = SimpleNamespace(record=lambda: {'format': 'test-owner-input'})
    prepare = AsyncMock(return_value=prepared)
    monkeypatch.setattr(owner, 'prepare_story_owner', prepare)
    monkeypatch.setattr(owner, '_finish_owner', AsyncMock(return_value={'status': 'awaiting_provider'}))
    assert (await owner.prepare_claimed_production(runtime))['status'] == 'awaiting_provider'
    bound = prepare.await_args.kwargs['runtime_context']
    assert bound['rejected_visual_draft'] == bible and bound['owner_review_reason'] == row['reason']
    assert bound['owner_preparation_instruction'] == authorization['reason']
    assert ('visual_repair_diagnostics' in bound) is invalid
    assert ('visual_renderer_repair_diagnostics' in bound) is capacity_failure
    assert bound['renderer_prompt_constraints']['executor_reference'] == refs['executor_config']
    if invalid:
        assert bound['visual_repair_diagnostics'] == runtime.repair['look_preflight']
    assert paid.reserve.await_args.kwargs['purpose'] == purpose
    assert paid.reserve.await_args.kwargs['repair'] is True
    assert paid.reserve.await_args.kwargs['usage_job_id'] == 'usage-job'


@pytest.mark.asyncio
async def test_api_approval_rechecks_sdk_semantics_even_with_no_unresolved_choices():
    db, runs, row, review, candidate, bible, _, put = await visual_review_setup()
    bible = invalid_bible(bible)
    candidate['visual_bible_reference'] = await put(bible, 'look')
    review['candidate_reference'] = await put(candidate, 'manifest')
    checked = await runs.look_review(project_id='test-project', user_id=db.user, row=review,
                                     context={**row['context'], 'plan': db.plan})
    assert checked['visual_bible'] == bible and not checked['look_preflight']['valid']
    db.rpc.reset_mock()
    with pytest.raises(ProductionRunError, match='Request visual changes'):
        await runs.review(project_id='test-project', user_id=db.user, run_id=row['run_id'], review_id=review['id'],
                          revision_stamp=review['revision_stamp'], decision='approved', reason='Inspect exact draft')
    db.rpc.assert_not_awaited()


@pytest.mark.asyncio
async def test_paid_semantic_failure_publishes_repair_only_review_without_reserving(monkeypatch):
    bible, revision = invalid_bible(), fixture('context')['revision']
    checked = await visual_preflight.preflight_visual_bible(bible)
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps({'OWNER_REQUEST': {'task': {
        'runtime_context': {'bible_id': bible['bible_id'], 'revision_stamp': revision}}}})))
    monkeypatch.setattr(owner, 'restore_story_owner', AsyncMock(return_value=prepared))
    receipt = {'status': 'rejected', 'result_reference': None, 'draft_reference': {'artifact_id': 'bible'},
               'receipt_reference': {'artifact_id': 'receipt'}, 'look_preflight': checked}
    monkeypatch.setattr(owner, 'accept_story_owner', AsyncMock(return_value=receipt))
    objects = {'request': {'input_reference': {'artifact_id': 'input'}}, 'sources': {'component_names': {}},
               'response': {'status': 'completed', 'model': 'grok-4.6', 'output': [
            {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': '{}'}]}]}}
    async def read(reference, role):
        return objects[reference['artifact_id']]
    runtime = SimpleNamespace(identity={'project_id': 'project', 'user_id': 'user', 'run_id': 'run'}, fence={},
                              cloud=object(), limits=SimpleNamespace(images=LIMITS), read=read,
                              context={'refs': {'catalog_draft': {'artifact_id': 'catalog'}, 'catalog_sources': {'artifact_id': 'sources'}}},
                              put=AsyncMock(return_value={'artifact_id': 'candidate'}), id=lambda *args: 'review',
                              runs=SimpleNamespace(publish_review=AsyncMock()), result=lambda status, **kw: {'status': status, **kw},
                              _pending=AsyncMock(return_value={'status': 'needs_input'}))
    paid = {'status': 'needs_input', 'attempt': {'status': 'complete', 'tariff_snapshot': {'model': 'grok-4.6'},
                                                 'input_manifest': {'artifact_id': 'request'}, 'response_manifest': {'artifact_id': 'response'}}}
    unchanged = deepcopy(paid)
    result = await owner._finish_owner(runtime, None, paid, 'visuals', 'authoring_visuals')
    assert result['status'] == 'pending_review' and result['target_id'] == bible['bible_id']
    candidate = runtime.put.await_args.args[0]
    assert candidate['repair_only'] and candidate['look_preflight'] == checked
    assert candidate['visual_bible_reference'] == receipt['draft_reference']
    assert paid == unchanged
    runtime.runs.publish_review.assert_awaited_once()
    runtime._pending.assert_not_awaited()
    objects['response']['model'] = 'wrong-model'
    runtime.runs.publish_review.reset_mock()
    assert (await owner._finish_owner(runtime, None, paid, 'visuals', 'authoring_visuals'))['status'] == 'needs_input'
    runtime.runs.publish_review.assert_not_awaited()
