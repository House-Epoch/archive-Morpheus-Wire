"""Settled observer attempts must not re-settle or mint a new observation artifact."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from pipeline.directing.observer import PaidObserver
from tests.test_ms_director_media import LIMITS


@pytest.mark.asyncio
async def test_complete_observer_unwraps_envelope_without_put_or_settle():
    body = {
        'observation_id': 'observation_1',
        'artifact_id': 'art_1',
        'intent_id': 'intent_1',
        'modality': 'still',
        'context_manifest_id': 'ctx_1',
        'recommendation': 'review',
        'differences': [],
        'evidence': [{'artifact_id': 'art_1', 'evidence_id': 'ev1', 'description': 'x', 'timestamp_ms': None}],
        'facts': [],
        'uncertainties': [],
        'summary': 'ok',
        'schema_version': '1.0.0',
    }
    envelope = {
        'agent_role': 'observer',
        'status': 'ready',
        'decision_summary': 'ok',
        'errors': [],
        'missing_ids': [],
        'result': body,
        'schema_version': '1.0.0',
        'context_id': 'ctx_1',
    }
    attempt_id = str(uuid4())
    artifact_id = str(uuid4())
    attempt = {
        'id': attempt_id,
        'status': 'complete',
        'artifact_id': artifact_id,
        'category': 'agent',
        'target_id': 'frame_x:observer',
        'request_digest': 'a' * 64,
        'revision_stamp': {'story_revision': 's'},
        'tariff_snapshot': {'provider': 'xai', 'operation': 'responses', 'model': 'grok-4.6'},
        'input_manifest': {'artifact_id': str(uuid4()), 'sha256': 'b'*64, 'media_type': 'application/json', 'durable_uri': 'supabase://x'},
    }
    obs = PaidObserver.__new__(PaidObserver)
    obs.target_suffix = ':observer'
    obs.ready_status = 'observation_ready'
    obs.request_format = 'morpheus.paid_observer/v1'
    obs.limits = LIMITS
    stored_ref = {'artifact_id': str(uuid4()), 'sha256': 'c'*64, 'media_type': 'application/json', 'durable_uri': 'supabase://y'}
    put_artifact = SimpleNamespace(reference=lambda: stored_ref, artifact_id=stored_ref['artifact_id'], sha256='c'*64)
    cloud_artifact = SimpleNamespace(
        artifact_id=artifact_id, role='observation', media_type='application/json',
        reference=lambda: {'artifact_id': artifact_id, 'sha256': 'd'*64, 'media_type': 'application/json', 'durable_uri': 'supabase://z'})
    obs.cloud = SimpleNamespace(
        read=AsyncMock(return_value=(cloud_artifact, json.dumps(envelope).encode())),
        put=AsyncMock(return_value=put_artifact),
    )
    obs.budget = SimpleNamespace(
        snapshot=AsyncMock(),
        recover_attempt=AsyncMock(return_value={'attempt': attempt, 'action': 'resume'}),
        settle_attempt=AsyncMock(),
    )
    prepared = MagicMock()
    prepared.assembled.prompt_release = 'morpheus.observer/1.0.0'
    obs._restore = AsyncMock(return_value=(prepared, MagicMock()))
    obs.validate_output = AsyncMock()

    result = await PaidObserver.execute(
        obs, project_id='proj', user_id=str(uuid4()), run_id=str(uuid4()), attempt_id=attempt_id,
        job_id=str(uuid4()), fence_token=str(uuid4()), fence_version=1)

    assert result['status'] == 'observation_ready'
    assert result['output_reference'] == cloud_artifact.reference()
    obs.budget.settle_attempt.assert_not_called()
    obs.cloud.put.assert_not_awaited()
    assert obs.validate_output.await_args.args[1] == body
