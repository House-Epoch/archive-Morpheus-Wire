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
from tests.test_ms_story_owner import LIMITS, inputs
from tests.test_ms_visual_preparation import setup


@pytest.mark.asyncio
@pytest.mark.parametrize('unresolved', [False, True])
async def test_saved_visual_owner_result_promotes_only_resolved_draft(monkeypatch, unresolved):
    runtime, _, _ = await setup(monkeypatch)
    runtime.context['run_id'] = runtime.identity['run_id']
    draft = deepcopy(fixture('visual-bible'))
    draft.update(approval='draft', unresolved_decisions=(['Unresolved source conflict'] if unresolved else []))
    draft_ref = await runtime.put(draft, 'look')
    receipt_ref = await runtime.put({'status': 'accepted', 'result': draft}, 'observation')
    response_ref = await runtime.put({'status': 'completed', 'model': 'test-model', 'output': [
        {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': '{}'}]}]}, 'observation')
    input_ref = await runtime.put({'input_reference': {'artifact_id': 'prepared'}}, 'manifest')
    paid = {'status': 'authoring_ready', 'attempt': {'input_manifest': input_ref,
        'response_manifest': response_ref, 'tariff_snapshot': {'model': 'test-model'}}}
    prepared = SimpleNamespace(assembled=SimpleNamespace(task_json=json.dumps({'OWNER_REQUEST': {'phase': 'visuals'}})))
    monkeypatch.setattr(owner, 'restore_story_owner', AsyncMock(return_value=prepared))
    monkeypatch.setattr(owner, 'accept_story_owner', AsyncMock(return_value={
        'status': 'accepted', 'result_reference': draft_ref, 'receipt_reference': receipt_ref}))
    next_step = AsyncMock(return_value={'status': 'continued'})
    attached = AsyncMock()
    monkeypatch.setattr(owner, 'prepare_claimed_production', next_step)
    monkeypatch.setattr(owner, '_attach', attached)
    result = await owner._finish_owner(runtime, object(), paid, 'visuals', 'authoring_visuals')
    assert result == {'status': 'continued'}
    if unresolved:
        attached.assert_not_awaited()
        assert next_step.await_args.kwargs['visual_resolution_repair'] == {
            'draft_reference': draft_ref, 'unresolved_decisions': draft['unresolved_decisions']}
    else:
        approved_ref = attached.await_args.args[1]['visual_bible']
        decision_ref = attached.await_args.args[1]['visual_decision']
        assert await runtime.read(approved_ref, 'look') == {**draft, 'approval': 'approved'}
        decision = await runtime.read(decision_ref, 'manifest')
        assert decision['draft_reference'] == draft_ref
        assert decision['approved_reference'] == approved_ref
        assert decision['receipt_reference'] == receipt_ref
        assert decision['run_id'] == runtime.context['run_id']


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
