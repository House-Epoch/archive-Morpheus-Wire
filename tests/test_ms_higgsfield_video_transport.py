"""Higgsfield adapter tests use only an in-memory HTTP transport."""
import hashlib
import json

import httpx
import pytest

from pipeline.directing.higgsfield_video_transport import HiggsfieldVideoTransport
from pipeline.directing.paid import PaidDirectorError
from pipeline.directing.video_routes import compile_video_request

REQUEST_ID = 'e8a2bf8a-55f4-4a16-bf48-e4bfaf11b7ee'
STATUS_URL = f'https://api.higgsfield.ai/requests/{REQUEST_ID}/status'
CANCEL_URL = f'https://api.higgsfield.ai/requests/{REQUEST_ID}/cancel'


def compiled(profile='higgsfield_seedance25_i2v_480p_v1', roles=None):
    roles = roles or ['opening_anchor']
    refs = [{'artifact_id': f'frame_{index}', 'entity_id': f'frame_{index}', 'role': role, 'sha256': str(index + 1) * 64,
        'media_type': 'image/png', 'uri': f'https://assets.example/frame_{index}.png'}
        for index, role in enumerate(roles)]
    return compile_video_request(request_profile_id=profile,
        prompt='A measured turn toward the doorway.', references=refs,
        selected_frame_ids=[f'frame_{index}' for index in range(len(roles))],
        target_duration_ms=5000, expected_artifact_ids=[row['artifact_id'] for row in refs],
        branch_revision={'branch_id': 'branch_main', 'story_revision': 's1'},
        visual_input_mode='single_frame' if len(roles) == 1 else 'reference_set')


def response(value, status=200):
    return httpx.Response(status, json=value)


def hooks(events, *, recovery_ready=True):
    async def register(intent, source_text, body_text):
        events.append(('intent', intent, source_text, body_text))
        return {'intent': intent, 'may_submit': True, 'replayed': False,
            'request_body_text': body_text}

    async def authorize(intent):
        events.append(('authorize_replay', intent))
        body_text = json.dumps(intent['request_body'], ensure_ascii=False,
            sort_keys=True, separators=(',', ':'), allow_nan=False)
        return {'intent': intent, 'may_submit': True, 'replayed': True,
            'request_body_text': body_text}

    async def persist(identity, *, receipt):
        events.append(('receipt', identity, receipt))
        return {'recorded': True, 'provider_request_id': identity,
            'recovery_ready': recovery_ready}

    return register, authorize, persist


async def no_sleep(_):
    return None


@pytest.mark.asyncio
async def test_intent_registers_before_submit_and_receipt_persists_before_polling():
    calls, events = [], []
    queued = {'request_id': REQUEST_ID, 'status': 'queued', 'status_url': STATUS_URL,
        'cancel_url': CANCEL_URL}
    states = [{'request_id': REQUEST_ID, 'status': 'queued'},
        {'request_id': REQUEST_ID, 'status': 'in_progress'},
        {'request_id': REQUEST_ID, 'status': 'completed',
            'video': {'url': 'https://cdn.higgsfield.ai/out.mp4'}}]

    async def handler(request):
        calls.append(request)
        if request.method == 'POST':
            return response(queued, 202)
        return response(states.pop(0))

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret',
        _transport=httpx.MockTransport(handler), _sleep=no_sleep, _jitter=lambda _min, _max: 0)
    request = compiled()
    register, authorize, persist = hooks(events)
    source_text = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    try:
        result = await transport.submit(request, register_intent=register,
            authorize_replay=authorize, on_identity=persist, compiled_request_text=source_text)
    finally:
        await transport.aclose()

    assert events[0][0] == 'intent' and calls[0].method == 'POST'
    intent = events[0][1]
    assert intent['schema'] == 'morpheus.higgsfield_submission_intent/v1'
    assert intent['endpoint'] == 'https://api.higgsfield.ai/bytedance/seedance-2.5/image-to-video'
    assert intent['operation'] == 'image-to-video'
    assert intent['request_body'] == request['payload']
    assert intent['compiled_request_sha256'] == hashlib.sha256(source_text.encode()).hexdigest()
    assert intent['body_sha256'] == hashlib.sha256(events[0][3].encode()).hexdigest()
    assert intent['ordered_inputs'] == [{'role': 'opening_anchor', 'entity_id': 'frame_0',
        'asset_id': 'frame_0', 'checksum_sha256': '1'*64, 'url': 'https://assets.example/frame_0.png'}]
    assert events[1][0] == 'receipt' and calls[1].method == 'GET'
    assert events[1][2]['status_url'] == STATUS_URL and events[1][2]['cancel_url'] == CANCEL_URL
    assert events[1][2]['idempotency_key'] == request['idempotency_key']
    assert calls[0].headers['Authorization'] == 'Key key-id:key-secret'
    assert calls[0].headers['Idempotency-Key'] == request['idempotency_key']
    assert calls[0].url.path == '/bytedance/seedance-2.5/image-to-video'
    assert json.loads(calls[0].content) == request['payload']
    assert result == {'id': REQUEST_ID, 'request_id': REQUEST_ID,
        'model': 'bytedance/seedance-2.5/image-to-video', 'status': 'succeeded',
        'video': {'url': 'https://cdn.higgsfield.ai/out.mp4'}}


