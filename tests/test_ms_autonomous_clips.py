"""Synthetic cloud and worker boundaries; no live provider-quality claims."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.production.clips import ClipAcceptanceError
from pipeline.production.machine_reviews import take_verdict
from tests.test_ms_clip_acceptance import setup_acceptance
from tests.test_ms_director_runtime import setup_runtime
from tests.test_ms_machine_reviews import difference


@pytest.mark.asyncio
async def test_machine_clip_retains_warnings_and_exact_delivery_and_rejects_changed_binding(monkeypatch):
    db, service, options, put, observation, evidence, attempts, _, _, state = await setup_acceptance(monkeypatch)
    state['lane']['review_policy'] = 'automatic_clear'
    db.clip_snapshot['lane']['review_policy'] = 'automatic_clear'
    observation['differences'] = [difference(observation)]
    observation['recommendation'] = 'review'
    options.update(review_mode='automatic', observation_reference=(await put(observation, 'observation')).reference())
    evidence['av_observation'] = {'attempt_id': options['video_attempt_id'], 'report_reference': {'artifact_id': 'full-av'}}
    options['observation_evidence_reference'] = (await put(evidence, 'manifest')).reference()
    attempts[options['observer_attempt_id']]['input_manifest'] = (await put({
        'observation_evidence_reference': options['observation_evidence_reference']}, 'manifest')).reference()
    candidate = {'format': 'ms.director_review/v1', 'stage': 'clips', 'target_id': options['clip_id'],
        'revision_stamp': options['expected_revision_stamp'], 'artifact_reference': options['artifact_reference'],
        'observation_reference': options['observation_reference'], 'acceptance': deepcopy(options)}
    candidate_ref = (await put(candidate, 'manifest')).reference()
    verdict = take_verdict(stage='clips', project_id=options['project_id'], user_id=db.user, run_id=options['run_id'],
        candidate_reference=candidate_ref, candidate=candidate, observation=observation)
    options['machine_verdict_reference'] = (await put(verdict, 'observation')).reference()
    verifier = AsyncMock(return_value={'contract_warnings': []})
    monkeypatch.setattr('pipeline.production.autonomous_av.validate_clip_av', verifier)
    result = await service.commit(**options)
    assert result['p_record']['review']['actor'] == 'machine'
    assert result['p_record']['review']['reviewer_user_id'] is None
    assert result['p_record']['observation_coverage']['full_av_observation'] == evidence['av_observation']
    assert verdict['retained_differences'] == observation['differences']
    assert verdict['retained_uncertainties'] == observation['uncertainties']
    assert verifier.await_args.kwargs['request_reference'] == options['request_reference']
    verdict['observer_attempt_id'] = options['video_attempt_id']
    options['machine_verdict_reference'] = (await put(verdict, 'observation')).reference()
    with pytest.raises(ClipAcceptanceError, match='exact clip observation'):
        await service.commit(**options)


@pytest.mark.asyncio
@pytest.mark.parametrize('decision', ['accept', 'repair', 'blocked'])
async def test_saved_clip_worker_routes_machine_evidence_without_a_browser_or_renderer(decision, monkeypatch):
    runtime, row, candidate, state = setup_runtime()
    # This fixture isolates routing; exact paid candidate recovery has separate tests.
    monkeypatch.setattr('pipeline.directing.clip_candidate_lineage.recover', AsyncMock(return_value=(row, candidate)))
    runtime.context['review_policy'] = 'automatic_clear'
    row.update(stage='clips', target_id='clip-1')
    candidate.update(stage='clips', target_id='clip-1')
    candidate['acceptance'].pop('frame_id')
    candidate['acceptance'].update(clip_id='clip-1', observation_evidence_reference={'artifact_id': 'av-evidence'})
    for index, slot in enumerate(state['slots']):
        slot['clip_id'] = 'clip-'+str(index+1)
        slot.pop('frame_id')

    async def read(ref, role):
        return {'av_observation': {'settled': True}} if ref['artifact_id'] == 'av-evidence' else candidate

    runtime.read = read
    runtime.put = AsyncMock(return_value={'artifact_id': 'diagnostic'})
    runtime.machine_reviews = SimpleNamespace(clip=AsyncMock(return_value={'id': row['id'],
        'verdict_reference': {'artifact_id': 'verdict'}, 'verdict': {'decision': decision, 'reason': 'Bounded evidence'}}))
    result = await runtime._review('clips', state)
    runtime.machine_reviews.clip.assert_awaited_once()
    assert row['decision'] == 'pending' and row['reviewer_user_id'] is None
    if decision == 'accept':
        assert result is None and runtime.repair is None
        assert runtime.clips.commit.await_args.kwargs['review_mode'] == 'automatic'
    elif decision == 'repair':
        assert result is None and runtime.repair['actor'] == 'machine'
    else:
        assert result['status'] == 'needs_input' and result['diagnostic_reference']
