"""Real HTTP transport, exact media request builder; provider I/O is intercepted."""
import asyncio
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
from pipeline.directing.director_cache import image_parts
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
    texts = [part['text'] for part in request.payload['input'][1]['content'] if part['type'] == 'input_text']
    assert prepared.assembled.task_json not in texts
    assert any('"CACHED_STORY_CONTEXT"' in text for part in request.payload['input'][1]['content'] if part.get('type') == 'input_text' for text in [part['text']])
    part = image_parts(request.payload['input'][1]['content'])[0]
    assert part['type'] == 'input_image' and part['detail'] == 'high'
    assert base64.b64decode(part['image_url'].split(',', 1)[1]) == raw
    assert request.payload['max_output_tokens'] == 1000
    assert request.payload['truncation'] == 'disabled' and request.payload['tools'] == []
    assert request.payload['store'] is True
    assert 'data:image' not in json.dumps(request.record) and 'data:image' not in repr(request)
    changed = request_for(prepared, reference, replace(route(), max_output_tokens=1001))
    assert request.record['request_digest'] != changed.record['request_digest']
    assert prepared.input_digest == request.record['input_digest'] == changed.record['input_digest']
    assert request.payload['stream'] is True
    assert 'reasoning' not in request.payload
    legacy = request_for(prepared, reference, replace(route(), stream=False))
    assert 'stream' not in legacy.payload and legacy.record['request_digest'] != request.record['request_digest']
    live = replace(route(), model='grok-4.7', tariff=replace(route().tariff, model='grok-4.7'), reasoning_effort='medium')
    medium = request_for(prepared, reference, live)
    assert medium.payload['reasoning'] == {'effort': 'medium'}
    assert medium.record['parameters']['reasoning'] == {'effort': 'medium'}
    assert medium.record['request_digest'] != request.record['request_digest']
    high = request_for(prepared, reference, replace(live, reasoning_effort='high'))
    assert high.payload['reasoning'] == {'effort': 'high'}
    assert high.record['request_digest'] != medium.record['request_digest']
    with pytest.raises(PaidDirectorError, match='medium or high'):
        request_for(prepared, reference, replace(live, reasoning_effort=None))
    with pytest.raises(PaidDirectorError, match='medium or high'):
        request_for(prepared, reference, replace(live, reasoning_effort='low'))
    with pytest.raises(PaidDirectorError, match='medium or high'):
        request_for(prepared, reference, replace(live, reasoning_effort='xhigh'))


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


def sse(kind, response):
    return ('event: '+kind+'\r\ndata: '+json.dumps({'type': kind, 'response': response})+'\r\n\r\n').encode()


class EventStream(httpx.AsyncByteStream):
    def __init__(self, factory):
        self.factory = factory

    async def __aiter__(self):
        async for part in self.factory():
            yield part


@pytest.mark.asyncio
async def test_stream_persists_early_identity_before_reading_terminal_output_and_keeps_raw_usage():
    receipts, methods = [], []
    terminal = {'id': 'early-123', 'model': 'synthetic', 'status': 'completed', 'output': [],
        'usage': {'cost_in_usd_ticks': 1234567, 'future_provider_field': {'preserve': True}}}

    async def parts():
        created = sse('response.created', {'id': 'early-123', 'status': 'in_progress', 'output': []})
        for index in range(0, len(created), 3):
            yield created[index:index+3]
        assert receipts == ['early-123']
        yield sse('response.in_progress', {'id': 'early-123', 'output': []})
        yield sse('response.completed', terminal)

    async def provider(request):
        methods.append(request.method)
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, stream=EventStream(parts))

    async def persist(identity):
        receipts.append(identity)

    transport = XaiResponsesTransport(api_key='synthetic', timeout_seconds=10, maximum_response_bytes=10000,
        _transport=httpx.MockTransport(provider))
    try:
        assert await transport.submit({'stream': True}, on_identity=persist) == terminal
        assert receipts == ['early-123'] and methods == ['POST']
    finally:
        await transport.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize('ending', ['timeout', 'eof', 'changed_id', 'malformed', 'oversized'])
async def test_stream_failure_preserves_early_receipt_without_another_post(ending):
    receipts, methods = [], []

    async def parts():
        yield sse('response.created', {'id': 'early-123'})
        assert receipts == ['early-123']
        if ending == 'timeout':
            raise httpx.ReadTimeout('Synthetic disconnect')
        if ending == 'changed_id':
            yield sse('response.completed', {'id': 'different'})
        elif ending == 'malformed':
            yield b'data: not-json\n\n'
        elif ending == 'oversized':
            yield b'x'*20000

    async def provider(request):
        methods.append(request.method)
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, stream=EventStream(parts))

    async def persist(identity):
        receipts.append(identity)

    transport = XaiResponsesTransport(api_key='synthetic', timeout_seconds=10, maximum_response_bytes=10000,
        _transport=httpx.MockTransport(provider))
    try:
        with pytest.raises(PaidDirectorError):
            await transport.submit({'stream': True}, on_identity=persist)
        assert receipts == ['early-123'] and methods == ['POST']
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_stream_without_durable_receipt_callback_is_refused_before_http():
    def unexpected(request):
        raise AssertionError('Must reject before POST')

    transport = XaiResponsesTransport(api_key='synthetic', timeout_seconds=10, maximum_response_bytes=10000,
        _transport=httpx.MockTransport(unexpected))
    try:
        with pytest.raises(PaidDirectorError, match='durable receipt'):
            await transport.submit({'stream': True})
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_stream_heartbeats_cannot_extend_total_deadline():
    receipts = []

    async def parts():
        yield sse('response.created', {'id': 'early-123'})
        while True:
            await asyncio.sleep(0.05)
            yield b': heartbeat\n\n'

    async def persist(identity):
        receipts.append(identity)

    transport = XaiResponsesTransport(api_key='synthetic', timeout_seconds=1, maximum_response_bytes=10000,
        _transport=httpx.MockTransport(lambda request: httpx.Response(200,
            headers={'content-type': 'text/event-stream'}, stream=EventStream(parts))))
    try:
        with pytest.raises(PaidDirectorError) as captured:
            await transport.submit({'stream': True}, on_identity=persist)
        assert captured.value.transport_failure_type == 'TimeoutError' and receipts == ['early-123']
    finally:
        await transport.aclose()
