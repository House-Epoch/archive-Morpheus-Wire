"""Stored SSE evidence parks unknown billing; intercepted cloud, no provider spend."""
import base64
import hashlib
import json
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.paid import (
    PaidDirectorError,
    PaidImageDirector,
    ProviderHTTPFailure,
    XaiResponsesTransport,
    _provider_storage_limit,
)
from pipeline.production.board import canonical
from tests.test_ms_cloud_artifacts import StorageDouble

MESSAGE = 'Response is too large to store. You can avoid this error by setting `store` to false in your request.'
RESPONSE = 'synthetic-response-123'
DIGEST = 'd' * 64


def storage_failure(*, message=MESSAGE, identity=RESPONSE, terminal=False):
    events = [{'type': 'response.created', 'response': {'id': identity, 'status': 'in_progress'}},
              {'type': 'response.output_text.delta', 'delta': 'unaccepted partial output'}]
    if terminal:
        events.append({'type': 'response.completed', 'response': {'id': identity, 'status': 'completed'}})
    events.append({'type': 'error', 'code': None, 'param': None, 'message': message})
    return b''.join(b'data: ' + canonical(event) + b'\r\n\r\n' for event in events)


def evidence(**kwargs):
    value = ProviderHTTPFailure(200, storage_failure(**kwargs), truncated=False, api_key='synthetic-key').evidence
    return {**value, 'request_digest': DIGEST, 'provider_request_id': RESPONSE}


@pytest.mark.parametrize('change', ['request', 'identity', 'generic_error', '404', 'truncated', 'hash', 'terminal'])
def test_only_exact_bound_storage_failure_parks_recovery(change):
    value = evidence(message='A different provider error' if change == 'generic_error' else MESSAGE,
                     identity='another-response' if change == 'identity' else RESPONSE,
                     terminal=change == 'terminal')
    if change == 'request':
        value['request_digest'] = 'a' * 64
    elif change == '404':
        value['status_code'] = 404
    elif change == 'truncated':
        value['body_truncated'] = True
    elif change == 'hash':
        value['body_sha256'] = '0' * 64
    assert not _provider_storage_limit(value, request_digest=DIGEST, provider_request_id=RESPONSE)
    assert _provider_storage_limit(evidence(), request_digest=DIGEST, provider_request_id=RESPONSE)


async def setup_service():
    db = StorageDouble()
    from tests.provider_recovery_double import install_recovery_rpc
    install_recovery_rpc(db)
    db.attempt = {'id': str(uuid4()), 'run_id': str(uuid4()), 'status': 'submitted', 'category': 'agent',
                  'target_id': 'frame-one:director', 'request_digest': DIGEST, 'provider_request_id': RESPONSE,
                  'usage_job_id': str(uuid4()), 'maximum_micro_usd': 2598304, 'actual_micro_usd': None,
                  'tariff_snapshot': {'provider': 'xai', 'operation': 'responses'}, 'diagnostic_manifests': []}
    db.budget = {'held_micro_usd': 2598304, 'committed_micro_usd': 0, 'agent_call_cap': 1}

    def fresh():
        transport = AsyncMock()
        service = PaidImageDirector(db, transport=transport, namespace='test-storage-failure',
                                    limits=DirectorMediaLimits(1, 10000, 100000, 10000))
        budget = AsyncMock()
        budget.snapshot.side_effect = lambda **kwargs: deepcopy(db.budget)
        budget.recover_attempt.side_effect = lambda **kwargs: {'attempt': deepcopy(db.attempt), 'action': 'continue'}

        async def record(**kwargs):
            db.attempt['diagnostic_manifests'].append(kwargs['diagnostic_manifest'])
            return deepcopy(db.attempt)

        budget.record_diagnostic.side_effect = record
        service.budget = budget
        return service, transport

    return db, fresh