@pytest.mark.asyncio
async def test_reference_to_video_intent_preserves_exact_role_and_url_order():
    calls, events = [], []
    request = compiled('higgsfield_seedance25_r2v_480p_v1',
        ['identity', 'place', 'opening_anchor', 'storyboard', 'closing_anchor'])

    async def handler(http_request):
        calls.append(http_request)
        if http_request.method == 'POST':
            return response({'request_id': REQUEST_ID, 'status': 'queued',
                'status_url': STATUS_URL, 'cancel_url': CANCEL_URL}, 202)
        return response({'request_id': REQUEST_ID, 'status': 'completed',
            'video': {'url': 'https://cdn.higgsfield.ai/out.mp4'}})

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret',
        _transport=httpx.MockTransport(handler), _sleep=no_sleep)
    register, authorize, persist = hooks(events)
    source_text = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    try:
        await transport.submit(request, register_intent=register,
            authorize_replay=authorize, on_identity=persist, compiled_request_text=source_text)
    finally:
        await transport.aclose()
    intent = events[0][1]
    assert intent['operation'] == 'reference-to-video'
    assert intent['endpoint'] == 'https://api.higgsfield.ai/bytedance/seedance-2.5/reference-to-video'
    assert intent['request_body']['image_urls'] == [ref['uri'] for ref in request['references']]
    assert [ref['role'] for ref in intent['ordered_inputs']] == [ref['role'] for ref in request['references']]
    assert [ref['url'] for ref in intent['ordered_inputs']] == intent['request_body']['image_urls']


@pytest.mark.asyncio
async def test_ambiguous_submit_replays_only_after_exact_server_authorization():
    calls, events = [], []
    queued = {'request_id': REQUEST_ID, 'status': 'queued', 'status_url': STATUS_URL,
        'cancel_url': CANCEL_URL}

    async def handler(request):
        calls.append((request.method, request.url.path, request.headers.get('Idempotency-Key'), await request.aread()))
        if request.method == 'POST' and sum(row[0] == 'POST' for row in calls) == 1:
            return httpx.Response(503, json={'detail': 'retryable'})
        if request.method == 'POST':
            return response(queued, 202)
        return response({'request_id': REQUEST_ID, 'status': 'completed',
            'video': {'url': 'https://cdn.higgsfield.ai/out.mp4'}})

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret',
        _transport=httpx.MockTransport(handler), _sleep=no_sleep, _jitter=lambda _min, _max: 0)
    request = compiled()
    register, authorize, persist = hooks(events)
    source_text = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    try:
        result = await transport.submit(request, register_intent=register,
            authorize_replay=authorize, on_identity=persist, compiled_request_text=source_text)
    finally:
        await transport.aclose()

    posts = [row for row in calls if row[0] == 'POST']
    assert len(posts) == 2 and posts[0] == posts[1]
    assert [row[0] for row in events] == ['intent', 'authorize_replay', 'receipt']
    assert result['status'] == 'succeeded'


@pytest.mark.asyncio
async def test_replay_denial_keeps_ambiguous_attempt_without_a_second_post():
    calls, events = [], []

    async def handler(request):
        calls.append(request)
        return httpx.Response(503, json={'detail': 'uncertain'})

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret',
        _transport=httpx.MockTransport(handler), _sleep=no_sleep)
    request = compiled()
    register, _, persist = hooks(events)

    async def deny(intent):
        return {'intent': intent, 'may_submit': False, 'replayed': False,
            'request_body_text': json.dumps(intent['request_body'], sort_keys=True,
                ensure_ascii=False, separators=(',', ':'))}

    source_text = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    try:
        with pytest.raises(PaidDirectorError, match='exact persisted intent'):
            await transport.submit(request, register_intent=register,
                authorize_replay=deny, on_identity=persist, compiled_request_text=source_text)
    finally:
        await transport.aclose()
    assert len(calls) == 1
    assert [row[0] for row in events] == ['intent']


