"""Intercepted HTTP transport boundaries; no paid provider/canary claim."""
import json

import httpx
import pytest

from pipeline.directing.paid import PaidDirectorError, ProviderHTTPFailure
from pipeline.directing.video_transport import (
    ReplicateVideoTransport,
    VideoTransportSuite,
    XaiVideoTransport,
)
from tests.test_ms_seedance_adaptive import adaptive_request
from tests.test_ms_video_routes import compiled


@pytest.mark.asyncio
async def test_one_post_identity_then_get_and_credential_free_media_download():
    events = []
    request = compiled()
    async def intercepted(req):
        events.append(req.method + ':' + req.url.path)
        if req.method == 'POST':
            assert json.loads(req.content) == request['payload']
            assert req.headers['authorization'] == 'Bearer synthetic-key'
            return httpx.Response(200, json={'request_id': 'same-request'})
        if req.url.host == 'api.x.ai':
            assert events[1] == 'identity-saved'
            return httpx.Response(200, json={'request_id': 'same-request', 'status': 'done',
                'video': {'url': 'https://vidgen.x.ai/video.mp4'}})
        assert 'authorization' not in req.headers
        return httpx.Response(200, content=b'paid-video-bytes')
    transport = XaiVideoTransport(api_key='synthetic-key', _transport=httpx.MockTransport(intercepted))
    async def identity(value):
        assert value == 'same-request'
        events.append('identity-saved')
    try:
        pending = await transport.submit(request, on_identity=identity)
        assert pending['id'] == 'same-request'
        done = await transport.recover(pending['id'])
        assert await transport.fetch(done['video']['url']) == b'paid-video-bytes'
        assert events == ['POST:/v1/videos/generations','identity-saved','GET:/v1/videos/same-request','GET:/video.mp4']
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_seedance_named_prediction_preserves_receipt_version_and_never_reposts():
    events = []
    request = adaptive_request()
    body = {'id': 'seedance-one', 'model': 'bytedance/seedance-2.5', 'version': 'synthetic-version',
        'status': 'starting', 'output': None}
    async def intercepted(req):
        events.append(req.method + ':' + req.url.path)
        assert req.headers['authorization'] == 'Bearer synthetic-key'
        if req.method == 'POST':
            assert req.url.path == '/v1/models/bytedance/seedance-2.5/predictions'
            assert json.loads(req.content) == request['payload'] and 'prefer' not in req.headers
            return httpx.Response(201, json=body)
        if req.url.host == 'api.replicate.com':
            assert events[1] == 'identity-saved'
            return httpx.Response(200, json={**body, 'status': 'succeeded', 'output': 'https://replicate.delivery/video.mp4',
                'metrics': {'predict_time': 70}})
        return httpx.Response(200, content=b'synthetic video')
    transport = ReplicateVideoTransport(api_key='synthetic-key', _transport=httpx.MockTransport(intercepted))
    async def save(identity):
        assert identity == body['id']
        events.append('identity-saved')
    try:
        pending = await transport.submit(request, on_identity=save)
        assert pending['version'] == body['version']
        done = await transport.recover(pending['id'])
        assert done['metrics']['predict_time'] == 70 and 'video' not in done
        assert await transport.fetch(done['output']) == b'synthetic video'
        assert events == ['POST:/v1/models/bytedance/seedance-2.5/predictions', 'identity-saved',
            'GET:/v1/predictions/seedance-one', 'GET:/video.mp4']
        with pytest.raises(PaidDirectorError):
            await transport.fetch('https://replicate.delivery.attacker.example/video.mp4')
        with pytest.raises(PaidDirectorError, match='does not belong'):
            await transport.submit(compiled(), on_identity=save)
        assert len(events) == 4
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_video_suite_keeps_missing_credentials_and_unknown_providers_fail_closed():
    suite = VideoTransportSuite(xai_api_key='', replicate_api_key='')
    try:
        for name in ('xai', 'replicate'):
            with pytest.raises(PaidDirectorError, match='credentials unavailable'):
                await suite.for_provider(name).recover('bought-request')
        with pytest.raises(PaidDirectorError, match='no installed'):
            suite.for_provider('invented')
    finally:
        await suite.aclose()


@pytest.mark.asyncio
async def test_seedance_valid_id_precedes_model_validation_and_all_recovery_is_get():
    events = []
    async def handle(request):
        events.append(request.method)
        return httpx.Response(201, json={'id': 'paid-wrong-model', 'model': 'unexpected/model', 'status': 'starting'})
    async def save(identity):
        events.append(identity)
    transport = ReplicateVideoTransport(api_key='test-secret', _transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ProviderHTTPFailure):
            await transport.submit(adaptive_request(), on_identity=save)
        assert events == ['POST', 'paid-wrong-model']
        with pytest.raises(ProviderHTTPFailure):
            await transport.recover('paid-wrong-model')
        assert events == ['POST', 'paid-wrong-model', 'GET']
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_provider_error_has_no_automatic_retry_or_fallback():
    calls = []
    async def intercepted(req):
        calls.append(req)
        return httpx.Response(429, content=b'rate limit')
    transport = XaiVideoTransport(api_key='synthetic-key', _transport=httpx.MockTransport(intercepted))
    async def identity(value):
        pytest.fail('Rejected request has no durable provider identity')
    try:
        with pytest.raises(ProviderHTTPFailure):
            await transport.submit(compiled(), on_identity=identity)
        assert len(calls) == 1
        with pytest.raises(PaidDirectorError):
            await transport.fetch('https://vidgen.x.ai.untrusted.example/video.mp4')
        assert len(calls) == 1
    finally:
        await transport.aclose()