@pytest.mark.asyncio
async def test_first_stream_failure_retains_private_bytes_and_rehydrates_without_get_or_post():
    db, fresh = await setup_service()
    service, transport = fresh()
    original = deepcopy(db.attempt)
    failure = ProviderHTTPFailure(200, storage_failure(), truncated=False, api_key='synthetic-key')
    from pipeline.production.provider_recovery import ProviderRecovery
    ids = {'run_id': db.attempt['run_id'], 'user_id': db.user, 'attempt_id': db.attempt['id']}
    result = await service._provider_failure('test-project', db.user,
        ids, db.attempt, failure, ProviderRecovery(db, ids=ids, job_id=str(uuid4()), fence_token=str(uuid4()), fence_version=1))
    assert result['status'] == 'operator_reconciliation' and result['reason'] == 'provider_storage_limit'
    artifact, raw = await service.cloud.read(project_id='test-project', user_id=db.user,
        artifact_id=result['diagnostic_reference']['artifact_id'], maximum_bytes=100000)
    saved = json.loads(raw)
    assert artifact.reference() == result['diagnostic_reference']
    assert base64.b64decode(saved['body_base64']) == storage_failure()
    assert saved['body_sha256'] == hashlib.sha256(storage_failure()).hexdigest()
    assert saved['failure_class'] == 'provider_storage_limit'
    # A new service has no cached output or original process state. Its only
    # recovery input is the durable attempt plus re-downloaded cloud diagnostic.
    del service, transport, result, raw
    restored, recovered_transport = fresh()
    result = await restored.execute(project_id='test-project', user_id=db.user, run_id=db.attempt['run_id'],
        attempt_id=db.attempt['id'], job_id=str(uuid4()), fence_token=str(uuid4()), fence_version=2)
    assert result['status'] == 'operator_reconciliation' and result['reason'] == 'provider_storage_limit'
    assert {key:db.attempt[key] for key in original if key != 'diagnostic_manifests'} == {
        key:value for key,value in original.items() if key != 'diagnostic_manifests'}
    assert db.budget == {'held_micro_usd': 2598304, 'committed_micro_usd': 0, 'agent_call_cap': 1}
    recovered_transport.retrieve.assert_not_called()
    recovered_transport.submit.assert_not_called()
    restored.budget.settle_attempt.assert_not_called()


@pytest.mark.asyncio
async def test_historical_unclassified_failure_is_recognized_but_generic_404_still_gets_same_id():
    db, fresh = await setup_service()
    service, transport = fresh()
    original = evidence()
    # This is the pre-fix format captured in the production incident.
    assert 'failure_class' not in original
    artifact = await service.cloud.put(project_id='test-project', user_id=db.user, role='observation',
                                        media_type='application/json', content=canonical(original))
    db.attempt['diagnostic_manifests'] = [artifact.reference()]
    options = {'project_id': 'test-project', 'user_id': db.user, 'run_id': db.attempt['run_id'],
        'attempt_id': db.attempt['id'], 'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 2}
    assert (await service.execute(**options))['reason'] == 'provider_storage_limit'
    transport.retrieve.assert_not_called()
    transport.retrieve.return_value = {'id': RESPONSE, 'status': 'in_progress'}
    assert (await service.execute(**options, retry_storage_limit_lookup=True))['status'] == 'awaiting_same_response'
    transport.retrieve.assert_awaited_once_with(RESPONSE)
    transport.submit.assert_not_called()
    transport.retrieve.reset_mock()
    ordinary = {**ProviderHTTPFailure(404, b'{"code":"not-found"}', truncated=False,
        api_key='synthetic-key').evidence, 'request_digest': DIGEST, 'provider_request_id': RESPONSE}
    artifact = await service.cloud.put(project_id='test-project', user_id=db.user, role='observation',
        media_type='application/json', content=canonical(ordinary))
    db.attempt['diagnostic_manifests'] = [artifact.reference()]
    transport.retrieve.return_value = {'id': RESPONSE, 'status': 'in_progress'}
    assert (await service.execute(**options))['status'] == 'awaiting_same_response'
    transport.retrieve.assert_awaited_once_with(RESPONSE)
    transport.submit.assert_not_called()


@pytest.mark.asyncio
async def test_real_stream_transport_preserves_early_id_and_entire_error_evidence():
    identities = []
    transport = XaiResponsesTransport(api_key='synthetic-key', timeout_seconds=10, maximum_response_bytes=10000,
        _transport=httpx.MockTransport(lambda request: httpx.Response(200, content=storage_failure(),
            headers={'content-type': 'text/event-stream'})))

    async def record(value):
        identities.append(value)

    try:
        with pytest.raises(ProviderHTTPFailure) as captured:
            await transport.submit({'stream': True}, on_identity=record)
        assert identities == [RESPONSE]
        assert base64.b64decode(captured.value.evidence['body_base64']) == storage_failure()
        assert 'unaccepted partial output' not in str(captured.value)
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_explicit_lookup_can_never_submit_a_reserved_request_without_provider_identity():
    db, fresh = await setup_service()
    db.attempt.update(status='reserved', provider_request_id=None)
    service, transport = fresh()
    with pytest.raises(PaidDirectorError, match='existing provider response identity'):
        await service.execute(project_id='test-project', user_id=db.user, run_id=db.attempt['run_id'],
            attempt_id=db.attempt['id'], job_id=str(uuid4()), fence_token=str(uuid4()), fence_version=2,
            retry_storage_limit_lookup=True)
    transport.retrieve.assert_not_called()
    transport.submit.assert_not_called()
    service.budget.begin_submission.assert_not_called()