@pytest.mark.asyncio
async def test_missing_request_id_replays_only_when_authorized_then_persists_identity():
    calls, events = [], []
    submit_count = 0

    async def handler(request):
        nonlocal submit_count
        calls.append(request)
        if request.method == 'POST':
            submit_count += 1
            return response({'status': 'queued'}, 202) if submit_count == 1 else response({
                'request_id': REQUEST_ID, 'status': 'queued', 'status_url': STATUS_URL,
                'cancel_url': CANCEL_URL}, 202)
        return response({'request_id': REQUEST_ID, 'status': 'failed', 'error': {'code': 'policy'}})

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret',
        _transport=httpx.MockTransport(handler), _sleep=no_sleep)
    request = compiled()
    register, authorize, persist = hooks(events)
    source_text = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    try:
        result = await transport.submit(request, register_intent=register,
            authorize_replay=authorize, on_identity=persist, compiled_request_text=source_text)
    finally:
        await transport.aclose()
    posts = [request for request in calls if request.method == 'POST']
    assert len(posts) == 2 and posts[0].content == posts[1].content
    assert result['status'] == 'failed' and result['error'] == 'policy'


@pytest.mark.asyncio
@pytest.mark.parametrize(('terminal', 'normalized'), [
    ('failed', 'failed'), ('nsfw', 'failed'), ('canceled', 'canceled'),
])
async def test_terminal_failure_states_are_normalized(terminal, normalized):
    calls, events = [], []

    async def handler(request):
        calls.append(request)
        if request.method == 'POST':
            return response({'request_id': REQUEST_ID, 'status': 'queued',
                'status_url': STATUS_URL, 'cancel_url': CANCEL_URL}, 202)
        return response({'request_id': REQUEST_ID, 'status': terminal,
            'error': {'code': 'policy', 'message': 'blocked'}})

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret',
        _transport=httpx.MockTransport(handler), _sleep=no_sleep)
    request = compiled()
    register, authorize, persist = hooks(events)
    source_text = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    try:
        result = await transport.submit(request, register_intent=register,
            authorize_replay=authorize, on_identity=persist, compiled_request_text=source_text)
    finally:
        await transport.aclose()
    assert result['status'] == normalized
    assert result['error'] == 'blocked'


@pytest.mark.asyncio
@pytest.mark.parametrize('unsafe_status_url', [None,
    STATUS_URL.replace('https://', 'HTTPS://'),
    '\n' + STATUS_URL,
    STATUS_URL.replace('api.higgsfield.ai', 'api.higgsfield.ai:0443'),
    STATUS_URL.replace('api.higgsfield.ai', 'api.higgsfield.ai:')])
async def test_missing_or_invalid_status_url_persists_purchase_id_and_never_fabricates_get_url(unsafe_status_url):
    calls, events = [], []

    async def handler(request):
        calls.append(request)
        payload = {'request_id': REQUEST_ID, 'status': 'queued', 'cancel_url': CANCEL_URL}
        if unsafe_status_url is not None:
            payload['status_url'] = unsafe_status_url
        return response(payload, 202)

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret',
        _transport=httpx.MockTransport(handler))
    request = compiled()
    register, authorize, _ = hooks(events, recovery_ready=False)
    saved = []

    async def persist(identity, *, receipt):
        saved.append((identity, receipt))
        return {'recorded': True, 'provider_request_id': identity, 'recovery_ready': False}

    source_text = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    try:
        result = await transport.submit(request, register_intent=register,
            authorize_replay=authorize, on_identity=persist, compiled_request_text=source_text)
    finally:
        await transport.aclose()
    assert result['status'] == 'reconcile_required'
    assert saved[0][0] == REQUEST_ID
    assert saved[0][1]['body_sha256'] and saved[0][1]['idempotency_key']
    assert 'status_url' not in saved[0][1]
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_saved_id_recovery_is_get_only_and_uses_exact_persisted_url():
    calls = []

    async def handler(request):
        calls.append(request)
        return response({'request_id': REQUEST_ID, 'status': 'completed',
            'video': {'url': 'https://cdn.higgsfield.ai/out.mp4'}})

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret', _transport=httpx.MockTransport(handler))
    receipt = {'provider': 'higgsfield', 'request_id': REQUEST_ID,
        'model': 'bytedance/seedance-2.5/reference-to-video', 'status_url': STATUS_URL}
    try:
        result = await transport.recover(REQUEST_ID, receipt=receipt)
        assert result['status'] == 'succeeded'
        with pytest.raises(PaidDirectorError, match='unsafe or mismatched'):
            await transport.recover(REQUEST_ID, receipt={**receipt, 'status_url': 'https://evil.example/status'})
    finally:
        await transport.aclose()
    assert len(calls) == 1 and calls[0].method == 'GET' and calls[0].url == httpx.URL(STATUS_URL)


