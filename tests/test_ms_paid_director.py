"""Real HTTP transport, exact media request builder; provider I/O is intercepted."""
import base64
import json
from dataclasses import replace

import httpx
import pytest

from pipeline.directing.media import prepare_image_director
from pipeline.directing.paid import (
    DirectorModelRoute,
    PaidDirectorError,
    ProviderHTTPFailure,
    XaiResponsesTransport,
    request_for,
)
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.tariffs import Meter, TariffSnapshot
from tests.test_ms_director_media import args, setup_inputs


def route():
    return DirectorModelRoute('synthetic-model', 100_000, 1000, TariffSnapshot(
        'test-tariff', 'xai', 'synthetic-model', 'responses', '2026-09-05T00:00:00Z',
        (Meter('input_tokens', 1), Meter('output_tokens', 2)), fees_and_taxes_included=True))


@pytest.mark.asyncio
async def test_exact_instruction_and_cloud_pixels_reach_responses_without_persisting_data_urls():
    db, cloud, raw, prior, observation, task = await setup_inputs(size=(32, 24))
    task['CALL']['execution_mode'] = 'production'
    prepared = await prepare_image_director(**args(db, cloud, prior, observation, task))
    reference = {'artifact_id': 'synthetic-input'}
    request = request_for(prepared, reference, route())
    assert request.payload['input'][0]['content'] == prepared.assembled.instruction
    assert request.payload['input'][1]['content'][0]['text'] == prepared.assembled.task_json
    part = request.payload['input'][1]['content'][2]
    assert part['type'] == 'input_image' and part['detail'] == 'high'
    assert base64.b64decode(part['image_url'].split(',', 1)[1]) == raw
    assert request.payload['max_output_tokens'] == 1000
    assert request.payload['truncation'] == 'disabled' and request.payload['tools'] == []
    assert request.payload['store'] is True
    assert 'data:image' not in json.dumps(request.record) and 'data:image' not in repr(request)
    changed = request_for(prepared, reference, replace(route(), max_output_tokens=1001))
    assert request.record['request_digest'] != changed.record['request_digest']
    assert prepared.input_digest == request.record['input_digest'] == changed.record['input_digest']


@pytest.mark.asyncio
async def test_evaluation_inputs_cannot_become_paid_requests():
    db, cloud, _, prior, observation, task = await setup_inputs()
    prepared = await prepare_image_director(**args(db, cloud, prior, observation, task))
    with pytest.raises(DirectorInputError, match='Evaluation-only'):
        request_for(prepared, {}, route())


@pytest.mark.asyncio
async def test_undersized_and_unsupported_provider_images_fail_before_reservation():
    db, cloud, _, prior, observation, task = await setup_inputs()
    task['CALL']['execution_mode'] = 'production'
    prepared = await prepare_image_director(**args(db, cloud, prior, observation, task))
    with pytest.raises(DirectorInputError, match='at least 512 pixels'):
        request_for(prepared, {}, route())
    image = prepared.attachments[0]
    unsupported = replace(image, artifact=replace(image.artifact, media_type='image/webp'))
    with pytest.raises(DirectorInputError, match='PNG/JPEG'):
        request_for(replace(prepared, attachments=(unsupported,)), {}, route())


def test_unpriced_model_mismatch_or_incomplete_token_meters_fail_closed():
    with pytest.raises(PaidDirectorError, match='matching priced'):
        replace(route(), model='a-different-model').validate()
    with pytest.raises(PaidDirectorError, match='matching priced'):
        replace(route(), tariff=replace(route().tariff, meters=(Meter('output_tokens', 1),))).validate()
    with pytest.raises(PaidDirectorError, match='matching priced'):
        replace(route(), context_window_tokens=1).validate()


@pytest.mark.asyncio
async def test_non_200_keeps_bounded_diagnostic_body_and_redacts_echoed_key():
    key = 'synthetic-test-key'
    raw = ('Rejected '+key+' because of a synthetic parameter').encode()
    transport = XaiResponsesTransport(api_key=key, timeout_seconds=10, maximum_response_bytes=10000,
        _transport=httpx.MockTransport(lambda request: httpx.Response(400, content=raw)))
    try:
        with pytest.raises(ProviderHTTPFailure) as captured:
            await transport.submit({'model': 'synthetic'})
        failure = captured.value
        assert failure.status_code == 400 and not failure.evidence['body_truncated']
        assert key not in str(failure) and key not in repr(failure)
        decoded = base64.b64decode(failure.evidence['body_base64'])
        assert key.encode() not in decoded and b'[REDACTED_API_KEY]' in decoded
        assert decoded.endswith(b'because of a synthetic parameter')
    finally:
        await transport.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['timeout', '429', '500', 'redirect', 'invalid_json', 'missing_id'])
async def test_uncertain_or_failed_post_is_never_automatically_repeated(failure):
    requests = []

    async def provider(request):
        requests.append(request)
        if failure == 'timeout':
            raise httpx.ReadTimeout('test only', request=request)
        if failure in {'429', '500'}:
            return httpx.Response(int(failure), json={'error': 'synthetic'})
        if failure == 'redirect':
            return httpx.Response(307, headers={'location': 'https://different.example/paid'})
        if failure == 'invalid_json':
            return httpx.Response(200, content=b'invalid')
        return httpx.Response(200, json={'status': 'completed'})

    transport = XaiResponsesTransport(api_key='synthetic-test-key', timeout_seconds=10,
        maximum_response_bytes=10000, _transport=httpx.MockTransport(provider))
    try:
        with pytest.raises(PaidDirectorError):
            await transport.submit({'model': 'synthetic-model'})
        assert len(requests) == 1 and requests[0].method == 'POST'
        assert requests[0].url == 'https://api.x.ai/v1/responses'
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_recovery_uses_exact_provider_id_get_without_post_and_caps_response_bytes():
    methods = []

    async def provider(request):
        methods.append(request.method)
        assert request.url.path == '/v1/responses/response-123'
        return httpx.Response(200, json={'id': 'response-123', 'status': 'completed'})

    transport = XaiResponsesTransport(api_key='synthetic-test-key', timeout_seconds=10,
        maximum_response_bytes=10000, _transport=httpx.MockTransport(provider))
    try:
        assert (await transport.retrieve('response-123'))['id'] == 'response-123'
        assert methods == ['GET']
        with pytest.raises(PaidDirectorError, match='identity is invalid'):
            await transport.retrieve('../different/request')
        assert methods == ['GET']
        transport.maximum_response_bytes = 10
        with pytest.raises(PaidDirectorError, match='byte limit'):
            await transport.retrieve('response-123')
        assert methods == ['GET', 'GET']
    finally:
        await transport.aclose()
