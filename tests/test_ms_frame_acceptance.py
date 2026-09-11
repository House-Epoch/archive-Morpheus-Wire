"""Exact SDK/cloud byte checks with synthetic Storage; SQL has a separate suite."""
import json
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing.media import prepare_image_director
from pipeline.production.board import (
    FrameAcceptanceError,
    ProductionBoard,
    canonical,
    digest,
)
from pipeline.storyatom.contracts import HandoffContractError
from tests.test_ms_director_media import LIMITS, args, fixture, pixels, setup_inputs


async def setup_acceptance():
    db, cloud, _, prior, prior_observation, task = await setup_inputs()
    run_id, prior_take = str(uuid4()), str(uuid4())
    prior_image_attempt = str(uuid4())
    task['CALL']['reference_binding_ids'] = ['ref_previous']
    prepared = await prepare_image_director(**args(db, cloud, prior, prior_observation, task))

    async def put(value, role='observation'):
        return (await cloud.put(project_id='test-project', user_id=db.user,
            content=canonical(value), media_type='application/json', role=role)).reference()

    input_reference = await put(prepared.record(), 'manifest')
    intent = task['TARGET_FRAME']['intent']
    coverage = fixture('coverage-plan')
    first = deepcopy(intent)
    first.update(frame_id='frame_0001', ordinal=1)
    coverage['frame_intents'] = [first, intent]
    coverage['budget_revision'] = task['CALL']['context_manifest']['revision']['budget_revision']
    coverage_reference = await put(coverage, 'intent')
    direction = fixture('agent-envelope')
    result = direction['result']
    result.update(decision_id=task['CALL']['decision_id'], intent_sha256=digest(intent),
                  observed_artifact_ids=[prior.artifact_id])
    result['references'] = [{'binding_id': 'ref_previous', 'artifact_id': prior.artifact_id,
        'variant_id': None, 'role': 'previous_frame', 'reason': 'Synthetic continuity reference'}]
    direction['decision_summary'] = result['decision_summary']
    direction_reference = await put(direction)
    image = await cloud.put(project_id='test-project', user_id=db.user, content=pixels('blue'),
        media_type='image/png', role='frame')
    observation = fixture('observation')
    observation.update(artifact_id=image.artifact_id, intent_id=intent['frame_id'],
        context_manifest_id=task['CALL']['context_manifest']['context_manifest_id'])
    observation['evidence'][0]['artifact_id'] = image.artifact_id
    observation_reference = await put(observation)
    state = {'run_id': run_id, 'project_id': 'test-project',
        'revision_stamp': task['CALL']['context_manifest']['revision'],
        'lane': {'coverage_reference': coverage_reference, 'review_policy': 'human_every_frame'},
        'slots': [{'frame_id': first['frame_id'], 'accepted_take_id': prior_take},
                  {'frame_id': intent['frame_id'], 'accepted_take_id': None}]}
    select = db.select_rows
    db.media_contract_proofs = {}

    async def select_rows(table, *, filters, columns=None):
        if table == 'morpheuswire_media_contract_checks':
            row = db.media_contract_proofs.get(filters['output_reference->>artifact_id'][3:])
            return [row] if row and ('attempt_id' not in filters or filters['attempt_id'][3:] == row['attempt_id']) else []
        if table == 'morpheuswire_production_frame_acceptances':
            return [{'id': prior_take, 'frame_id': 'frame_0001', 'record': {
                'artifact': prior.reference(), 'observation': prior_observation.reference(), 'image_attempt_id': prior_image_attempt}}]
        return await select(table, filters=filters, columns=columns)

    db.select_rows = select_rows

    async def rpc(name, params):
        if name == 'morpheuswire_production_board_snapshot':
            return deepcopy(state)
        return deepcopy(params)

    db.rpc = AsyncMock(side_effect=rpc)
    board = ProductionBoard(db, namespace=cloud.namespace, limits=LIMITS)
    options = {'project_id': 'test-project', 'user_id': db.user, 'run_id': run_id, 'acceptance_id': str(uuid4()),
        'frame_id': intent['frame_id'], 'expected_revision_stamp': deepcopy(state['revision_stamp']),
        'board_revision': 'board-new', 'predecessor_take_id': prior_take, 'input_reference': input_reference,
        'direction_reference': direction_reference, 'artifact_reference': image.reference(),
        'observation_reference': observation_reference, 'director_attempt_id': str(uuid4()),
        'image_attempt_id': str(uuid4()), 'observer_attempt_id': str(uuid4()), 'review_mode': 'human', 'review_reason': 'Synthetic explicit review',
        'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1}
    for output, attempt in ((image.reference(), options['image_attempt_id']), (prior.reference(), prior_image_attempt)):
        diagnostic = await put({'format': 'ms.media_contract_diagnostic/v1', 'request_digest': 'a'*64,
            'output_reference': output, 'contract_warnings': []})
        db.media_contract_proofs[output['artifact_id']] = {'attempt_id': attempt, 'run_id': run_id,
            'request_digest': 'a'*64, 'output_reference': output, 'diagnostic_reference': diagnostic, 'contract_warnings': []}
    return db, board, options, put, direction, observation, state, task, prior, prior_observation


@pytest.mark.asyncio
async def test_cloud_evidence_is_verified_and_exact_references_and_provenance_reach_transaction():
    db, board, options, *_ = await setup_acceptance()
    result = await board.commit(**options)
    record = result['p_record']
    assert record['artifact'] == options['artifact_reference']
    assert record['direction'] == options['direction_reference']
    assert record['input'] == options['input_reference']
    assert record['observation'] == options['observation_reference']
    assert record['review']['reviewer_user_id'] == db.user
    assert result['p_expected_revision_stamp'] == options['expected_revision_stamp']
    assert result['p_predecessor_take_id'] == options['predecessor_take_id']
    assert 'data:image' not in json.dumps(record)


@pytest.mark.asyncio
async def test_register_preserves_authored_order_and_blocks_incomplete_coverage_before_writes():
    db, board, options, put, _, _, state, *_ = await setup_acceptance()
    values = {key: options[key] for key in ('project_id', 'user_id', 'run_id', 'job_id', 'fence_token', 'fence_version')}
    values.update(revision_stamp=options['expected_revision_stamp'], coverage_reference=state['lane']['coverage_reference'],
                  review_policy='human_every_frame')
    result = await board.register(**values)
    assert [item['frame_id'] for item in result['p_slots']] == ['frame_0001', 'frame_0002']
    coverage = fixture('coverage-plan')
    coverage['unmet_required_chr_ids'] = ['chr_missing']
    values['coverage_reference'] = await put(coverage, 'intent')
    db.rpc.reset_mock()
    with pytest.raises(FrameAcceptanceError, match='incomplete'):
        await board.register(**values)
    db.rpc.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('field,value,match', [
    ('artifact_id', 'wrong-artifact', 'exact frame'),
    ('intent_id', 'wrong-intent', 'exact frame'),
    ('context_manifest_id', 'wrong-context', 'exact frame'),
    ('modality', 'video', 'exact frame'),
])
async def test_observation_cannot_be_borrowed_from_another_image_intent_or_context(field, value, match):
    db, board, options, put, _, observation, *_ = await setup_acceptance()
    observation[field] = value
    options['observation_reference'] = await put(observation)
    with pytest.raises(FrameAcceptanceError, match=match):
        await board.commit(**options)
    assert [call.args[0] for call in db.rpc.await_args_list] == ['morpheuswire_production_board_snapshot']


@pytest.mark.asyncio
async def test_automatic_ambiguity_and_human_blocking_differences_preserve_paid_artifacts_without_advancing():
    db, board, options, put, _, observation, *_ = await setup_acceptance()
    observation['uncertainties'] = ['Required prop hand is occluded']
    options.update(observation_reference=await put(observation), review_mode='automatic')
    with pytest.raises(FrameAcceptanceError, match='explicit human review'):
        await board.commit(**options)
    observation.update(recommendation='repair', differences=[{'subject_id': 'prop_key', 'property': 'hand',
        'expected': 'right', 'observed': 'left', 'confidence': 0.9, 'evidence_ids': [observation['evidence'][0]['evidence_id']], 'severity': 'blocking'}])
    options.update(observation_reference=await put(observation), review_mode='human')
    with pytest.raises(FrameAcceptanceError, match='Blocking differences'):
        await board.commit(**options)
    assert options['artifact_reference']['artifact_id'] in db.rows
    assert all(call.args[0] == 'morpheuswire_production_board_snapshot' for call in db.rpc.await_args_list)


@pytest.mark.asyncio
async def test_no_director_skip_and_no_claim_of_unattached_media_inspection():
    db, board, options, put, direction, *_ = await setup_acceptance()
    direction['result']['observed_artifact_ids'].append('never-seen')
    options['direction_reference'] = await put(direction)
    with pytest.raises(FrameAcceptanceError, match='absent from its actual input'):
        await board.commit(**options)
    direction['result']['observed_artifact_ids'].pop()
    direction['result']['shot']['action'] = 'Invent a different action'
    options['direction_reference'] = await put(direction)
    with pytest.raises(HandoffContractError, match='LOCKED_FIELD'):
        await board.commit(**options)
    assert all(call.args[0] == 'morpheuswire_production_board_snapshot' for call in db.rpc.await_args_list)


@pytest.mark.asyncio
async def test_reuse_still_requires_fresh_direction_and_observation_without_image_attempt():
    _, board, options, put, direction, observation, _, _, prior, _ = await setup_acceptance()
    direction['result'].update(operation='reuse', base_artifact_id=prior.artifact_id, change=[], renderer_prompt=None)
    observation['artifact_id'] = prior.artifact_id
    observation['evidence'][0]['artifact_id'] = prior.artifact_id
    options.update(direction_reference=await put(direction), observation_reference=await put(observation),
        artifact_reference=prior.reference(), image_attempt_id=None)
    result = await board.commit(**options)
    assert result['p_record']['operation'] == 'reuse'
    assert result['p_record']['image_attempt_id'] is None
    options['image_attempt_id'] = str(uuid4())
    with pytest.raises(FrameAcceptanceError, match='without an image request'):
        await board.commit(**options)


@pytest.mark.asyncio
async def test_dependent_frame_cannot_omit_its_predecessor_and_replay_keeps_original_expected_stamp():
    _, board, options, _, _, _, state, *_ = await setup_acceptance()
    expected = deepcopy(options['expected_revision_stamp'])
    state['revision_stamp'] = {**state['revision_stamp'], 'board_revision': 'a-later-board'}
    result = await board.commit(**options)
    assert result['p_expected_revision_stamp'] == expected  # SQL alone decides historical replay versus stale new commit.
    options['predecessor_take_id'] = None
    with pytest.raises(FrameAcceptanceError, match='exact accepted predecessor'):
        await board.commit(**options)


@pytest.mark.asyncio
async def test_exact_paid_format_warning_blocks_human_and_automatic_acceptance_without_losing_pixels():
    db, board, options, put, *_ = await setup_acceptance()
    proof = db.media_contract_proofs[options['artifact_reference']['artifact_id']]
    warnings = [{'code': 'provider_output_format_mismatch', 'requested_media_type': 'image/png', 'actual_media_type': 'image/jpeg'}]
    proof.update(contract_warnings=warnings, diagnostic_reference=await put({
        'format': 'ms.media_contract_diagnostic/v1', 'request_digest': proof['request_digest'],
        'output_reference': proof['output_reference'], 'contract_warnings': warnings}))
    for mode in ('human', 'automatic'):
        with pytest.raises(FrameAcceptanceError, match='contract warnings'):
            await board.commit(**{**options, 'review_mode': mode, 'review_reason': 'Accept despite any problem'})
    assert all(call.args[0] != 'morpheuswire_commit_frame_acceptance' for call in db.rpc.await_args_list)
    assert options['artifact_reference']['artifact_id'] in db.rows


@pytest.mark.asyncio
async def test_missing_or_borrowed_contract_proof_cannot_advance_but_human_visual_advisory_can():
    db, board, options, put, _, observation, *_ = await setup_acceptance()
    proof = db.media_contract_proofs.pop(options['artifact_reference']['artifact_id'])
    with pytest.raises(FrameAcceptanceError, match='contract proof'):
        await board.commit(**options)
    db.media_contract_proofs[options['artifact_reference']['artifact_id']] = proof
    proof['attempt_id'] = str(uuid4())
    with pytest.raises(FrameAcceptanceError, match='contract proof'):
        await board.commit(**options)
    proof['attempt_id'] = options['image_attempt_id']
    observation['uncertainties'] = ['Human confirms the deliberately obscured prop.']
    options['observation_reference'] = await put(observation)
    assert (await board.commit(**options))['p_record']['review']['mode'] == 'human'
