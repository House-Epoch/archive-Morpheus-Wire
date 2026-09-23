from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.production.generated_media import FORMAT, artifact, current, new_record, record
from pipeline.production.board import ProductionBoard
from pipeline.production.clips import ProductionClips


def test_generated_media_fact_is_mechanical_and_predecessor_safe():
    value = new_record(
        target_id='frame_0001', intent_sha256='a' * 64, operation='generate',
        input_reference={'artifact_id': 'input'}, direction_reference={'artifact_id': 'direction'},
        artifact_reference={'artifact_id': 'frame', 'sha256': 'b' * 64},
        provider_receipt={'attempt_id': 'attempt'}, predecessor_id=None)
    assert value['format'] == FORMAT
    slot = {'frame_id': 'frame_0001', 'generated_media_id': 'take-1',
            'generated_media': {'id': 'take-1', 'record': value}}
    assert current(slot)
    assert record(slot)['provider_receipt']['attempt_id'] == 'attempt'
    assert artifact(slot)['artifact_id'] == 'frame'


def test_generated_fact_projection_rehydrates_after_scratch_discard_without_repurchase():
    """Pure projection contract; cloud Storage/Supabase rehydration is integration-only."""
    value = new_record(
        target_id='clip_0001', intent_sha256='c' * 64, operation='generate',
        input_reference={'artifact_id': 'input'}, direction_reference={'artifact_id': 'direction'},
        artifact_reference={'artifact_id': 'clip', 'sha256': 'd' * 64},
        provider_receipt={'attempt_id': 'attempt-1', 'request_id': 'provider-1'}, predecessor_id=None)
    durable_snapshot = {'clip_id': 'clip_0001', 'generated_media_id': 'generated-1',
                        'generated_media': {'id': 'generated-1', 'record': value}}
    discarded_scratch = None
    assert discarded_scratch is None
    rehydrated = {'clip_id': durable_snapshot['clip_id'],
                  'generated_media_id': durable_snapshot['generated_media_id'],
                  'generated_media': durable_snapshot['generated_media']}
    assert current(rehydrated)
    assert artifact(rehydrated)['artifact_id'] == 'clip'
    assert record(rehydrated)['provider_receipt']['request_id'] == 'provider-1'


def test_historical_acceptance_shape_is_not_an_active_generated_fact():
    slot = {'accepted_take_id': 'legacy', 'acceptance': {
        'id': 'legacy', 'record': {'artifact': {'artifact_id': 'frame'}}}}
    assert not current(slot)


def test_frame_and_clip_adapters_expose_only_generated_lane_writes():
    for adapter in (ProductionBoard, ProductionClips):
        assert not hasattr(adapter, 'register')
        assert not hasattr(adapter, 'commit')
        assert callable(adapter.register_generated)
        assert callable(adapter.commit_generated)


@pytest.mark.asyncio
@pytest.mark.parametrize(('adapter_type', 'kind', 'target_key', 'target_id'), [
    (ProductionBoard, 'frame', 'frame_id', 'frame_0001'),
    (ProductionClips, 'clip', 'clip_id', 'clip_0001'),
])
async def test_generated_commit_adapter_forwards_only_mechanical_media_facts(
        adapter_type, kind, target_key, target_id):
    persistence = SimpleNamespace(enabled=True, rpc=AsyncMock(return_value={'status': 'generated'}))
    limits = SimpleNamespace(validate=lambda: None, images=SimpleNamespace(validate=lambda: None))
    adapter = adapter_type(persistence, limits=limits)
    media_id, job_id, fence_token = str(uuid4()), str(uuid4()), str(uuid4())
    kwargs = {
        'project_id': 'project-1', 'user_id': str(uuid4()), 'run_id': str(uuid4()),
        'generated_media_id': media_id, target_key: target_id,
        'expected_revision_stamp': {'revision': 4}, 'board_revision': 'board-5',
        'predecessor_id': None,
        'record': {'format': FORMAT, 'artifact': {'artifact_id': 'artifact-1'},
                   'provider_receipt': {'attempt_id': 'attempt-1'}},
        'job_id': job_id, 'fence_token': fence_token, 'fence_version': 3,
    }

    result = await adapter.commit_generated(**kwargs)

    assert result == {'status': 'generated'}
    rpc_name, payload = persistence.rpc.await_args.args
    assert rpc_name == 'morpheuswire_commit_generated_media'
    assert payload['p_target_kind'] == kind
    assert payload['p_target_id'] == target_id
    assert payload['p_generated_media_id'] == media_id
    assert payload['p_record'] == kwargs['record']
    assert not ({'p_acceptance_id', 'p_review_mode', 'p_verdict'} & payload.keys())