@pytest.mark.asyncio
async def test_queued_cancel_accepts_202_empty_body():
    calls = []

    async def handler(request):
        calls.append(request)
        return httpx.Response(202)

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret', _transport=httpx.MockTransport(handler))
    try:
        await transport.cancel_queued(receipt={'provider': 'higgsfield', 'request_id': REQUEST_ID,
            'cancel_url': CANCEL_URL}, status='queued')
    finally:
        await transport.aclose()
    assert len(calls) == 1 and calls[0].method == 'POST' and calls[0].url == httpx.URL(CANCEL_URL)
    assert calls[0].headers['Authorization'] == 'Key key-id:key-secret'


@pytest.mark.asyncio
async def test_output_fetch_rejects_untrusted_origins_before_network():
    calls = []

    async def handler(request):
        calls.append(request)
        return httpx.Response(200, content=b'video')

    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret', _transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(PaidDirectorError, match='exact durable purchase receipt'):
            await transport.fetch('https://127.0.0.1/private.mp4', request_id=REQUEST_ID, receipt={})
    finally:
        await transport.aclose()
    assert not calls


@pytest.mark.asyncio
async def test_cold_saved_output_requires_original_id_get_before_external_cdn_fetch():
    from unittest.mock import AsyncMock
    calls = []
    url = 'https://delivery.example/video.mp4?opaque=private'

    async def handler(request):
        calls.append(request)
        return response({'request_id': REQUEST_ID, 'status': 'completed', 'video': {'url': url}})

    download = AsyncMock(return_value=b'bounded video')
    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret',
        _transport=httpx.MockTransport(handler), _download=download)
    receipt = {'request_id': REQUEST_ID, 'provider': 'higgsfield',
        'model': 'bytedance/seedance-2.5/image-to-video', 'status_url': STATUS_URL}
    try:
        assert await transport.fetch(url, request_id=REQUEST_ID, receipt=receipt) == b'bounded video'
        with pytest.raises(PaidDirectorError, match='identity-matched'):
            await transport.fetch('https://evil.example/other.mp4', request_id=REQUEST_ID, receipt=receipt)
    finally:
        await transport.aclose()
    assert len(calls) == 1 and calls[0].method == 'GET'
    assert calls[0].url == httpx.URL(STATUS_URL)
    download.assert_awaited_once_with(url, maximum_bytes=100_000_000)


@pytest.mark.parametrize('reorder', [False, True])
def test_intent_binds_renderer_subset_by_identity_in_renderer_order(reorder):
    base = compiled('higgsfield_seedance25_r2v_480p_v1', roles=['action_beat', 'look'])
    refs = list(reversed(base['references'])) if reorder else base['references']
    request = compile_video_request(request_profile_id=base['request_profile_id'],
        prompt=base['payload']['prompt'], references=refs,
        selected_frame_ids=['frame_0', 'context_only_moment', 'frame_1'],
        target_duration_ms=5000, expected_artifact_ids=[ref['artifact_id'] for ref in refs],
        branch_revision=base['branch_revision'], visual_input_mode='reference_set',
        idempotency_key=base['idempotency_key'])
    source = json.dumps(request, sort_keys=True, separators=(',', ':'))
    intent, _ = HiggsfieldVideoTransport._intent(request, compiled_request_text=source)
    assert [row['entity_id'] for row in intent['ordered_inputs']] == [ref['entity_id'] for ref in refs]
    assert [row['url'] for row in intent['ordered_inputs']] == request['payload']['image_urls']


def test_ambiguous_renderer_moment_mapping_does_not_guess_from_array_position():
    request = compiled('higgsfield_seedance25_r2v_480p_v1', roles=['action_beat', 'look'])
    for ref in request['references']:
        ref.pop('entity_id')
    with pytest.raises(PaidDirectorError, match='exact selected moment binding'):
        HiggsfieldVideoTransport._intent(request, compiled_request_text='exact original bytes')


@pytest.mark.asyncio
@pytest.mark.parametrize('status_url', [STATUS_URL.replace('api.higgsfield.ai', 'API.HIGGSFIELD.AI'),
    STATUS_URL.replace('api.higgsfield.ai', 'api.higgsfield.ai:443')])
async def test_same_origin_lifecycle_raw_url_is_preserved_with_canonical_id(status_url):
    calls, events = [], []
    async def handler(request):
        calls.append(request)
        if request.method == 'POST':
            return response({'request_id': REQUEST_ID, 'status_url': status_url}, 202)
        return response({'request_id': REQUEST_ID, 'status': 'completed'})
    transport = HiggsfieldVideoTransport(api_key='key-id:key-secret', _transport=httpx.MockTransport(handler))
    request = compiled()
    register, authorize, persist = hooks(events)
    try:
        result = await transport.submit(request, register_intent=register, authorize_replay=authorize,
            on_identity=persist, compiled_request_text=json.dumps(request))
    finally:
        await transport.aclose()
    assert result['id'] == REQUEST_ID and result['status'] == 'succeeded'
    assert events[1][2]['status_url'] == status_url
    assert calls[1].method == 'GET'
