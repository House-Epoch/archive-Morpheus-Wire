import hashlib
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from pipeline.directing.image_compile import (
    MAX_PROMPT_CHARACTERS,
    SCHEMA_SHA256,
    compile_image_request,
    validate_compiled_image_request,
)
from pipeline.directing.image_transport import ReplicateImageTransport
from pipeline.directing.paid import PaidDirectorError, ProviderHTTPFailure
from pipeline.directing.prompts import DirectorInputError


def compiled():
    import base64
    raw = b'pixel bytes bound independently of the provider transport'
    return compile_image_request(prompt='Edit image, get new. Exact authored shot and look.', operation='edit', base_artifact_id='frame-old',
        references=[{'artifact_id': 'frame-old', 'media_type': 'image/png', 'sha256': hashlib.sha256(raw).hexdigest(),
                     'uri': 'data:image/png;base64,' + base64.b64encode(raw).decode(), 'role': 'previous_frame'}],
        revision={'board_revision': 'board-1'})


def test_compiled_image_never_drops_inputs_reorders_base_or_adds_fallback():
    request = compiled()
    assert validate_compiled_image_request(request) == request
    altered = deepcopy(request)
    altered['payload']['input']['allow_fallback_model'] = True
    with pytest.raises(DirectorInputError, match='exact finite profile'):
        validate_compiled_image_request(altered)
    altered = deepcopy(request)
    altered['references'][0]['sha256'] = '0' * 64
    with pytest.raises(DirectorInputError, match='authorized hash'):
        validate_compiled_image_request(altered)
    with pytest.raises(DirectorInputError, match='exact base'):
        compile_image_request(prompt='Edit the base.', operation='edit', base_artifact_id='another',
            references=request['references'], revision={})
    with pytest.raises(DirectorInputError, match='authored rewrite'):
        compile_image_request(prompt='x' * (MAX_PROMPT_CHARACTERS+1), operation='generate', base_artifact_id=None,
            references=[], revision={})


def test_previous_frame_prefix_is_legacy_only_when_v2_direction_is_structured():
    request = compiled()
    references = request['references']
    with pytest.raises(DirectorInputError, match='exact new-shot prefix'):
        compile_image_request(prompt='A quiet close-up, warm rain on the window.', operation='edit',
            base_artifact_id='frame-old', references=references, revision={'board_revision': 'board-1'})
    structured = compile_image_request(prompt='A quiet close-up, warm rain on the window.', operation='edit',
        base_artifact_id='frame-old', references=references, revision={'board_revision': 'board-1'},
        director_contract_version='storyatom.director_semantics/v2')
    assert validate_compiled_image_request(structured) == structured


def test_image_payload_matches_authenticated_schema_without_a_fictitious_resolution():
    schema_path = Path(__file__).resolve().parents[1] / 'tests/fixtures/prompt-schemas/nano-banana-lite-schema.json'
    raw = schema_path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == SCHEMA_SHA256
    schema = json.loads(raw)['components']['schemas']
    request = compiled()
    assert set(request['payload']['input']) == set(schema['Input']['properties'])
    assert 'resolution' not in request['payload']['input']
    assert request['payload']['input']['aspect_ratio'] in schema['aspect_ratio']['enum']
    assert request['payload']['input']['output_format'] in schema['output_format']['enum']
    changed = deepcopy(request)
    changed['schema_sha256'] = '0' * 64
    with pytest.raises(DirectorInputError, match='exact finite profile'):
        validate_compiled_image_request(changed)


@pytest.mark.asyncio
async def test_retired_png_profile_restores_for_get_but_never_submits():
    from pipeline.directing.image_compile import _compile_image_request
    request = _compile_image_request(prompt='Already paid request.', references=[], operation='generate',
        base_artifact_id=None, revision={}, request_profile_id='replicate_nano_banana_2_lite_16x9_png_v2')
    assert validate_compiled_image_request(request) == request
    seen = []
    async def handle(req):
        seen.append(req.method)
        return httpx.Response(200, json={'id': 'already-paid', 'model': 'google/nano-banana-2-lite', 'status': 'processing'})
    transport = ReplicateImageTransport(api_key='test-secret', _transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(DirectorInputError, match='recovery-only'):
            await transport.submit(request, on_identity=AsyncMock())
        assert seen == []
        await transport.recover('already-paid')
        assert seen == ['GET']
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_single_async_post_persists_identity_before_get_and_cloud_output_download():
    requests, saved = [], []

    async def handle(request):
        requests.append(request)
        if request.method == 'POST':
            assert 'prefer' not in request.headers
            return httpx.Response(201, json={'id': 'prediction-1', 'model': 'google/nano-banana-2-lite', 'status': 'starting'})
        if request.url.host == 'api.replicate.com':
            assert saved == ['prediction-1']
            return httpx.Response(200, json={'id': 'prediction-1', 'model': 'google/nano-banana-2-lite', 'status': 'succeeded',
                                            'output': 'https://replicate.delivery/exact.png'})
        return httpx.Response(200, content=b'generated PNG is validated by the artifact decoder')

    async def remember(identity):
        saved.append(identity)

    transport = ReplicateImageTransport(api_key='test-secret', _transport=httpx.MockTransport(handle))
    try:
        response = await transport.submit(compiled(), on_identity=remember)
        assert response['status'] == 'starting'
        response = await transport.recover('prediction-1')
        await transport.fetch(response['output'])
        assert [request.method for request in requests] == ['POST', 'GET', 'GET']
        before = len(requests)
        with pytest.raises(PaidDirectorError, match='documented Replicate'):
            await transport.fetch('https://replicate.delivery.attacker.invalid/image.png')
        assert len(requests) == before
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_valid_prediction_id_is_saved_before_wrong_model_is_rejected():
    seen = []
    async def handle(request):
        seen.append(request.method)
        return httpx.Response(201, json={'id': 'paid-wrong-model', 'model': 'unexpected/model', 'status': 'starting'})
    async def save(identity):
        seen.append(identity)
    transport = ReplicateImageTransport(api_key='test-secret', _transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ProviderHTTPFailure) as caught:
            await transport.submit(compiled(), on_identity=save)
        assert seen == ['POST', 'paid-wrong-model']
        assert caught.value.evidence['body_sha256']
        with pytest.raises(ProviderHTTPFailure):
            await transport.recover('paid-wrong-model')
        assert seen == ['POST', 'paid-wrong-model', 'GET']
    finally:
        await transport.aclose()


@pytest.mark.asyncio
async def test_timeout_or_receipt_storage_failure_cannot_cause_a_second_post():
    posts = []

    async def timeout(request):
        posts.append(request)
        raise httpx.ReadTimeout('unknown upstream state')

    transport = ReplicateImageTransport(api_key='test-secret', _transport=httpx.MockTransport(timeout))
    try:
        with pytest.raises(PaidDirectorError, match='without another POST'):
            await transport.submit(compiled(), on_identity=AsyncMock())
        assert len(posts) == 1
    finally:
        await transport.aclose()
